"""White-box tests. Only these unit fixtures bypass serial bootstrap."""

from pathlib import Path
from random import Random
from unittest import TestCase

from pe512.asm import assemble, disassemble, firmware
from pe512.chip import Chip
from pe512.spec import PAD, REGS, VALID, Cmd, base, frame, register_doc, xfer


def command(c, cmd, a=0, d=0, tag=0):
    c._request(frame(cmd, tag, a, d))
    if c.grant:
        c._merge()
        c.grant = None
    return c.reply >> 28


def load(c, i, words):
    if isinstance(words, str):
        words = assemble(words).image
    for a, w in enumerate(words):
        assert command(c, Cmd.WA if i < 2 else Cmd.WB, i % 2 * 128 + a, w) == 0


def fixture(progs, cfg=None, reverse=False):
    c = Chip(reverse=reverse, debug=True)
    for i, prog in progs.items():
        load(c, i, prog)
    for a, v in (cfg or {}).items():
        assert command(c, Cmd.WCFG, a, v) == 0
    assert command(c, Cmd.RUN, d=sum(1 << i for i in progs)) == 0
    return c


def simultaneous(c, w):
    # Preload synchronized CS rising and the completed shifter on the desired edge.
    c.active = True
    c.history = 0
    c.s2 = 4
    c.length = 32
    c.shift = w
    c.step()
    return c.reply


