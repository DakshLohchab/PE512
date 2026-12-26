"""Bounded cycle traces and change-only wire logs. Time columns are absolute."""

import csv
from collections import deque
from hashlib import sha256
from pathlib import Path

FIELDS = {
    "clk": 1,
    "ui_in": 8,
    "uo_out": 8,
    "uio_out": 8,
    "uio_oe": 8,
    "uio_resolved": 8,
    "irq": 1,
    "ready": 1,
    "return_A": 10,
    "return_B": 10,
    "pc0": 7,
    "pc1": 7,
    "pc2": 7,
    "pc3": 7,
    "slot": 4,
    "tick": 4,
    "attempt": 4,
    "commit": 4,
    "counts0": 8,
    "counts1": 8,
    "counts2": 8,
    "counts3": 8,
    "host_commit": 1,
    "host_tag": 4,
    "grant_tx": 1,
    "grant_rx": 1,
    "credit": 12,
    "timeout": 4,
    "error": 15,
}


def row(c, p, b):
    def tag(bank):
        r = bank.returned
        return 512 | (r[0] << 7) | r[1] if r else 0

    return (
        c.cycle,
        1,
        c.s1 & 255,
        *p,
        b.world.bus.line,
        p.uo_out >> 2 & 1,
        p.uo_out >> 1 & 1,
        *map(tag, c.banks),
        *(l.pc for l in c.lanes),
        c.slot,
        c.tick,
        c.attempt,
        c.commit,
        *(len(l.tx) + 16 * len(l.rx) for l in c.lanes),
        int(c.host_commit is not None),
        ((c.host_commit or 0) >> 24) & 15,
        int(c.grant[3]) if c.grant else 0,
        int(c.grant[4]) if c.grant else 0,
        b.credit,
        c.error >> 10 & 15,
        c.error,
    )


class Wave:
    """Stream change records. Convert absolute offsets to ps to avoid drift."""

    ids = tuple(chr(33 + i) for i in range(len(FIELDS)))
    widths = tuple(FIELDS.values())

    def __init__(self, path):
        self.f = path.open("w")
        self.f.write("$timescale 1ps $end\n$scope module pe512 $end\n")
        for k, (name, width) in enumerate(FIELDS.items()):
            self.f.write(f"$var wire {width} {self.ids[k]} {name} $end\n")
        self.f.write("$upscope $end\n$enddefinitions $end\n")
        self.prev = [None] * len(FIELDS)
        self.origin = None

    def add(self, data):
        cycle, *values = data
        if self.origin is None:
            self.origin = cycle
        t = (cycle - self.origin) * 2
        self.f.write(f"#{t * 25000 // 3}\n")
        for k, v in enumerate(values):
            if k and v == self.prev[k]:
                continue
            if self.widths[k] == 1:
                self.f.write(f"{v}{self.ids[k]}\n")
            else:
                self.f.write(f"b{v:b} {self.ids[k]}\n")
        self.prev = values
        self.f.write(f"#{(t + 1) * 25000 // 3}\n0!\n")


class Capture:
    def __init__(self, path, cycles=8192):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)
        self.length = cycles
        self.recent = deque(maxlen=192)
        self.wave = Wave(self.path / "core.vcd") if cycles else None
        self.first = None
        self.host = []
        self.triggered = False
        self.digest = sha256()

    def __call__(self, c, p, b):
        # Stream fixed-width pin, timing and PC observations without idle rows.
        a, d, e, f = c.lanes
        self.digest.update(
            bytes((*p, c.slot, c.tick, c.attempt, c.commit, a.pc, d.pc, e.pc, f.pc))
        )
        if self.first is None:
            self.first = c.cycle
        if c.host_commit is not None:
            self.host.append(
                (
                    c.cycle,
                    format(c.host_commit, "08X"),
                    format(c.reply, "08X"),
                    b.credit,
                )
            )
        if c.cycle - self.first < self.length:
            self.wave.add(row(c, p, b))
        if (
            c.events
            or c.host_commit is not None
            or c.cycle - self.first < self.length
            or c.cycle % 32 == 0
        ):
            self.recent.append(row(c, p, b))
        if c.error and not self.triggered:
            self.triggered = True
            self.window("fault")

    def window(self, name):
        csvfile(self.path / (name + ".csv"), ["cycle", *FIELDS], self.recent)
        window = Wave(self.path / (name + ".vcd"))
        with window.f:
            for data in self.recent:
                window.add(data)

    def save(self, world):
        if self.wave:
            self.wave.f.close()
        csvfile(
            self.path / "host.csv",
            ["cycle", "request_hex", "prepared_hex", "credit"],
            self.host,
        )
        if not world:
            return
        csvfile(self.path / "i2c.csv", ["quantum", "event"], world.i2c.events)
        csvfile(self.path / "uio.csv", ["quantum", "resolved_scl_sda"], world.bus.log)
        csvfile(
            self.path / "drive.csv",
            ["quantum", "out", "oe", "resolved"],
            world.bus.drive_log,
        )
        csvfile(
            self.path / "peers.csv",
            ["quantum", "fixed", "other_oe", "other_out", "miso", "rx"],
            ((q, *v) for q, v in world.peers),
        )
        csvfile(
            self.path / "spi.csv",
            ["index", "mosi_word", "miso_word"],
            (
                (i, x, y)
                for i, (x, y) in enumerate(
                    zip(world.spi.tx, world.spi.rx, strict=False)
                )
            ),
        )
        csvfile(
            self.path / "uart.csv",
            ["direction", "start_q", "byte"],
            (
                (name, q, d)
                for name, m in [("TX", world.uart), ("RX", world.uart_in)]
                for q, d in zip(m.starts, m.words, strict=False)
            ),
        )


def csvfile(path, head, data):
    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(head)
        writer.writerows(data)
