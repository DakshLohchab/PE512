from unittest import TestCase

from pe512.asm import firmware
from pe512.chip import Chip
from pe512.devices import I2CTarget, SPITarget, UARTSource, World, resolve
from pe512.host import Bus, Scheduler, StreamError, TimingError
from pe512.scenario import CFG
from pe512.spec import frame, xfer

from .test_core import command, load


class Management(TestCase):
    def test_malformed(self):
        for phase in (0, 1):
            for half in (15, 60):
                b = Bus(Chip())
                b.half = half
                b.advance(phase + 2)
                for n in (31, 33, 48):
                    self.assertEqual(b.raw(frame(5, 3, 0, 98), bits=n), 0)
                    self.assertEqual(b.raw(0), 1 << 28)
                    self.assertTrue(b.pins.uo_out & 4)
                self.assertEqual(b.read(4, 20), 0)
                self.assertEqual(b.read(4, 1), 1)
                b.issue(10, d=1)
                b.flush()
                self.assertFalse(b.pins.uo_out & 4)
                for k, a, d in [
                    (0, 0, 7),
                    (1, 1, 0),
                    (2, 0, 1),
                    (4, 1, 1),
                    (6, 0, 4),
                    (5, 4, 1),
                    (7, 0, 0),
                    (7, 0, 16),
                    (8, 1, 0),
                    (9, 0, 0),
                    (10, 0, 32768),
                    (14, 0, 0),
                    (15, 0, 0),
                ]:
                    b.issue(k, a, d, status=3)
                b.flush()
                self.assertEqual(b.read(4, 7), 1025)

    def test_registered_miso_ready(self):
        b = Bus(Chip())
        b.half = 15
        for half in [15, 60]:
            b.half = half
            b.issue(1, 0, 0xA55A)
            observed = []
            b.observe = lambda c, p, b, observed=observed: observed.append(
                (c.cycle, p.uo_out & 3, c.host_commit)
            )
            self.assertEqual(b.read(2, 0), 0xA55A)
            sample = next(
                i for i, (_, _, cmd) in enumerate(observed) if cmd is not None
            )
            self.assertEqual([x[1] for x in observed[sample : sample + 2]], [0, 2])
            self.assertTrue(any(x[1] == 1 for x in observed))
            self.assertEqual(b.pins.uo_out & 3, 2)
            b.observe = None
        with self.assertRaises(TimingError):
            b.raw(0, start=b.last_rise + 14)

    def test_fifo_legacy_and_xfer(self):
        b = Bus(Chip())
        b.half = 15
        b.issue(6, 0, status=5)
        for i in range(4):
            b.issue(5, 0, i)
        b.issue(5, 0, 99, status=4)
        b.flush()
        self.assertEqual(b.read(4, 1), 24)
        self.assertEqual(b.raw(xfer(3, 0, 0, 123)), 0)
        self.assertEqual(b.raw(0), 3 << 24)
        b.issue(9, d=1)
        b.flush()
        self.assertEqual(b.raw(xfer(4, 0, 2, 0)), 0)
        self.assertEqual(b.raw(0), 4 << 24 | 1 << 23 | 3 << 19)
        self.assertEqual(b.read(4, 20), 1)

    def test_scheduler_rejects(self):
        def new():
            return Scheduler([list(range(20)) for _ in range(4)])

        s = new()
        s.build(0)
        s.build(1)
        s.receive(-1, 0)
        s.build(2)
        s.receive(0, 2 << 19)
        self.assertTrue(s.build(3) & 1 << 23)
        self.assertEqual(s.free[2], 1)
        s.receive(1, 1 << 24)
        s.build(4)
        s.receive(2, 2 << 24 | 2 << 19)
        self.assertEqual(s.free[2], 1)
        s.build(5)
        with self.assertRaises(StreamError):
            s.receive(3, 3 << 24)
        with self.assertRaises(StreamError):
            s.build(6)
        for bad in [1 << 24, 1 << 23, 7 << 19, 1 << 16, 1]:
            s = new()
            s.build(0)
            s.receive(-1, 0)
            with self.assertRaises(StreamError):
                s.receive(0, bad)
        s = new()
        s.build(0, True)
        with self.assertRaises(StreamError):
            s.build(1, True)
        s = new()
        s.receive(-1, 0)
        with self.assertRaises(StreamError):
            s.receive(-1, 0)

    def test_contract(self):
        b = Bus(Chip())
        b.half = 15
        b.issue(0)
        with self.assertRaises(TimingError):
            Scheduler([[]] * 4, b.pending).run(b, 1, 650)


