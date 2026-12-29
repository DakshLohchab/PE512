"""Replay recorded RTL outputs into fresh devices and check every raw input."""

import gzip
import json
from itertools import pairwise
from pathlib import Path

from pe512.chip import Pins
from pe512.devices import I2CTarget, SPITarget, UARTSource, World
from pe512.scenario import vectors
from verification.spi_replay import FIELDS, read_csv


def audit(path, name, summary):
    prefix = path / ("service-" + name)
    frames = read_csv(prefix.with_suffix(".csv"))
    with gzip.open(prefix.with_suffix(".stim.gz"), "rt") as stream:
        raw = stream.read().splitlines()
    n = int(raw[0].split()[-1])
    stim = [int(line, 16) for line in raw[1:]]
    assert n == len(stim) == summary["edges"]
    # Measure the sampled waveform, including setup and recovery time.
    changes = [i for i in range(1, n) if (stim[i] ^ stim[i - 1]) & 1]
    assert len(changes) == 64 * len(frames)
    high = [i for i in range(1, n) if (stim[i] & 4) and not stim[i - 1] & 4]
    low = [i for i in range(1, n) if (stim[i - 1] & 4) and not stim[i] & 4]
    assert len(low) == len(high) == len(frames)
    intervals = set()
    for i, f in enumerate(frames):
        clocks = changes[64 * i : 64 * (i + 1)]
        assert clocks[0] - low[i] == high[i] - clocks[-1] == 8
        if i:
            assert low[i] - high[i - 1] >= 8
        periods = [b - a for a, b in pairwise(clocks)]
        if i < 24:
            assert set(periods) == {30}
        else:
            assert set(periods) == {7, 8} and all(
                a + b == 15 for a, b in pairwise(periods)
            )
        intervals.update(periods)
        assert f["edge"] == high[i] + 3
    start = frames[24]["start"] - 18
    tx, rx = vectors(1)
    world = World(
        UARTSource(rx[1], start + 1517), SPITarget(rx[2]), I2CTarget(rx[3]), rise=5
    )
    world.bus.cutoff = summary["halt_cycle"] * 2
    commits = []
    pins = Pins(2, 0, 0)
    pops = [[] for _ in range(4)]
    pushes = [[] for _ in range(4)]
    old_isr = 0
    with gzip.open(prefix.with_suffix(".trace.gz"), "rt") as f:
        for e, (line, raw) in enumerate(zip(f, stim, strict=True), 1):
            data = line.split()
            row = dict(zip(FIELDS, data, strict=True))
            if int(row["flags"], 16) & 8:
                commits.append(e)
            q = 2 * e
            if q > start:
                ui, pad = world.inputs(q, pins)
                assert raw & 0xFFF8 == ui | pad << 8, (name, e, raw, ui, pad)
            pins = Pins(*(int(row[k], 16) for k in ("uo", "out", "oe")))
            if q > start:
                world.after(q, pins)
            pulled, pushed = int(row["pulled"], 16), int(row["pushed"], 16)
            for lane in range(4):
                if pulled >> lane & 1:
                    pops[lane].append(int(row["osr"], 16) >> (16 * lane) & 65535)
                if pushed >> lane & 1:
                    pushes[lane].append(old_isr >> (16 * lane) & 65535)
            old_isr = int(row["isr"], 16)
    assert commits == [f["edge"] for f in frames]
    gaps = [b - a for a, b in pairwise(commits[24:-2])]
    assert gaps == summary["gaps"]
    assert world.uart.words == summary["uart_tx"] and not world.uart.errors
    assert (
        world.uart_in.words == rx[1][: len(world.uart_in.words)]
        and not world.uart_in.errors
    )
    assert world.spi.tx == summary["spi_tx"] and world.spi.rx == summary["spi_rx"]
    world.i2c.verify()
    events = [s for q, s in world.i2c.events if q < world.bus.cutoff]
    assert (
        events.count("P") == summary["i2c_stops"]
        and events.count("Sr") == summary["i2c_sr_count"]
    )
    expected = [[], [v << 8 for v in rx[1]], rx[2], rx[3]]
    for i in range(4):
        assert pops[i] == tx[i][: len(pops[i])]
        assert pushes[i] == expected[i][: len(pushes[i])]
        assert pushes[i] == summary["rx"][i] + summary["trailing"][i]["rx"]
        assert len(pops[i]) == summary["trailing"][i]["pulled"]
    print(
        "PASS device replay",
        name,
        "commit gaps",
        min(gaps),
        max(gaps),
        "half cycles",
        sorted(intervals),
    )
    return {
        "commits": commits,
        "intervals": sorted(intervals),
        "i2c": events,
        "pulls": pops,
        "pushes": pushes,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    path = Path("build/phase27/integration")
    services = json.loads((path / "summary.json").read_text())["services"]
    results = {
        name: audit(path, name, services[name])
        for name in ("540", "570", "vary", "570-nop")
    }
    (path / "devices.json").write_text(json.dumps(results, indent=2) + "\n")
