#!/bin/bash
set -euo pipefail
p=build/phase3/startup
mkdir -p "$p"
iverilog -g2012 -Wall -s startup -o "$p/sim" rtl/*.sv verification/{pe512_fetch_memory,controller_fixture,phase3/startup}.sv
cd "$p"
for mode in 1 0 2; do
    mkdir -p "$mode"
    (cd "$mode"; timeout 210 vvp ../sim +MODE="$mode" | tee run.log; grep -q '^PASS ' run.log)
done
