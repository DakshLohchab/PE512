# PE-512 V4.1 · Phase 2.4 clocked lane

## Event priority and state

One `pe512_lane` uses a two-bit `LANE_ID` and one existing combinational executor. The parent supplies decoded control strobes, a tagged word, static DIV and WAIT_MAX, synchronized samples, ownership and old queue status. The tag PC must equal the stored PC on every live slot. Sample event and request pins before the rising edge. Read registered state after that edge.

| Priority | Pre-edge condition | Same-edge intent and registered result |
|---|---|---|
| 1 | Reset low or deselected | No activity. Clear all volatile state |
| 2 | HALT | Cancel instruction. Clear enable, blocked and age. Preserve data, timing, PC and terminal flags |
| 3 | RUN | Cancel instruction. Clear all state and set enabled from run_enable |
| 4 | No matching tag | No slot, hold state |
| 5 | Disabled or terminal | Slot only. A word may be unknown |
| 6 | Live slot, count nonzero | Decrement only count, including during a blocked retry |
| 7 | Tick with delay | Reload divider, decrement delay, no attempt |
| 8 | Attempt commits | Reload divider, capture executor result and delay. Clear blocked and age. DONE sets sticky done and pulses stop |
| 9 | Attempt blocks | Reload divider, preserve PC and data, set blocked. Only a bounded WAIT miss increments age |
| 10 | Attempt faults | Reload divider, hold PC and data. Clear blocked and age, set sticky fault and pulse stop. Timeout also pulses timeout_evt |

The last three rows are exclusive. RUN and HALT are mutually exclusive. Only a commit forwards the new PC to fetch. A blocked FIFO request remains visible. The executor decides the outcome using pre-edge status. A WAIT match wins at its limit. FIFO storage, safe output release and global errors remain outside the lane.

## Decision and source identity

**GO for an independently reviewed Phase 2.5 two-lane integration.** All requested gates passed. No Phase 2.5 work was started. This is an uncommitted local diff on `rtl/phase-2-4-lane` based on `aeb8a76a6d3ec2e01989e72533a5fe07ff311341`. No conflict with the Python contract was found. The existing model, tests, firmware, previous modules and evidence are unchanged.

The [source manifest](results/phase-2-4/source.sha256) covers 64 inputs including the complete Makefile, RTL, tests, generators, model and firmware. Its SHA-256 is `2208d145cfde96b9792281d89a70c8447e217bcd84bb2aea7baa512fc2382586`. The [machine summary](results/phase-2-4/summary.json) includes coverage, trace hashes, versions and simulation results. `git diff --check` passed. The review diff consists of the Makefile modification and 18 additions.

## Reference and observations

The original appendix in `verification/vectors/lane_cases.py` produced 20 cases and 1,328 data rows. Binary capture matched SHA-256 `1fc59654455d8c13a748b5819f630231e1628280e133d56111f8339a96a600ec`. The scoreboard drove only the external inputs and pre-edge tag. It compared settled intents before each rising edge, then registered state in ReadOnly. Pin mode used the old OSR for OUT. PUSH data used the old ISR. Disabled, skipped, delayed, cancelled and terminal slots were checked for stray effects.

| Simulation subset | Core edges | Slots | Ticks | Attempts | Commits | Block events | Fault events | Retries | Divider holds | Delay holds |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Reference CSV | 1,328 | 657 | 92 | 69 | 42 | 20 | 7 | 18 | 534 | 23 |
| Additional dividers, counters and branches | 3,172 | 1,586 | 811 | 811 | 811 | 0 | 0 | 0 | 770 | 0 |
| Seed 512 model comparison | 10,240 | 5,120 | 1,660 | 990 | 778 | 145 | 67 | 138 | 1,933 | 670 |

The **14,740 checked edges** exclude setup and the separate native benches. A retry is an attempt following a sticky block. A divider hold is a live slot with nonzero count. A delay hold is a tick without an attempt. Fault events are expected architectural outcomes. All comparisons passed. The final cocotb run simulated 251,831.593 ns with one passing test and no failures or skips.

The random driver reset 160 scenarios of 64 edges each and exercised 144 distinct valid DIV settings. It used the unchanged Chip, including simultaneous host offers and polls. There were 122 skipped blocked slots, 15 timeouts, 11 DONE events, 74 pin writes, 82 PULL requests and 80 PUSH requests. Additional cases covered DIV 0101, 01FF and FF00 hex, DJX/DJY loops, jump and PC wrap, and opposing JBIT and JP inputs.

### Measured checkpoints

