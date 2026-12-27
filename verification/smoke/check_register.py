"""Exercise Python/VPI scheduling and the existing model import in the simulator."""

from random import Random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ReadOnly, RisingEdge

from pe512 import Chip


@cocotb.test(timeout_time=5, timeout_unit="us")
async def register_scoreboard(dut):
    rng = Random(512)
    model = Chip()
    dut.rst_n.value = 0
    dut.enable.value = 0
    dut.data.value = model.step(rst_n=False).uo_out
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start(start_high=False))
    expected = 0
    for cycle in range(256):
        await RisingEdge(dut.clk)
        await ReadOnly()
        assert int(dut.result.value) == expected, f"cycle {cycle}"
        await FallingEdge(dut.clk)
        reset = cycle % 31 == 0
        enable = rng.randrange(2)
        data = rng.randrange(256)
        dut.rst_n.value = int(not reset)
        dut.enable.value = enable
        dut.data.value = data
        if reset:
            expected = 0
        elif enable:
            expected = data