def device(i, prog, make_world, data=(), cfg=CFG):
    # Unit-only accelerated image/config setup. RUN, queries and data use pins.
    c = Chip()
    load(c, i, firmware(prog).image)
    for a, v in cfg.items():
        assert not command(c, 3, a, v)
    command(c, 0)
    b = Bus(c)
    b.half = 15
    for d in data:
        b.issue(5, i, d)
    b.flush()
    b.world = make_world(b.q)
    b.issue(7, d=1 << i)
    return b


class Peripherals(TestCase):
    def test_spi_modes(self):
        for m in range(4):
            with self.subTest(mode=m):
                b = device(
                    2,
                    "spi" + str(m),
                    lambda q, m=m: World(spi=SPITarget([0xB38A], m)),
                    [0x4231],
                    {**CFG, 3: 9 | ((m >> 1) << 1)},
                )
                b.advance(b.q + 2300)
                b.flush()
                self.assertEqual(b.read(6, 2), 0xB38A)
                self.assertEqual(b.read(4, 1), 0)
                self.assertEqual(b.read(4, 36), 0)
                s = b.world.spi
                self.assertEqual((s.tx, s.rx), ([0x4231], [0xB38A]))
                self.assertEqual(
                    [v for _, v in s.edges], [(1 - j % 2) ^ (m // 2) for j in range(32)]
                )
                self.assertEqual([v for _, v in s.selected], [0, 1])
                self.assertEqual((b.pins.uo_out >> 4) & 5, 4 | m >> 1)

    def test_uart_rx(self):
        for phase in [0, 1, 2, 17, 32, 33, 64, 65]:
            data = [0, 255, 85, 170]
            b = device(
                1,
                "uart_rx",
                lambda q, data=data, phase=phase: World(
                    UARTSource(data, q + 1200 + phase)
                ),
            )
            b.advance(b.q + 42500)
            b.flush()
            self.assertEqual([b.read(6, 1) for _ in data], [x << 8 for x in data])
            self.assertEqual(b.read(4, 1), 0)

    def test_uart_idle_listener_and_bounded_profile(self):
        wait_max = 0x1A  # Lane 1 base 0x18 plus WAIT_MAX offset 2.
        self.assertEqual(CFG[wait_max], 0)
        for limit in (0, 320):
            with self.subTest(wait_max=limit):
                b = device(
                    1, "uart_rx", lambda q: World(), cfg={**CFG, wait_max: limit}
                )
                # Start exactly 1 ms after the synchronized RUN commit.
                start = 2 * b.commits[-1] + 120_000
                b.world.source = UARTSource([0x55], start)
                b.advance(start + 13_000)
                b.flush()
                self.assertEqual(b.world.uart_in.starts, [start])
                self.assertEqual(b.world.uart_in.words, [0x55])
                self.assertEqual(b.read(4, 1), 0x0880 if limit else 0)
                self.assertEqual(b.read(4, 0x1C) >> 4, 0 if limit else 1)
                if not limit:
                    self.assertEqual(b.read(6, 1), 0x5500)

    def test_uart_short_start_pulse(self):
        # Raw-pin unit stimulus. A quarter-bit pulse ends before start validation.
        c = Chip()
        load(c, 1, firmware("uart_rx").image)
        for addr, value in CFG.items():
            self.assertEqual(command(c, 3, addr, value), 0)
        for _ in range(3):
            c.step(12)
        self.assertEqual(command(c, 7, d=2), 0)
        source = UARTSource([0xA5], 16000)
        for q in range(2, 28002, 2):
            level = 0 if 200 <= q < 460 else source.at(q)
            c.step(4 | level << 3)
        self.assertEqual(c.error, 0)
        self.assertEqual(list(c.lanes[1].rx), [0xA500])

    def test_bad_stop(self):
        b = device(1, "uart_rx", lambda q: World(UARTSource([85], q + 1301, bad=[0])))
        b.advance(b.q + 12000)
        b.flush()
        self.assertEqual(b.read(4, 1), 128)
        self.assertEqual(b.read(4, 28), 0)
        self.assertTrue(b.world.uart_in.errors)

    def test_address_nack(self):
        b = device(
            3, "i2c", lambda q: World(i2c=I2CTarget(address=0x51), rise=11), [0xA000]
        )
        b.advance(b.q + 24000)
        b.flush()
        self.assertEqual(b.read(4, 1), 512)
        self.assertEqual([v for _, v in b.world.i2c.events], ["S", "A0 NACK", "P"])
        self.assertEqual(b.pins.uio_oe, 0)
        b.world.i2c.verify()

    def test_resolver(self):
        self.assertEqual(resolve(0, 0), (0, 255))
        self.assertEqual(resolve(0, 1, low=1, pull=3), (2, 252))
        self.assertEqual(resolve(2, 2, low=1), (2, 252))
        with self.assertRaises(ValueError):
            resolve(1, 1, low=1)
        with self.assertRaises(ValueError):
            resolve(0, 1, high=1)