class Assembly(TestCase):
    def test_all_encodings(self):
        legal = [{0, 1, 2}, *([set(range(128))] * 3), set(range(256))]
        inputs = set(range(5)) | set(range(10, 18))
        outputs = set(range(5, 18))

        def fields(pins, modes):
            return {v + p for v in modes for p in pins}

        legal += [
            fields(inputs, [0, 128]),
            set(range(256)),
            set(range(256)),
            fields(outputs, [0, 32]) | set(range(74, 82)),
            fields(outputs, [0, 32]),
            fields(inputs, [0, 32]),
            {0},
            {0},
            set(range(256)),
            {0},
            set(),
        ]
        for w in range(65536):
            ok = w % 256 in legal[w // 4096]
            self.assertEqual(bool(VALID[w]), ok, hex(w))
            if ok:
                self.assertEqual(assemble(disassemble(w)).words, (w,))
            else:
                with self.assertRaises(ValueError):
                    disassemble(w)

    def test_errors(self):
        for text in [
            "",
            "NOP [-1]",
            "JMP 128",
            "JMP -1",
            "JMP unknown",
            "JP 2 2",
            "WAIT 5 1",
            "PIN 5 RELEASE",
            "PIN 1 LOW",
            "OUT 18 LEFT",
            "IN 9 LEFT",
            "OUT 8 NONE",
            "PULL 1",
            "JBIT 128 0",
            "SETY 256",
            "DROP [16]",
            "A: NOP\nA: DONE",
            "NOP\n" * 129,
            "JISR",
            "SETX -1",
            "NOP [8][1]",
        ]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                assemble(text)
        self.assertEqual(
            len(assemble("WAIT RX 1\nPUSH\nDONE", timing=[(0, 3, 1)]).warnings), 3
        )
        self.assertEqual(
            assemble("here: NOP #ok\nJMP here [15]").image[:3], (0, 0x1F00, PAD)
        )
        self.assertEqual(
            firmware("spi").words,
            tuple(
                int(w, 16)
                for w in [
                    "8008",
                    "B000",
                    "600E",
                    "1004",
                    "9927",
                    "8326",
                    "AA21",
                    "8306",
                    "2004",
                    "9927",
                    "8326",
                    "AA21",
                    "8006",
                    "C000",
                    "B000",
                    "600E",
                    "1004",
                ]
            ),
        )
        self.assertEqual(Path("docs/registers.md").read_text(), register_doc())


class Timing(TestCase):
    def test_phase_both_banks(self):
        for i in (0, 2):
            for match in (False, True):
                c = fixture(
                    {i: firmware("phase0").image, i + 1: "WAIT 0 1\nDONE"},
                    {4: i + 1, base(i + 1) + 2: 3},
                )
                edges = []
                for n in range(1, 20):
                    old = c.pins.uo_out
                    p = c.step(4 | (8 if match and n >= 5 else 0))
                    if (old ^ p.uo_out) & 8:
                        edges.append(n)
                    if n == 7:
                        l = c.lanes[i + 1]
                        self.assertEqual(
                            (l.age, l.blocked, l.fault, l.pc),
                            (0, False, not match, int(match)),
                        )
                        self.assertEqual(c.error, 0 if match else (0x440 << (i + 1)))
                self.assertEqual(edges, [2, 6, 10, 14, 18])

    def test_divider(self):
        c = fixture({0: "JMP 0"}, {16: 0x180})
        ticks = []
        for i in range(1, 17):
            c.step()
            if c.tick:
                ticks.append(i)
        self.assertEqual(ticks, [2, 4, 8, 10, 14, 16])
        c = fixture({0: "NOP [15]\nDONE"}, {16: 65535})
        for _ in range(2):
            c.step()
        self.assertEqual((c.lanes[0].count, c.lanes[0].frac), (254, 255))
        for _ in range(510):
            c.step()
        self.assertEqual(
            (c.lanes[0].count, c.lanes[0].frac, c.lanes[0].delay), (255, 254, 14)
        )

    def test_jump_wrap_and_isolation(self):
        c = fixture(
            {
                0: [0x1025] + [PAD] * 36 + [0x605A, 0x107F] + [PAD] * 88 + [0],
                1: "PULL",
                2: "PUSH\nJMP 0",
                3: "WAIT 0 1",
            }
        )
        for n in range(1, 33):
            c.step()
            if n == 4:
                self.assertEqual(c.lanes[0].x, 90)
            if n == 8:
                self.assertEqual(c.lanes[0].pc, 0)
        self.assertEqual([l.blocked for l in c.lanes], [False, True, True, True])
        self.assertEqual(c.lanes[3].age, 0)
        self.assertFalse(c.error)

    def test_watchdog(self):
        for lim in (1, 2, 3, 65535):
            c = fixture({0: "PIN 10 LOW\nWAIT 0 1"}, {5: 1, 18: lim})
            c.lanes[0].tx.append(8)
            for _ in range(2 * lim + 1):
                c.step()
            self.assertTrue(c.oe)
            self.assertEqual(c.lanes[0].age, lim - 1)
            c.step()
            self.assertEqual((c.error, c.oe, list(c.lanes[0].tx)), (0x440, 0, [8]))
            command(c, Cmd.CLEAR, d=0x7FFF)
            c.step()
            self.assertTrue(c.lanes[0].fault)
            self.assertEqual(c.error, 0)

    def test_new_fault_wins(self):
        c = fixture({0: "FAULT"})
        c.step()
        simultaneous(c, frame(Cmd.CLEAR, data=0x7FFF))
        self.assertEqual(c.error, 64)
        command(c, Cmd.HALT)
        command(c, Cmd.RUN, d=1)
        self.assertEqual(c.error, 64)
        self.assertFalse(c.lanes[0].fault)

    def test_preedge_snapshot_halt_reset(self):
        c = fixture({0: "PIN TX HIGH\nJMP 0"}, {4: 1})
        c.step()
        self.assertEqual(simultaneous(c, frame(Cmd.RCFG, address=22)) & 65535, 0)
        self.assertEqual(c.lanes[0].pc, 1)
        c.step()
        simultaneous(c, frame(Cmd.HALT))
        self.assertEqual((c.fixed, c.lanes[0].pc, c.commit), (0, 1, 0))
        self.assertIsNone(c.banks[0].returned)
        for field in ["rst_n", "ena"]:
            command(c, Cmd.RUN, d=1)
            c.step()
            c.step(**{field: False})
            self.assertEqual(c.pins, (2, 0, 0))
            self.assertEqual(command(c, Cmd.RUN, d=1), 6)
            self.assertIsNone(c.banks[0].prime)
            self.assertEqual(c.banks[0].words[0], 0x8025)
            load(c, 0, "PIN TX HIGH\nDONE")

    def test_order_and_ownership(self):
        traces = []
        for rev in (False, True):
            c = fixture(
                {
                    0: "PIN 5 HIGH\nPIN 6 LOW",
                    2: "PIN 6 HIGH\nJMP 0",
                    1: "PIN SDA LOW\nPIN SDA HIGH\nDONE",
                    3: "PIN SCL HIGH\nPIN SCL RELEASE\nDONE",
                },
                {2: 1, 4: 25, 5: 2 | 4 << 3},
                rev,
            )
            seq = []
            for n in range(1, 16):
                seq.append(
                    (c.step(), c.slot, c.tick, c.commit, tuple(l.pc for l in c.lanes))
                )
                if n == 2:
                    self.assertEqual(c.fixed, 3)
                if n == 3:
                    self.assertEqual((c.out, c.oe), (2, 3))
                if n == 5:
                    self.assertEqual((c.out, c.oe), (0, 0))
            self.assertEqual((c.error, c.fixed), (64, 2))
            traces.append(seq)
        self.assertEqual(*traces)

    def test_raw_traps(self):
        for w in [
            3,
            0x1080,
            0x2080,
            0x3080,
            0x5021,
            0x5008,
            0x8045,
            0x806A,
            0x8085,
            0x9045,
            0xA005,
            0xB001,
            0xC001,
            0xE001,
            0xFFFF,
        ]:
            c = fixture({0: [0, w] + [PAD] * 126, 2: "JMP 0"})
            for _ in range(5):
                c.step()
            self.assertEqual((c.error, c.lanes[0].pc), (64, 1), hex(w))

    def test_shift_branch(self):
        c = fixture(
            {
                0: "PULL\nJBIT yes 1\nFAULT\nyes: DROP\nOUT 5 RIGHT\nOUT 5 LEFT\nIN 0 LEFT\nIN 0 RIGHT\nPUSH\nDONE"
            },
            {4: 1},
        )
        c.lanes[0].tx.append(0xFFFF)
        for _ in range(18):
            c.step(12)
        self.assertEqual(
            (c.error, c.lanes[0].osr, list(c.lanes[0].rx)), (0, 0x7FFE, [32768])
        )
        self.assertTrue(c.lanes[0].done and c.running)
        self.assertTrue(c.pins.uo_out & 4)

    def test_random_interpreter(self):
        # Independent unpipelined state at each tick. Reproducer = seed and tick.
        for seed in range(32):
            rng = Random(seed)
            lines = []
            program = []
            for _ in range(128):
                op = rng.choice(
                    ["NOP", "SETX", "SETY", "DJX", "DJY", "JMP", "JP", "IN", "DROP"]
                )
                arg = rng.randrange(128 if op in ("DJX", "DJY", "JMP", "JP") else 256)
                delay = rng.randrange(4)
                operand = {"IN": "0 LEFT", "DROP": "", "NOP": "", "JP": f"{arg} 1"}.get(
                    op, str(arg)
                )
                lines.append(f"{op} {operand} [{delay}]")
                program.append((op, arg, delay))
            c = fixture({0: "\n".join(lines)})
            pc = x = y = delay = isr = 0
            levels = [0, 0]
            for cycle in range(1, 1025):
                raw = rng.getrandbits(1)
                levels.append(raw)
                c.step(4 | raw << 3)
                if cycle % 2:
                    continue
                level = levels[-3]
                if delay:
                    delay -= 1
                else:
                    op, arg, delay = program[pc]
                    pc = (pc + 1) % 128
                    if op == "SETX":
                        x = arg
                    if op == "SETY":
                        y = arg
                    if op == "IN":
                        isr = (2 * isr + level) % 65536
                    if op == "DJX" and x:
                        x -= 1
                        pc = arg
                    if op == "DJY" and y:
                        y -= 1
                        pc = arg
                    if op == "JMP" or op == "JP" and level:
                        pc = arg
                l = c.lanes[0]
                self.assertEqual(
                    (l.pc, l.x, l.y, l.delay, l.isr),
                    (pc, x, y, delay, isr),
                    (seed, cycle),
                )


class Queues(TestCase):
    def test_collisions(self):
        for t in range(5):
            for r in range(5):
                c = fixture({0: "PULL", 2: "PUSH"})
                x, y = c.lanes[0], c.lanes[2]
                x.tx.extend(range(1, t + 1))
                y.rx.extend(range(5, 5 + r))
                y.isr = 91
                c.step()
                reply = simultaneous(c, xfer(4, 0, 2, 99))
                xt = list(range(2, t + 1)) + ([99] if t < 4 else [])
                yr = list(range(6, 5 + r)) + ([91] if r < 4 else [])
                self.assertEqual((list(x.tx), list(y.rx)), (xt, yr))
                self.assertEqual(
                    (x.blocked, y.blocked, y.isr), (t == 0, r == 4, 91 if r == 4 else 0)
                )
                self.assertEqual(
                    reply,
                    4 << 24
                    | (t < 4) << 23
                    | (r > 0) << 22
                    | (4 - len(xt)) << 19
                    | (5 if r else 0),
                )
                c.step()
                c.step()
                self.assertFalse(x.blocked or y.blocked)

    def test_bad_xfer_no_side_effects(self):
        c = Chip()
        c.lanes[0].rx.append(7)
        for w in [xfer(1, 0, 0, 9) | 65536, xfer(2, 0, 0) | 7]:
            self.assertEqual(simultaneous(c, w) >> 28, 3)
            self.assertEqual(list(c.lanes[0].rx), [7])
            self.assertFalse(c.lanes[0].tx)

    def test_config(self):
        c = Chip()
        for a, r in REGS.items():
            self.assertEqual(c._read(a), r.reset)
        for a, r in REGS.items():
            if not r.mask:
                self.assertEqual(command(c, 3, a), 3)
        for a, d in [
            (2, 256),
            (3, 32),
            (4, 5),
            (4, 6 << 3),
            (5, 7 << 12),
            (4, 32768),
            (6, 512),
            (16, 255),
            (17, 9),
            (17, 18),
            (9, 0),
        ]:
            self.assertEqual(command(c, 3, a, d), 3)
        for k in (1, 11):
            for a in (0, 128):
                self.assertEqual(command(c, k, a + 1), 3)
                for j in range(128):
                    self.assertFalse(command(c, k, a + j, j + 12))
                self.assertEqual(command(c, k, a + 127), 3)
        self.assertEqual(command(c, 7, d=15), 0)
        for k in (1, 2, 3, 7, 9, 11, 12):
            self.assertEqual(command(c, k, d=1), 2)
        command(c, 8)
        command(c, 1, 128)
        self.assertEqual(c.lanes[1].load, 1)
        self.assertEqual(command(c, 7, d=15), 6)
        self.assertEqual(command(c, 7, d=13), 0)
