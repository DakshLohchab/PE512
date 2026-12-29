"""Run from repo root with assertions enabled. White-box setup only."""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from pe512.chip import Chip
from pe512.host import Bus
from pe512.spec import PAD, Cmd, frame, xfer
from tests.test_core import fixture

assert __debug__
rows, frames = [], []
fields = "case edge ui_in request active count miso ready reply pending error tx_counts rx_counts slot commit".split()


def observe(c, pins, bus):
    def pack(key):
        return sum(len(getattr(l, key)) << (3*i) for i, l in enumerate(c.lanes))
    rows.append([case, c.cycle, c.s1 & 255,
                 -2 if c.host_commit is None else c.host_commit,
                 int(c.active), c.length, pins.uo_out & 1, (pins.uo_out >> 1) & 1,
                 c.reply, int(c.read_pending is not None), c.error,
                 pack("tx"), pack("rx"), c.slot, c.commit])


def send(word, bits=32, start=None):
    old = c.reply
    expected = old >> (32-bits) if bits <= 32 else (
        (old << (bits-32)) | (((1 << (bits-32))-1) if old & 1 else 0))
    n = len(bus.commits)
    got = bus.raw(word, bits=bits, start=start)
    assert got == expected and len(bus.commits) == n+1 and c.ready
    assert c.length == min(33, bits)
    assert rows[-1][1] == c.cycle
    if bits != 32:
        assert c.reply == 0x10000000
    frames.append([case, n, bus.half, bus.last_start, bits, word,
                   bus.commits[-1], got, c.reply])


class World:
    def inputs(self, q, pins):
        e = q // 2
        bit = (0x2201 >> (15-e//2)) & 1 if e <= 30 else 0
        return ((int(e >= 498) << 3) | (bit << 4), 0)

    def after(self, q, pins):
        pass


for case in range(4):
    c = Chip()
    bus = Bus(c, observer=observe)
    bus.half = 60 if case < 2 else 15
    for i in range(19):
        send(xfer(i % 16, i % 4, (i+1) % 4, 0x100+i),
             start=20+(case % 2)+i*(4320 if case < 2 else 1080))
        assert c.reply == ((i % 16) << 24) | ((i < 16) << 23) | (max(0, 3-i//4) << 19)
    send(0)

case = 4
c = Chip()
c.reply = 0x80000001  # diagnostic seed, never an instruction
bus = Bus(c, observer=observe)
bus.half = 15
for bits in (33, 31, 1, 48, 64, 96):
    send(0xd4c8beef, bits)
    assert not c.lanes[0].tx
for word in (0xDA810111, 0xDA820222, 0xDA400001):
    send(word)
    assert c.reply == 0x3a000000 and not c.lanes[0].tx
send(xfer(15, 0, 2))
assert c.reply == 0x0f200000
send(xfer(0, 3, 0, 0x1234, False))
assert c.reply == 0x00980000
send(xfer(1, 3, 0, None, False))
assert c.reply == 0x01180000
send(0)

case = 5
c = Chip()
c.banks[0].words[6] = 0x8125
bus = Bus(c, observer=observe)
send(frame(Cmd.RA, 7, 6))
assert c.reply == 0x07068125 and rows[-3][9] == 1 and rows[-3][7] == 0
send(0)

for case in (6, 7):
    c = fixture({0: [0x5080, 0xb000, 1]+[PAD]*125,
                 2: [0xa021]*16+[0xc000, 1]+[PAD]*110}, reverse=case == 7)
    c.lanes[0].tx.extend([0x1111, 0x2222, 0x3333, 0x4444])
    bus = Bus(c, world=World(), observer=observe)
    bus.half = 15
    send(0xd4c8beef, start=22)
    assert bus.commits == [502] and c.reply == 0x04482201
    assert list(c.lanes[0].tx) == [0x2222, 0x3333, 0x4444]
    assert c.lanes[0].osr == 0x1111 and not c.lanes[2].rx
    send(0, start=1102)
    assert frames[-1][-2] == 0x04482201
assert [r[1:] for r in rows if r[0] == 6] == [r[1:] for r in rows if r[0] == 7]
out = Path(sys.argv[1])
out.mkdir(exist_ok=True, parents=True)
for name, header, data in (
    ("edges", fields, rows),
    ("frames", "case index half_q start_q bits word commit_edge shifted pending_reply".split(), frames)
):
    with (out / (name+".csv")).open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(data)
    print(name, len(data))
