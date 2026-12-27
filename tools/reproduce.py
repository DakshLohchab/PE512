"""Run from either repository root to reproduce delayed UART and monitor gaps."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from tests.test_wire import CFG, I2CTarget, UARTSource, World, device

for clock, stretch in [(9, 0), (3, 161)]:
    b = device(
        3,
        "i2c",
        lambda q, stretch=stretch, clock=clock: World(
            i2c=I2CTarget([170, 187], stretch=stretch, stretch_on=clock), rise=5
        ),
        [0xA000, 0x5A00, 0x3300, 0xA100],
    )
    b.advance(b.q + 90000)
    m = b.world.i2c
    sr = next(t for t, e in m.events if e == "Sr")
    rise = max(t for t, v in b.world.bus.log if t < sr and v == 3)
    try:
        m.verify()
        result = "accepted"
    except AssertionError as exc:
        result = str(exc)
    print(
        f"{clock=} {stretch=} rise_q={rise} Sr_q={sr} setup={sr - rise} period={min(m.period)} measured={getattr(m, 'sr_setup', None)} verify={result}"
    )

for limit in (CFG[26], 0 if CFG[26] else 320):
    b = device(1, "uart_rx", lambda q: World(), cfg={**CFG, 26: limit})
    run = 2 * b.commits[-1]
    b.world.source = UARTSource([85], run + 120000)
    b.advance(run + 133000)
    b.flush()
    error = b.read(4, 1)
    count = b.read(4, 28) >> 4
    print(
        f"{run=} start={b.world.uart_in.starts} limit={limit} wire={b.world.uart_in.words} error=0x{error:04X} count={count} words={[hex(b.read(6, 1)) for _ in range(count)]}"
    )
