"""From repo root run python verification/vectors/controller_cases.py build/phase28/model."""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from pe512.asm import firmware
from pe512.chip import Chip
from pe512.host import Bus
from pe512.scenario import CFG, vectors
from pe512.spec import Cmd, PAD, Status, frame, xfer

if not __debug__:
    raise RuntimeError("Enable Python assertions")
rows = []


class Trace(Bus):
    def __init__(self, name):
        super().__init__(Chip())
        self.name = name
        self.half = 15
        self.expected = 0
        self.reset_mark = 0
        self.reset_chip(1)

    def reset_chip(self, kind):
        self.pins = self.chip.step(rst_n=kind != 1, ena=kind != 2)
        self.q = 2 * self.chip.cycle
        self.expected = 0
        self.reset_mark = kind
        assert self.pins == (2, 0, 0)

    def raw(self, w, **kwargs):
        c = self.chip
        count = len(self.commits)
        old = super().raw(w, **kwargs)
        assert len(self.commits) == count + 1 and old == self.expected
        assert self.commits[-1] == (self.last_rise + 1)//2 + 2
        assert c.ready and not c.read_pending
        self.expected = c.reply
        regs = [c._read(a) for a in [0, 1, 2, 3, 4, 5, 6, 7, *range(16, 48)]]
        rows.append([self.name, count, self.reset_mark, self.half, self.last_start,
                     w, self.commits[-1], old, c.reply, c.cycle, *c.pins, *regs])
        self.reset_mark = 0
        return old

    def cmd(self, op, a=0, d=0, status=0, data=0, gap=None):
        start = None if gap is None else self.last_start + 2*gap
        tag = len(self.commits) % 16
        self.raw(frame(op, tag, a, d), start=start)
        assert self.chip.reply == frame(status, tag, a, data), rows[-1][:10]


b = Trace("control")
c = b.chip
b.cmd(Cmd.RA, 0, status=Status.INTERNAL)
assert c.error == 0x4000
b.cmd(Cmd.CLEAR, d=0x4000)
b.cmd(Cmd.WA, 0, 0x1234)
b.cmd(Cmd.WA, 2, 0x7654, Status.FIELD)
b.cmd(Cmd.RUN, d=1, status=Status.PARTIAL)
b.cmd(Cmd.RCFG, 1, data=0x24)
b.cmd(Cmd.CLEAR, d=0x24)
b.cmd(Cmd.WA, 1, 0x2345)
b.cmd(Cmd.WA, 0, 0x3456)
b.cmd(Cmd.RA, 1, data=0x2345)
b.cmd(Cmd.RCFG, 0x15, data=1)
for kind in (1, 2):
    b.reset_chip(kind)
    b.cmd(Cmd.RA, 1, data=0x2345)
    b.cmd(Cmd.RCFG, 0x15, data=0)
    b.cmd(Cmd.RUN, d=1, status=Status.PARTIAL)
b.cmd(Cmd.CLEAR, d=0x7fff)
for a, d in [(0,1), (4,5), (6,512), (16,255), (17,5), (17,18), (7,0)]:
    b.cmd(Cmd.WCFG, a, d, Status.FIELD)
b.cmd(Cmd.RCFG, 1, data=4)
b.cmd(Cmd.CLEAR, d=4)
for op in (14, 15):
    b.cmd(op, status=Status.FIELD)
b.cmd(Cmd.CLEAR, d=4)
for i in range(4):
    b.cmd(Cmd.TX, 3, 0x1000+i)
b.cmd(Cmd.TX, 3, 0x1111, Status.FULL)
b.cmd(Cmd.RX, 1, status=Status.EMPTY)
b.raw(xfer(15,3,1,0x5555))
assert c.reply == 0x0f000000 and c.error == 0x18
b.cmd(Cmd.FLUSH, d=4)
b.cmd(Cmd.RCFG, 0x2c, data=4)
b.cmd(Cmd.FLUSH, d=8)
b.cmd(Cmd.RCFG, 0x2c, data=0)
b.cmd(Cmd.CLEAR, d=0x18)
b.cmd(Cmd.NOP)

b = Trace("priority")
c = b.chip
for i, w in enumerate([0x5080, 1] + [PAD]*126):
    b.cmd(Cmd.WA, i, w)
b.cmd(Cmd.WCFG, 0x12, 270)
b.cmd(Cmd.RUN, d=1)
b.cmd(Cmd.CLEAR, d=0x7fff, gap=540)
assert c.error == 0x440 and c.pins.uo_out & 4 and c.lanes[0].fault
b.cmd(Cmd.WCFG, 255, 1, Status.STATE)
b.cmd(Cmd.RCFG, 1, data=0x442)
b.cmd(Cmd.CLEAR, d=0x7fff)
assert c.lanes[0].fault and not c.pins.uo_out & 4
b.cmd(Cmd.HALT)
b.cmd(Cmd.RUN, d=1)
b.cmd(Cmd.HALT, gap=540)
assert not c.error and not c.lanes[0].fault and not c.running
b.cmd(Cmd.RUN, d=1)
b.cmd(Cmd.RCFG, 0x17, data=269, gap=540)
assert c.error == 0x440 and c.lanes[0].age == 0
b.cmd(Cmd.HALT)
b.cmd(Cmd.NOP)

b = Trace("boot")
tx, _ = vectors(1)
b.boot([firmware(k) for k in ("uart_tx","uart_rx","spi","i2c")],
       CFG, {i:tx[i][:4] for i in (0,2,3)})
assert b.words_written == b.words_compared == 512
assert [len(l.tx) for l in b.chip.lanes] == [4,0,4,4]
assert not b.chip.error
b.cmd(Cmd.RUN, d=15)
b.cmd(Cmd.HALT, gap=540)
b.cmd(Cmd.NOP)
out = Path(sys.argv[1])
out.mkdir(parents=True,exist_ok=True)
with (out/"controller.csv").open("w",newline="") as f:
    w = csv.writer(f,lineterminator="\n")
    w.writerow("case index reset half_q start_q word commit shifted reply end_edge uo out oe".split()
               + [f"reg{a:02X}" for a in [*range(8),*range(16,48)]])
    w.writerows(rows)
for name in ("control","priority","boot"):
    group = [r for r in rows if r[0]==name]
    print(name,len(group),group[-1][9])
print("PASS",len(rows))
