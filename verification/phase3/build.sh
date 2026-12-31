#!/bin/bash
set -euo pipefail
p=build/phase3
src=verification/phase3
files=(rtl/*.sv verification/pe512_fetch_memory.sv verification/controller_fixture.sv)
mkdir -p "$p"
verilator-cli --cc --exe --build -j 2 --assert -Wall --x-initial unique --top-module probe --Mdir "$p/bridge" \
    -CFLAGS '-fPIC' -LDFLAGS '-shared' -o bridge.so "${files[@]}" "$src/probe.sv" "$PWD/$src/bridge.cpp"
verilator-cli --cc --exe --build -j 2 --assert -Wall --top-module controller_fixture \
    --Mdir "$p/native" "${files[@]}" "$PWD/verification/controller.cpp"
