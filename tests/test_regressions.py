"""Focused regressions including deliberate negative cases and bounded resync."""

from unittest import TestCase

from pe512.asm import assemble
from pe512.chip import Chip
from pe512.devices import I2CMonitor, I2CTarget, World
from pe512.host import Bus, Scheduler, StreamError
from pe512.proof import service
from pe512.spec import frame

from .test_core import command, fixture, simultaneous
from .test_wire import device


class Regression(TestCase):
    def test_queue_no_duplicate_partial(self):
        c = Chip()
        b = Bus(c)
        b.half = 15
        c.lanes[1].rx.extend([4, 5])
        c.lanes[0].tx.extend(range(4))
        self.assertEqual(b.transfer(0, 1, 8, attempts=3), (False, 4))
        self.assertEqual(list(c.lanes[1].rx), [5])
        c.lanes[0].tx.clear()
        self.assertEqual(b.transfer(0, 2, 7, attempts=3), (True, None))
        self.assertEqual(list(c.lanes[0].tx), [7])

    def test_legacy_collisions(self):
        c = fixture({0: "PULL", 2: "PUSH"})
        c.lanes[0].tx.extend(range(4))
        c.step()
        self.assertEqual(simultaneous(c, frame(5, 1, 0, 17)) >> 28, 4)
        self.assertEqual(list(c.lanes[0].tx), [1, 2, 3])
        c = fixture({2: "PUSH"})
        c.step()
        self.assertEqual(simultaneous(c, frame(6, 1, 2)) >> 28, 5)
        self.assertEqual(list(c.lanes[2].rx), [0])

    def test_disabled_bank_no_donation(self):
        c = fixture({1: "JMP 0", 2: "JMP 0"})
        trace = []
        for _ in range(9):
            c.step()
            trace.append(c.commit)
        self.assertEqual(trace, [0, 4, 2, 4, 2, 4, 2, 4, 2])

    def test_untrusted_read_reset(self):
        c = Chip()
        command(c, 2)
        c.step()
        self.assertEqual(c.reply >> 28, 7)
        command(c, 1, 0, 0x1234)
        command(c, 2)
        c.step(ena=False)
        self.assertEqual((c.read_pending, c.reply, c.error), (None, 0, 0))

    def test_nonzero_high_tag_and_hold(self):
        c = Chip()
        # Directly supply a nonprotocol high status to exercise MISO bit 31.
        c.reply = 0x80000001
        b = Bus(c)
        b.half = 15
        b.drive(20, 0)
        self.assertEqual(b.pins.uo_out & 1, 0)
        b.advance(24)
        self.assertEqual(b.pins.uo_out & 1, 1)
        for k in range(32):
            b.drive(36 + 30 * k, 1)
            b.drive(51 + 30 * k, 0)
        b.drive(1000, 4)
        self.assertEqual(b.pins.uo_out & 1, 1)
        b.advance(1004)
        self.assertEqual(b.pins.uo_out & 1, 0)

    def test_phase_and_timeout_priority(self):
        c = fixture({1: "WAIT 0 1\nDONE"}, {25: 1, 26: 3})
        for n in range(1, 8):
            c.step(4 | (8 if n >= 6 else 0))
        self.assertTrue(c.lanes[1].fault)
        self.assertEqual(c.lanes[1].age, 0)

    def test_bank_owner_does_not_release_peer(self):
        c = fixture({1: "PIN SDA LOW\nJMP 1", 3: "PIN SDA HIGH"}, {5: 2})
        for _ in range(9):
            c.step()
        self.assertEqual((c.oe, c.out, c.error), (1, 0, 512))

    def test_short_period_reproducer(self):
        # Rise delayed by 5 quanta, stretch on ninth clock by 161.
        b = device(
            3,
            "i2c",
            lambda q: World(i2c=I2CTarget([0xAA, 0xBB], stretch=161), rise=5),
            [0xA000, 0x5A00, 0x3300, 0xA100],
        )
        b.advance(b.q + 76000)
        b.world.i2c.verify()
        self.assertEqual(len(b.world.bus.target.stretches), 6)
        self.assertIn("P", [event for _, event in b.world.i2c.events])
        self.assertGreaterEqual(min(b.world.i2c.period), 1200)
        self.assertEqual(len(b.world.i2c.sr_setup), 1)
        self.assertGreaterEqual(b.world.i2c.sr_setup[0], 564)

    def test_repeated_start_setup_threshold(self):
        # S, SCL low, SDA released, resolved SCL rise, Sr. No other limit fails.
        for setup in (563, 564):
            with self.subTest(setup=setup):
                monitor = I2CMonitor()
                for q, line in [
                    (0, 2),
                    (600, 0),
                    (700, 1),
                    (1200, 3),
                    (1200 + setup, 2),
                ]:
                    monitor.sample(q, line)
                self.assertEqual(monitor.sr_setup, [setup])
                if setup == 563:
                    with self.assertRaisesRegex(AssertionError, "repeated START setup"):
                        monitor.verify()
                else:
                    monitor.verify()

    def test_stretch_on_each_clock_and_repeated_start_setup(self):
        # One quantum is 1/120 us. Sweep the target release phase on all bit positions.
        for rise in (0, 5, 34, 60, 120):
            for clock in range(1, 10):
                with self.subTest(rise=rise, clock=clock):
                    b = device(
                        3,
                        "i2c",
                        lambda q, rise=rise, clock=clock: World(
                            i2c=I2CTarget([0xAA, 0xBB], stretch=161, stretch_on=clock),
                            rise=rise,
                        ),
                        [0xA000, 0x5A00, 0x3300, 0xA100],
                    )
                    b.advance(b.q + 90000)
                    m = b.world.i2c
                    self.assertTrue(b.world.bus.target.stretches)
                    self.assertEqual(len(m.sr_setup), 1)
                    self.assertEqual(
                        [v for _, v in m.events[:9]],
                        [
                            "S",
                            "A0 ACK",
                            "5A ACK",
                            "33 ACK",
                            "Sr",
                            "A1 ACK",
                            "AA ACK",
                            "BB NACK",
                            "P",
                        ],
                    )
                    self.assertEqual(
                        len(m.sr_setup), sum(v == "Sr" for _, v in m.events)
                    )
                    self.assertTrue(m.low and m.high and m.setup and m.free)
                    self.assertEqual(m.bytes[-2:], [(0xAA, 0), (0xBB, 1)])
                    self.assertGreaterEqual(min(m.period), 1200)
                    self.assertGreaterEqual(min(m.sr_setup), 564)
                    m.verify()

    def test_explicit_epoch(self):
        src = [list(range(10)) for i in range(4)]
        s = Scheduler(src, previous=42)
        with self.assertRaises(StreamError):
            s.receive(-1, 0)
        b = Bus(Chip())
        # Tiny host-side fixture uses prevalidated images to exercise epoch protocol.
        programs = [assemble("DONE")] * 4
        fresh = s.resynchronize(b, programs, {}, src)
        self.assertFalse(fresh.stopped)
        self.assertTrue(s.stopped)
        self.assertEqual(fresh.free, [0] * 4)
        fresh.run(b, 1)
        self.assertFalse(fresh.sent)

    def test_service_counterexample(self):
        late = service(latency=5, offset=1)
        self.assertEqual(
            [q for q, k, event, *_ in late["trace"] if k == "S" and event == "demand"],
            [1, 961, 1921, 2881, 3841],
        )
        self.assertEqual(late["reason"], "S TX empty")
        self.assertIsNone(service(offset=1)["reason"])
