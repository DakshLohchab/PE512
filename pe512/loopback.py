from random import Random
from time import perf_counter

from .asm import assemble, firmware
from .chip import Chip
from .devices import SPITarget, World
from .host import Bus, Scheduler
from .spec import Cmd


def loopback():
    start = perf_counter()
    rng = Random(4096)
    words = [rng.randrange(65536) for _ in range(4096)]
    bus = Bus(Chip())
    bus.boot(
        [assemble("DONE")] * 2 + [firmware("spi")],
        {3: 9, 4: 3 << 3 | 3 << 6 | 3 << 9},
        {2: words[:4]},
    )
    w = World(spi=SPITarget(loopback=True))
    bus.world = w
    bus.issue(Cmd.RUN, d=4)
    host = Scheduler([[], [], words, []], bus.pending)
    host.run(bus, 66)
    m = w.spi
    assert bus.chip.error == 0 and m.tx == m.rx == words == host.rx[2]
    assert not bus.chip.lanes[2].rx and not bus.chip.lanes[2].tx
    assert len(m.edges) == 131072 and sum(bit for _, bit in m.edges) == 65536
    assert len(m.selected) == 2 and m.partial == 0
    assert m.edges[-1][0] - m.edges[0][0] == 60 * 131071
    return {
        "words": len(m.rx),
        "rising": 65536,
        "falling": 65536,
        "half_ticks": 15,
        "word_ticks": 480,
        "frames": host.frames,
        "seed": 4096,
        "seconds": round(perf_counter() - start, 3),
        "trailing_polls_cycles": host.halt - m.edges[-1][0] // 2,
    }
