"""Two-pass source assembler. Numeric operands decimal, 0x or 0b."""

import re
import struct
from dataclasses import dataclass
from pathlib import Path

from .spec import DIRECTIONS, MODES, OPS, PAD, PINS, SIZE, SPECIAL, VALID


@dataclass(frozen=True)
class Program:
    words: tuple
    listing: str
    warnings: tuple

    @property
    def image(self):
        return self.words + (PAD,) * (SIZE - len(self.words))

    def save(self, path):
        p = Path(path)
        p.with_suffix(".hex").write_text("".join(f"{x:04X}\n" for x in self.image))
        p.with_suffix(".bin").write_bytes(struct.pack("<128H", *self.image))
        p.with_suffix(".lst").write_text(self.listing)


def disassemble(w):
    if not 0 <= w <= 65535 or not VALID[w]:
        raise ValueError("illegal word")
    op = w >> 12
    d = (w >> 8) & 15
    u = w & 255
    s = OPS[op]
    if op == 0:
        s = SPECIAL[u]
    elif op in (1, 2, 3, 6, 7):
        s += f" {u}"
    elif op in (4, 5, 13):
        s += f" {u & 127} {u >> 7}"
    elif op in (8, 9, 10):
        s += f" {u & 31} {(MODES if op == 8 else DIRECTIONS)[u >> 5]}"
    return s + (f" [{d}]" if d else "")


def encode(line, labels):
    m = re.fullmatch(r"([^\[\]]+?)(?:\[(\d+)\])?", line)
    if not m:
        raise ValueError("bad delay syntax")
    d = int(m[2] or 0)
    op, *args = m[1].replace(",", " ").split()
    op = op.upper()
    if d > 15:
        raise ValueError("delay exceeds 15")

    def num(arg, limit, lookup=None):
        v = lookup[arg] if lookup and arg in lookup else int(arg, 0)
        if not 0 <= v < limit:
            raise ValueError(f"operand {arg} out of range")
        return v

    if op in SPECIAL:
        code, u = 0, SPECIAL.index(op)
    else:
        code = OPS.index(op)
        u = 0
    if code in (1, 2, 3, 4, 13):
        u = num(args.pop(0), 128, labels)
        if code in (4, 13):
            u |= num(args.pop(0), 2) << 7
    elif code in (6, 7):
        u = num(args.pop(0), 256)
    elif code in (5, 8, 9, 10):
        u = num(args.pop(0).upper(), 32, PINS)
        arg = args.pop(0).upper()
        if code == 5:
            u |= num(arg, 2) << 7
        else:
            u |= (MODES if code == 8 else DIRECTIONS).index(arg) << 5
    w = code << 12 | d << 8 | u
    if args or not VALID[w]:
        raise ValueError("reserved operands or illegal pin")
    return w


def assemble(src, *, wait_max=0, frame_ranges=(), timing=()):
    rows = []
    labels = {}
    warnings = []
    for n, raw in enumerate(src.splitlines(), 1):
        line = re.split("[;#]", raw)[0].strip()
        if ":" in line:
            label, line = map(str.strip, line.split(":", 1))
            if (
                not re.fullmatch(r"[A-Za-z_]\w*", label)
                or label in labels
                or len(rows) >= SIZE
            ):
                raise ValueError(f"line {n}: bad/duplicate label")
            labels[label] = len(rows)
        if line:
            rows.append((n, line, raw))
    if not 0 < len(rows) <= SIZE:
        raise ValueError("expected 1..128 words")
    words = []
    listing = ""
    for pc, (n, line, raw) in enumerate(rows):
        try:
            w = encode(line, labels)
        except (IndexError, ValueError) as exc:
            raise ValueError(f"line {n}: {raw}: {exc}") from exc
        if w >> 12 == 5 and not wait_max:
            warnings.append(f"{n}: unbounded WAIT")
        if w >> 12 in (11, 12) and (
            any(lo <= pc <= hi for lo, hi in frame_ranges)
            or (not frame_ranges and 0 < pc < len(rows) - 1)
        ):
            warnings.append(f"{n}: review mid-frame FIFO blocking")
        words.append(w)
        listing += f"{pc:03d} {w:04X} {n:4d} {raw}\n"
    for start, end, budget in timing:
        if sum(1 + ((w >> 8) & 15) for w in words[start:end]) > budget:
            warnings.append(f"{start}..{end}: impossible straight-line timing")
    return Program(tuple(words), listing, tuple(warnings))


def firmware(name):
    return assemble(
        (
            Path(__file__).resolve().parents[1] / "firmware" / (name + ".asm")
        ).read_text(),
        wait_max={"i2c": 64, "uart_rx": 320}.get(name, 0),
    )
