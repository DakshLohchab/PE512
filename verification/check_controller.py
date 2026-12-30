"""Four-state cold lifetimes and cancellation at the physical read return."""

import cocotb
from cocotb.triggers import Timer


@cocotb.test(timeout_time=2, timeout_unit="ms")
async def retention(d):
    assert __debug__
    d.clk.value = 0
    d.uio_in.value = 0

    async def clock(raw=4, n=1, rst=1, ena=1, cold=0):
        d.ui_in.value = raw
        d.rst_n.value = rst
        d.ena.value = ena
        d.cold.value = cold
        for _ in range(n):
            await Timer(8, unit="ns")
            d.clk.value = 1
            await Timer(8, unit="ns")
            d.clk.value = 0
        if not rst or not ena:
            assert (int(d.uo_out.value), int(d.uio_out.value), int(d.uio_oe.value)) == (
                2,
                0,
                0,
            )
            assert int(d.after_edge.value) == int(d.after_edge.value) >> 96 << 96 | 2

    async def raw(word, old, read=False, cancel=0):
        await clock(0, 8)
        got = 0
        for i in reversed(range(32)):
            m = word >> i & 1
            await clock(m * 2, 2)
            got = got * 2 + (int(d.uo_out.value) & 1)
            await clock(m * 2 + 1, 8)
            await clock(m * 2, 8)
        assert got == old, (hex(word), hex(got), hex(old))
        await clock(0, 8)
        await clock(4, 3)
        assert bool(int(d.uo_out.value) & 2) != read
        assert int(d.after_edge.value) >> 31 & 1 == read
        await clock(rst=int(cancel != 1), ena=int(cancel != 2))
        await clock(n=8)
        assert int(d.uo_out.value) & 3 == 2

    for cancel in (1, 2):
        await clock(rst=0, cold=1)
        assert int(d.after_edge.value) >> 96 == 0
        await clock(n=8)
        await raw(0x21000000, 0, True)
        assert int(d.uo_out.value) == 6
        await raw(0xA2004000, 0x71000000)
        await raw(0x1300A55A, 0x02000000)
        await raw(0x24000000, 0x03000000, True, cancel)
        assert int(d.uo_out.value) == 2
        await raw(0x25000000, 0, True)
        await raw(0x46150000, 0x0500A55A)
        await raw(0, 0x06150000)
    print(
        "PASS two cold lifetimes, physical X masking, reset and disable before return"
    )