| Case | Observation |
|---|---|
| DIV 0180 | Ticks E2, E4, E8, E10, E14, E16 |
| DIV FFFF | Ticks E2, E512 and E1024. Count 255 after E512 gave a 256-slot interval |
| Delay 15 | Commit at E2, next attempt E34, subsequent commit E38 |
| WAIT_MAX 3 | Two misses then E6 match, delay 7, DONE at E22. Third miss faulted at E6 or E42 with DIV 0A00 |
| Long WAIT, native ID 3 | Match on attempt 65,535 committed. Miss on that attempt faulted. Unlimited WAIT blocked 65,537 times with age zero. Limit one matched or faulted on the first attempt |
| Control priority | HALT suppressed pin, PULL, PUSH, explicit fault and timeout intents. Unselected RUN cleared state. Reset and deselect cleared mid-delay. Terminal state persisted and restart cleared it. Icarus checked X words with effects suppressed |
| Live L0 with inactive neighbor | E2 JMP selected 37, E3 sampled 37, E4 committed 605A with X = 5A. Empty PULL plus offer blocked at E6, refetched 38 at E7, and accepted 8123 at E8 |
| Full RX collision | At E36 PUSH blocked while the host removed the old head. E37 refetched PC 40 with ISR 8000 intact. E38 accepted once and cleared ISR. Five total words drained in order, with queue contents preserved across HALT and RUN |

See [observed edge excerpts](results/phase-2-4/checkpoints.csv), [live slots](results/phase-2-4/integration.csv), [short VCD](results/phase-2-4/lane_io.vcd) and [lane XML](results/phase-2-4/lane.xml). CSV fields are decimal except `word_hex` in the integration trace. Blank payloads are unqualified. Each row pairs pre-edge intent with post-edge state.

## Failures and remedies

The compiled inactive stub failed fraction E2 with slot 0 instead of 1. The first timing implementation passed fraction, carry and delay, then failed last_match E2 with age 0 instead of 1. Adding bounded WAIT age, sticky retry and terminal state, and HALT priority resolved the mismatch. Neither run changed model expectations.

Each temporary mutation compiled separately and exited 2 on a functional mismatch in the ordinary checker. The [first-failure records](results/phase-2-4/mutations.json) include stimulus, program, pre-state, expected and observed events and post-state. The temporary sources were removed before the clean rerun.

| Mutation | First case and edge | Field | Expected | Actual |
|---|---|---|---:|---:|
| Drop fractional carry | fraction E4 | count | 1 | 0 |
| Count every core edge | fraction E5 | count | 1 | 0 |
| Timeout one miss early | last_match E4 | timeout_evt | 0 | 1 |
| Forward stale PC | delay E2 | successor_pc | 1 | 0 |
| Clear denied PUSH | full E6 | ISR | 1 | 0 |

## Regression and synthesis

Baseline and clean reruns of doctor, check, check-fifo, check-fetch and check-decode passed. Python quick passed 39/39 twice. Register smoke, 400 FIFO cases with 10,000 stress edges, 600 bank rows with 10,000 paired stress edges, and 101,344 decode comparisons all passed. Previous mutation controls rejected one FIFO, two fetch and three decode faults. Python full passed 39 tests, eight integrated scenarios and 4,096 loopback words in 76.779 s. The 46-case sweep passed and matched the saved CSV byte for byte.

Verilator lint passed for the lane and both native tops. Yosys flattened and synthesized the lane with `-noabc`. Structural checks and zero-loop SCC assertions passed before and after synthesis. The netlist audit found 95 flip-flops on one rising `clk`, zero latches and zero combinational loops. Generic cell counts are in the summary. The 16,666 ps simulated period provides no 60 MHz signoff. Technology mapping, area, physical timing, electrical behavior, formal proof and simultaneous active neighbors remain open. No required check was skipped.

## Reproduction and changes

Linux, GNU Make 4.4.1, Python 3.12.14 with assertions enabled, Icarus and vvp 12.0 stable, cocotb 2.0.1, Verilator package 5.38.0 (CLI `UNKNOWN.REV`). The existing simulator environment was reused. Yosys 0.72, revision fef57373c, was installed separately under ignored `.tools/`. For a fresh checkout use `make setup` if necessary. To reproduce the same synthesis tool use `.venv/bin/python -m venv .tools/yosys-env` and `.tools/yosys-env/bin/python -m pip install yowasp-yosys==0.72.0.0.post1310`.

```sh
sha256sum -c docs/results/phase-2-4/source.sha256
make doctor
make lane-vectors
.venv/bin/python verification/vectors/check_mutation.py
make check-fetch-mutations
make check-decode-mutations
make check-lane-mutations
make check
make check-fifo
make check-fetch
make check-decode
make check-lane
make check-lane-synth
.venv/bin/python -m pe512 full --out build/phase24/full
.venv/bin/python tools/sweep_review.py > build/phase24/sweep.csv
cmp docs/results/sweep.csv build/phase24/sweep.csv
git diff --check
git status --short
```

The Makefile adds lane gates. `rtl/pe512_lane.sv` is the only new production block. Under `verification/` the new files are `tb_pe512_lane.sv`, `tb_pe512_lane_io.sv`, `check_lane.py`, `lane_synth.ys`, `check_lane_synth.py` and `vectors/{lane_cases,lane_rows,check_lane_mutations}.py`. Documentation and compact evidence are in this report and [its results directory](results/phase-2-4/). The [evidence archive](results/phase-2-4/evidence.zip) includes baseline and final logs, the initial failing traces, mutation logs, XML, control VCD, sweep, Python summary and synthesis log. Full traces stay under `build/pe512_lane/` as `observed.csv`, `lane.vcd`, `lane_io.vcd` and `cocotb/pe512_lane.fst`.
