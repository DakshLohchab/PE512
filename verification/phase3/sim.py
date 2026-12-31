"""Phase 3 transport. Only raw pins, reset, enable and lifetime go into the RTL."""

import ctypes as C
import gzip
import hashlib
import json
import struct
from pathlib import Path

from pe512.chip import Pins
from pe512.host import Bus
from verification import controller_trace as ct

if not __debug__:
    raise RuntimeError("enable Python assertions")
ROOT = ct.ROOT = Path("build/phase3")
OUT = ROOT / "results"
OUT.mkdir(exist_ok=True, parents=True)
lib = C.CDLL(str(ROOT / "bridge/bridge.so"))
ptr = C.c_void_p
lib.create_sim.argtypes = [C.c_int]
lib.create_sim.restype = ptr
lib.tick.argtypes = [ptr, C.c_uint32]
lib.initial_state.argtypes = [ptr]
lib.tick.restype = lib.initial_state.restype = C.c_uint64
lib.close_sim.argtypes = [ptr]
lib.close_sim.restype = None
lib.replay.argtypes = [ptr, ptr, C.c_int, C.c_int, ptr, ptr, ptr]
PROBE = struct.Struct("<IIIHHQQI")


def digest(data):
    h = hashlib.sha256()
    view = memoryview(data)
    for pos in range(0, len(view), 65536):
        h.update(view[pos : pos + 65536])
    return h.hexdigest()


def save(name, obj):
    (OUT / (name + ".json")).write_text(json.dumps(obj, indent=2) + "\n")


def pack(path, data):
    with (
        path.open("wb") as f,
        gzip.GzipFile(fileobj=f, mode="wb", mtime=0, compresslevel=2) as z,
    ):
        for i in range(0, len(data), 65536):
            z.write(memoryview(data)[i : i + 65536])


def buffer(data):
    return C.addressof(C.c_char.from_buffer(data))


class Live:
    """Bus-compatible rising edge. MISO, READY and the commit strobe come from RTL."""

    def __init__(self, seed=0, candidate=False):
        self.sim = lib.create_sim(seed)
        self.candidate = int(candidate) << 20
        self.initial = lib.initial_state(self.sim)
        self.cycle = 0
        self.host_commit = None
        self.capture = bytearray()
        self.pins = Pins(2, 0, 0)
        self.enabled = False
        self.runs = 0

    def step(self, ui_in=4, uio_in=0, rst_n=True, ena=True):
        if self.cycle == 0:
            assert not rst_n
        raw = (
            ui_in
            | uio_in << 8
            | rst_n << 16
            | ena << 17
            | (self.cycle == 0) << 18
            | self.candidate
        )
        val = lib.tick(self.sim, raw)
        self.cycle += 1
        self.known = val >> 32
        uo, data, oe = val & 255, val >> 8 & 255, val >> 16 & 255
        self.host_commit = 0 if val >> 24 & 1 else None
        if val >> 26 & 1:
            self.enabled = True
            self.runs += 1
        if val >> 27 & 1 or not rst_n or not ena:
            self.enabled = False
        if not self.enabled:
            assert not oe and not data, ("drive while halted", self.cycle)
        self.capture.extend((ui_in, uio_in, uo, data, oe))
        self.pins = Pins(uo, data, oe)
        return self.pins

    def close(self):
        lib.close_sim(self.sim)


def live_bus(seed=0, candidate=False):
    chip = Live(seed, candidate)
    chip.step(rst_n=False)
    return Bus(chip)


def window(name, data, stride, edge):
    begin = max(edge - 33, 0)
    return {
        name: [
            data[j : j + stride].hex()
            for j in range(begin * stride, min(len(data), (edge + 32) * stride), stride)
        ]
    }


def observed(b, name, first):
    """Original 112-byte stream and parallel passive observations from a second run."""
    chip = b.chip
    pins = bytearray(5 * chip.cycle)
    extra = bytearray(36 * (chip.cycle - first + 1))
    diff = bytearray(112)
    err = lib.replay(
        chip.stim.buffer_info()[0],
        buffer(chip.trace),
        chip.cycle,
        first - 1,
        buffer(pins),
        buffer(extra),
        buffer(diff),
    )
    if err:
        e = abs(err)
        if err < 0:
            # The C++ queue checker stops on an illegal pop. Rerun just
            # the raw inputs without touching that queue for the pin window.
            handle = lib.create_sim(0)
            try:
                for i in range(min(chip.cycle, e + 32)):
                    raw = chip.stim[i]
                    value = lib.tick(handle, raw)
                    if i >= e - 33:
                        pins[5 * i : 5 * i + 5] = (raw & 65535).to_bytes(
                            2, "little"
                        ) + (value & 0xFFFFFF).to_bytes(3, "little")
            finally:
                lib.close_sim(handle)
        save(
            name + "-first",
            dict(
                edge=e,
                queue=err < 0,
                actual=diff.hex(),
                **window("stim", chip.stim.tobytes(), 4, e),
                **window("expected", chip.trace, 112, e),
                **window("pins", pins, 5, e),
            ),
        )
        raise AssertionError(
            (name, err, diff.hex(), chip.trace[(e - 1) * 112 : e * 112].hex())
        )
    return pins, extra
