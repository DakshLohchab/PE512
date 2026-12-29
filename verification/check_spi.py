"""Direct four-state transport checks with raw transitions and cancellation."""

import cocotb
from cocotb.triggers import Timer


@cocotb.test(timeout_time=2, timeout_unit="ms")
async def transport(d):
    assert __debug__
    d.clk.value = 0
    d.response.value = 0x859ADC61
    d.return_data.value = 0xF00DBEEF
    d.defer.value = d.return_valid.value = 0

    def get(*keys):
        return tuple(int(getattr(d, k).value) for k in keys)

    async def edge(raw, reset=False, disable=False, end=0):
        before = None if reset else get("miso", "ready")
        d.rst_n.value = not reset
        d.ena.value = not disable
        d.pins.value = raw
        await Timer(7, unit="ns")
        if before is not None:
            assert before == get("miso", "ready")
        assert get("frame_end", "valid", "frame_error") == (
            int(bool(end)),
            int(end == 1),
            int(end == -1),
        )
        d.clk.value = 1
        await Timer(8, unit="ns")
        assert int(d.count.value) <= 33
        if disable or reset:
            assert get(
                "active", "count", "word", "reply", "pending", "ready", "miso"
            ) == (0, 0, 0, 0, 0, 1, 0)
        d.clk.value = 0
        await Timer(1, unit="ns")

    async def hold(raw, n=3):
        for _ in range(n):
            await edge(raw)

    async def cancel(disable):
        await edge("xxx", reset=not disable, disable=disable)
        await hold(4, 5)
        assert get("active", "pending", "reply", "ready", "miso") == (0, 0, 0, 1, 0)

    async def finish(n):
        await hold(4, 2)
        await edge(4, end=1 if n == 32 else -1)

    await edge("xxx", reset=True)
    await hold("1xx")
    await hold(4)
    for _ in range(6):
        await hold(5)
        await hold(4)
    assert get("active", "count", "ready", "miso") == (0, 0, 1, 0)
    # Simultaneous CS and SCLK transitions on both boundaries.
    await hold(1)
    await hold(0, 100)
    assert get("active", "count", "ready") == (1, 0, 0)
    await hold(5, 2)
    await edge(5, end=-1)
    await hold(4)
    assert get("count", "reply") == (0, 0x10000000)
    for n in (0, 1, 30, 31, 32, 33, 48, 64, 96):
        old = int(d.reply.value)
        await hold(0)
        for j in range(n):
            mask = (0xA3CE5251 >> (31 - j % 32) & 1) << 1
            assert get("miso", "ready") == (old >> max(31 - j, 0) & 1, 0)
            await hold(mask | 1)
            assert int(d.count.value) == min(33, j + 1)
            await hold(mask)
        if n >= 32:
            assert int(d.miso.value) == old & 1
        await finish(n)
        assert get("ready", "miso", "reply") == (
            1,
            0,
            0x859ADC61 if n == 32 else 0x10000000,
        )
        if n == 32:
            assert int(d.word.value) == 0xA3CE5251
    d.defer.value = 1
    for disable in (False, True):
        for position in range(34):
            await hold(0)
            for _ in range(min(position, 32)):
                await hold(3)
                await hold(2)
            if position < 32:
                await hold(3, 2)
            else:
                await hold(4, 2)
                if position == 33:
                    await edge(4, end=1)
                    assert get("pending", "ready") == (1, 0)
                    d.return_valid.value = 1
            await cancel(disable)
            d.return_valid.value = 0
    print("PASS lengths=9 cancellation=68 inactive-X stuck stray coincident")
