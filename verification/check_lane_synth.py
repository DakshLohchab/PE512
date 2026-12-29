"""Audit the generic Yosys netlist after flattening, optimization and SCC checks."""

import json
from collections import Counter
from pathlib import Path

out = Path("build/phase24/synth")
lane = json.loads((out / "lane.json").read_text())["modules"]["pe512_lane"]
clk = lane["ports"]["clk"]["bits"]
cells = Counter()
flops = 0
for name, cell in lane["cells"].items():
    kind = cell["type"]
    cells[kind] += 1
    if kind in {"$_AND_", "$_OR_", "$_XOR_", "$_NOT_", "$_MUX_", "$scopeinfo"}:
        continue
    if not kind.startswith(
        ("$_SDFFE_P", "$_SDFFCE_P", "$_DFFE_P", "$_DFF_P", "$_SDFF_P")
    ):
        raise AssertionError(f"Review unexpected primitive {kind} at {name}")
    if cell["connections"]["C"] != clk:
        raise AssertionError(f"Unexpected clock on {name}")
    flops += 1
if flops != 95:
    raise AssertionError(f"Expected 95 state bits, found {flops}")
result = {
    "clock": "clk",
    "edge": "rising",
    "flops": flops,
    "cells": cells,
    "latches": 0,
    "combinational_loops": 0,
}
(out / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
print("PASS: generic lane synthesis", result)
