"""PE-512 V4.1 pin, register, instruction and host interface."""

from enum import IntEnum
from typing import NamedTuple

HZ = 60_000_000
QHZ = HZ * 2
VERSION = 0x401
DEPTH = 4
SIZE = 128
PAD = 0xF000
INPUTS = frozenset((*range(5), *range(10, 18)))
OUTPUTS = range(5, 18)
PINS = {
    "TX": 5,
    "RX": 0,
    "SCLK": 6,
    "MOSI": 7,
    "CS": 8,
    "MISO": 1,
    "SDA": 10,
    "SCL": 11,
}
Cmd = IntEnum(
    "Cmd", "NOP WA RA WCFG RCFG TX RX RUN HALT FLUSH CLEAR WB RB XFER", start=0
)
Status = IntEnum("Status", "OK FRAME STATE FIELD FULL EMPTY PARTIAL INTERNAL", start=0)
OPS = [
    "NOP",
    "JMP",
    "DJX",
    "DJY",
    "JP",
    "WAIT",
    "SETX",
    "SETY",
    "PIN",
    "OUT",
    "IN",
    "PULL",
    "PUSH",
    "JBIT",
    "DROP",
]
SPECIAL = ["NOP", "DONE", "FAULT"]
MODES = ["LOW", "HIGH", "RELEASE"]
DIRECTIONS = ["RIGHT", "LEFT"]


class Register(NamedTuple):
    name: str
    mask: int = 0
    reset: int = 0
    meaning: str = ""


REGS = {
    0: Register("GLOBAL", 0, 1, "0 halted, 1 running"),
    1: Register(
        "ERROR", 0, 0, "0..5 status 1..6, 6..9 fault, 10..13 timeout, 14 internal"
    ),
    2: Register("OD", 255, 0, "UIO open drain"),
    3: Register("IDLE", 31, 0, "fixed output idle"),
    4: Register("OWN0", 0x7FFF, 0, "pins 5..9, 3 bits each, 0 none or lane+1"),
    5: Register("OWN1", 0x7FFF, 0, "pins 10..14"),
    6: Register("OWN2", 0x1FF, 0, "pins 15..17"),
    7: Register("VERSION", 0, VERSION),
}


def base(i):
    return 16 + 8 * i


for i in range(4):
    for k, r in enumerate(
        [
            Register("DIV", 65535, 256, "unsigned 8.8, minimum 0100"),
            Register("JP", 31, 0, "input pin"),
            Register("WAIT_MAX", 65535, 0, "miss limit, zero off"),
            Register(
                "STATUS", 0, 0, "0 complete, 1 enabled, 2 done, 3 fault, 4 blocked"
            ),
            Register("FIFO", 0, 0, "2:0 TX, 6:4 RX"),
            Register("LOAD", 0, 0, "valid prefix length"),
            Register("PC"),
            Register("WAIT_AGE"),
        ]
    ):
        REGS[base(i) + k] = r._replace(name=f"L{i}_{r.name}")


def register_doc():
    return (
        "# V4.1 registers\n\nHex fields. Mask applies to writes.\n\nAddress | Register | Mask | Reset | Meaning\n---|---|---|---|---\n"
        + "".join(
            f"{a:02X} | {r.name} | {'RO' if not r.mask else format(r.mask, '04X')} | {r.reset:04X} | {r.meaning or '-'}\n"
            for a, r in REGS.items()
        )
    )


def legal(w):
    op, u = w >> 12, w & 255
    if op == 0:
        return u <= 2
    if 1 <= op <= 3:
        return u < 128
    if op in (4, 6, 7, 13):
        return True
    if op == 5:
        return (u & 127) in INPUTS
    if op == 8:
        return u < 96 and (u & 31) in OUTPUTS and (u < 64 or (u & 31) >= 10)
    if op in (9, 10):
        return u < 64 and (u & 31) in (INPUTS if op == 10 else OUTPUTS)
    return op in (11, 12, 14) and u == 0


VALID = bytes(map(legal, range(65536)))


def frame(cmd, tag=0, address=0, data=0):
    if not (
        0 <= cmd < 16 and 0 <= tag < 16 and 0 <= address < 256 and 0 <= data < 65536
    ):
        raise ValueError("field outside frame")
    return cmd << 28 | tag << 24 | address << 16 | data


def xfer(tag, t, r, word=None, poll=True):
    if not (0 <= t < 4 and 0 <= r < 4):
        raise ValueError("invalid lane")
    return frame(
        Cmd.XFER,
        tag,
        128 * (word is not None) + 64 * poll + 16 * t + 4 * r,
        0 if word is None else word,
    )
