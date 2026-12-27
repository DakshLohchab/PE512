"""From the checkout under test, independently measure resolved I2C wires.

Print a nominal row then 45 stretched rows. Exit nonzero on any timing miss.
"""

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from tests.test_wire import I2CTarget, World, device

LIMITS = {
    "sr_setup": 564,
    "period": 1200,
    "low": 564,
    "high": 480,
    "setup": 30,
    "free": 564,
}


def trial(rise, stretch, clock):
    target = I2CTarget([0xAA, 0xBB], address=0x50, stretch=stretch, stretch_on=clock)
    b = device(
        3,
        "i2c",
        lambda q: World(i2c=target, rise=rise),
        [0xA000, 0x5A00, 0x3300, 0xA100],
    )
    b.advance(b.q + 90000)
    m = b.world.i2c
    assert bool(target.stretches) == bool(stretch)
    assert [e for _, e in m.events[:9]] == [
        "S",
        "A0 ACK",
        "5A ACK",
        "33 ACK",
        "Sr",
        "A1 ACK",
        "AA ACK",
        "BB NACK",
        "P",
    ]
    assert m.bytes[-2:] == [(0xAA, 0), (0xBB, 1)]

    # Reconstruct setup and periods without using monitor events or CPU state.
    previous = 3
    active = False
    last_rise = None
    sr = []
    periods = []
    for q, line in b.world.bus.log:
        if previous & line & 2 and (line ^ previous) & 1:
            if not line & 1 and active:
                assert last_rise is not None
                sr.append(q - last_rise)
            active = not line & 1
            last_rise = None
        if active and not previous & 2 and line & 2:
            if last_rise is not None:
                periods.append(q - last_rise)
            last_rise = q
        previous = line
    assert len(sr) == 1 and periods == m.period
    if hasattr(m, "sr_setup"):
        assert sr == m.sr_setup
    minima = {
        name: min(sr if name == "sr_setup" else getattr(m, name)) for name in LIMITS
    }
    passed = all(minima[k] >= limit for k, limit in LIMITS.items())
    if passed:
        m.verify()
    return [rise, stretch, clock, len(target.stretches), *minima.values(), int(passed)]


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(
        [
            "rise_q",
            "stretch_q",
            "clock_position",
            "stretches",
            *(k + "_q" for k in LIMITS),
            "timing_pass",
        ]
    )
    cases = [(5, 0, 9)] + [
        (r, 161, k) for r in (0, 5, 34, 60, 120) for k in range(1, 10)
    ]
    failures = 0
    for case in cases:
        row = trial(*case)
        out.writerow(row)
        failures += 1 - row[-1]
    if failures:
        raise SystemExit(f"{failures} timing failures")


if __name__ == "__main__":
    main()
