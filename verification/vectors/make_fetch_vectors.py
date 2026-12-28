"""From the PE512 root run with Python 3.11/3.12 and assertions enabled."""
import csv
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from pe512 import Chip
from pe512.spec import Cmd, PAD, frame
from tests.test_core import load, simultaneous

# These words exercise actual lane effects only inside the reference.
def images():
    prog = [[PAD] * 128 for _ in range(4)]
    prog[0][0] = 0x1025  # JMP 37
    prog[0][37:39] = [0x605A, 0x107F]  # SETX 5A, JMP 127
    prog[0][127] = 0x0000  # NOP -> wrap
    prog[1][0] = 0xB000  # PULL on empty TX1 holds PC 0
    prog[2][0:2] = [0x0100, 0x107F]  # NOP [1], JMP 127
    prog[2][127] = 0x603C  # SETX 3C -> wrap
    prog[3][0] = 0x107F  # JMP 127
    prog[3][127] = 0x70C3  # SETY C3 -> wrap
    return prog

def addr(tag):
    return -1 if tag is None else ((tag[0] & 1) << 7) | tag[1]

def vectors(reverse):
    prog = images()
    for mask in range(1, 16):
        c = Chip(reverse=reverse, debug=True)
        for lane, words in enumerate(prog):
            load(c, lane, words)
        for e in range(20):
            op = "run" if e == 0 else "halt" if e == 19 else "step"
            before = [(b.prime, b.returned) for b in c.banks]
            if e == 0:
                simultaneous(c, frame(Cmd.RUN, data=mask))
            elif e == 19:
                simultaneous(c, frame(Cmd.HALT))
            else:
                c.step()
            assert c.running == (e != 19) and c.error == 0
            if (mask & 1) and e == 4:
                assert c.lanes[0].x == 0x5A
            if (mask & 1) and e == 8:
                assert c.lanes[0].pc == 0
            for j, b in enumerate(c.banks):
                req, tag = before[j] if op == "step" else (None, None)
                assert (tag is not None) == (2 <= e <= 18)
                if req is not None:
                    i, pc = req
                    assert i == 2*j + (e-1) % 2
                    assert b.returned == (i, pc, prog[i][pc])
                else:
                    assert b.returned is None
                if tag is None:
                    lane = pc = word = successor = -1
                else:
                    lane, pc, word = tag
                    assert lane == 2*j + e % 2 and word == prog[lane][pc]
                    assert c.slot & (1 << lane)
                    successor = c.lanes[lane].pc
                    assert b.prime == (lane, successor)
                if e == 0:
                    assert b.prime == (2*j, 0)
                if e == 19:
                    assert b.prime is None and c.slot == 0
                yield (mask, e, op, j, addr(req), lane, pc, word, successor, addr(b.prime))

if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    rows = list(vectors(False))
    assert rows == list(vectors(True)) and len(rows) == 600
    assert len({(r[0], r[1], r[3]) for r in rows}) == 600
    out = Path("build/phase22")
    out.mkdir(parents=True, exist_ok=True)
    path = out / "fetch.csv"
    with path.open("w", newline="", encoding="ascii") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow("mask edge op bank sample_addr consume_lane consume_pc consume_word successor_pc prime_after".split())
        w.writerows(rows)
    print(len(rows), "bank-edge rows", hashlib.sha256(path.read_bytes()).hexdigest())
