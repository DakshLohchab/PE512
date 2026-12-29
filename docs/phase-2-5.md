# PE-512 V4.1 Phase 2.5 — Two lanes sharing one bank

**Recommendation — proceed to Phase 2.6 after independent review.** On each bank, the even lane changed TX at E2, E6, E10, E14 and E18 both when the odd lane timed out and when it succeeded. The odd fault displaced zero transitions. All 342 reference rows matched, including 37 fields per row. No unresolved verification failures remain within this scope.

Local branch `rtl/phase-2-5-pair` starts at [2fc0a8e14b06406a3310f7a43739f526453cd57a](https://github.com/DakshLohchab/PE512/commit/2fc0a8e14b06406a3310f7a43739f526453cd57a). This report covers the uncommitted diff. No push, PR, merge or Phase 2.6 work was performed. The [71-input manifest](results/phase-2-5/source.sha256) identifies the source under test. Of the 64 Phase 2.4 inputs, only the Makefile changed. The existing model, tests, firmware, RTL and reference evidence remain intact.

## Integration contract

[pe512_pair.sv](../rtl/pe512_pair.sv) adds one parameterized production block. Each instance contains one existing fetch bank, two complete lanes with their executors, four independent 4 × 16 FIFOs, and a combinational decode for safe pin selection. The program memory stays external. The fixture alone supplies a synchronous 256 × 16 memory, raw input 0 through two flip-flops, registered pin 5 with low idle and a sticky error collector.

- BANK_ID 0 maps to L0/L1 and 1 maps to L2/L3. Even signals occupy the low slice. All state uses rising `clk`. Reset and deselection clear volatile state. HALT cancels accesses and returns, preserves queues and diagnostics and clears enable, blocked and WAIT age. RUN primes address zero, resets execution state and preserves queues and sticky errors.
- The parent validates global commands, DIV, JP, ownership and image completeness. It issues one accepted command per edge. A valid RUN with a zero local mask starts this bank with both lanes inactive. An invalid global RUN produces no strobe. Halted host reads return the physical address and data one edge later. Host writes have no response. Only a selected halted FLUSH clears both queues of that lane.
- The pair takes synchronized logical samples and three ownership bits per output from pin 5 upward. Ownership encodes the global lane ID plus one. Pin ID, mode and zero-based owner ID are qualified by the two-bit pin-write mask. The fixture restores TX only on an owner stop or global control. Fault and timeout pulses set bits 6+i and 10+i for global lane i.
- The scheduler alternates even and odd windows regardless of readiness. The full returned lane ID qualifies each executor. A valid return selects the matching combinational successor, using the committed next PC or the held PC. The scheduler captures it on that edge. No extra register, bypass, shared grant loop or added memory port is present.
- FIFO requests use old empty, head and full signals. The host gets independent grants, pre-edge heads and counts and the next counts. The tests compare grants and pending data before the edge, then check both pointers and every occupied word in order after the edge.

## Observed timing

RUN at E0 primed address 0. E1 sampled 0 without a return. E2 sampled 128 and committed the even HIGH. At E3 the odd WAIT first missed. Its age was 2 at E5. The even LOW committed at E6. Values below come from the [bank A](results/phase-2-5/bank0.csv) and [bank B](results/phase-2-5/bank1.csv) diagnostic traces. Addresses are physical and decimal. Instruction words and errors in this table are hexadecimal.

| Edge | Case 0, timeout | Case 1, raw rise E5 | Bank comparison |
|---|---|---|---|
| E7 | WAIT faults, age clears, TX low | Stage two is high, WAIT commits to PC 1 | Both read address 2. Only the timeout sets ERROR, 0880 for L1 or 2200 for L3 |
| E8 | Sample 128 | Sample 129 | L0 or L2 returns PC 2, word 1000. Commit selects 0, PC and post-edge prime are 0 |
| E9 | Stopped odd slot, no effect | Odd DONE commits | Both sample address 0 and have the even PC 0 read pending |
| E10 | TX rises | TX rises | L0 or L2 returns 8125 and drives pin 5 HIGH |

A raw rise at E4 or E5 met the deadline. E6 missed. HALT at E7 suppressed the timeout. HALT at E10 suppressed HIGH and retained the earlier error. Separate rows covered unequal dividers, no limit and a one-miss limit. The nominal transition list was checked only in the relevant scenarios.

**Diagnosing an E12 rise.** Find the last correct LOW at E6, then check the E7 read of address 2 and the odd stop. If E8 has no valid even tag or no memory request, inspect cancellation and any local stall feeding the bank. With an E8 jump commit, compare its pre-edge successor and post-edge prime against zero. If the lane becomes 0 but the prime becomes 2, E9 rereads the jump. Check the return-tag mux and any extra PC register. If E9 samples 0 and E10 returns 8125, inspect tick, delay, ownership, write mode and pin registration. A correct registered output changes immediately after E10.

## Simulation coverage

The [appendix](../verification/vectors/pair_cases.py) is byte-identical to the v2 Python block. It checked both model iteration orders. Each of 18 scenarios reset, loaded and read back all 256 physical words through the host port, then ran 19 measured edges. Only setup and stimuli were driven. The scoreboard used settled inputs before each rising edge and ReadOnly afterward. Unknown consumed values fail. The original and [observed CSV](results/phase-2-5/observed.csv) both hash to `3da35f2e3c354496d0a7146a6445457d93b914139a16fefd3263eedd0e033292`.

| Additional gate | Measured outcome per bank |
|---|---|
| Four-state Icarus | An unwritten disabled odd return carried X without effects. HALT, reset and deselection each cancelled a pending host read and fetch at E1 through E5. All 15 fetch cancellations restarted cleanly |
| Directed control and datapath | All four masks, PC 127 wrap, FFFF divider carry, JP 17 versus input 0, invalid pin indices, explicit FAULT, DONE, denied OUT retaining OSR 5123 and owner restoration passed |
| Live FIFO collisions | Even empty PULL plus offer at E2 blocked and retried at E4. Full PUSH plus poll at E24 kept ISR 8000 until E26. Odd orientation occurred one edge later. Ordered drains, HALT/RUN preservation, selected flush and reset/deselect with both directions occupied passed |
| Independent isolation | 2 observed orientations × 6 neighbor programs × 128 edges = 1,536 edges. Useful work was compared with long WAIT, empty PULL, full PUSH, DONE and FAULT. All 1,280 variant edges matched the reference lane's registers, events, shifters, queue data and TX. Aggregate errors were checked separately |
| Seeded Chip comparison | 40 runs × 256 edges = 10,240 additional paired edges, seed 512. Same local stimulus applied to each bank ID. Divider, wait limits, ownership, raw bits, programs, XFER directions and payloads varied |

The host driver arms the reference shifter and CS history on a decoded command edge and calls the original Chip.step with the real raw input. It preserves both input stages, which are checked after every measured edge. The earlier simultaneous helper overwrites stage two and is used only by the supplied appendix. No serial host timing is inferred from this driver.

### Seeded counters

| Lane | Live slots | Idle edges | Attempts | Commits | Blocks | Retries | Retry commits | TX / RX collisions | Empty / full collisions | Timeouts |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| L0 | 4,782 | 5,458 | 3,397 | 2,748 | 645 | 639 | 187 | 88 / 97 | 34 / 40 | 4 |
| L1 | 4,640 | 5,600 | 3,479 | 2,586 | 889 | 884 | 226 | 118 / 92 | 65 / 37 | 4 |
| L2 | 4,782 | 5,458 | 3,397 | 2,748 | 645 | 639 | 187 | 88 / 97 | 34 / 40 | 4 |
| L3 | 4,640 | 5,600 | 3,479 | 2,586 | 889 | 884 | 226 | 118 / 92 | 65 / 37 | 4 |

A live slot selects an enabled nonterminal lane, including divider and delay holds. Idle counts all other core edges for that lane, including its neighbor's slots. A retry is an attempt following a sticky block. It may block again. Attempt counts equal commits plus blocks plus expected faults. Collisions count simultaneous requests on the same queue. [Coverage](results/phase-2-5/summary.json) includes transfer counts and pointer wraps inferred every fourth grant per epoch.

## Negative controls and investigation

The initial compiling stale-PC control failed with `case0 E2 successor expected=1 observed=0`. The first simulator invocation had passed an Icarus parameter override through to vvp, which rejected the option. Moving the override to compile arguments fixed the launch. Only functional assertion failures with a matching XML record, exact message, waveform and first-failure record count as detections.

All eight temporary faults were compiled and tested independently on **each** bank. All 16 were rejected. The two E8 controls matched every reference field through E7. The freeze injection holds the scheduler state while suppressing its return and read. The other injection changes only a committed even JMP. Their first failures are distinct even though both would disrupt TX. [Full records](results/phase-2-5/mutations.json) include pre-edge successor and post-edge prime on both banks.

| Injection | First failure on A and B | Expected → observed |
|---|---|---|
| Freeze on odd sticky fault | Case 0 E8 | Valid 1 → 0, mem_en 1 → 0, successor 0 → 0 invalid, prime 0 → 128, even PC 0 → 2 |
| Old PC on committed even JMP | Case 0 E8 | Successor 0 → 2, prime 0 → 2. Commit remains 1, even PC becomes 0 |
| Select current window | Case 0 E2 | Successor 1 → 0 |
| Always forward old PC | Case 0 E2 | Successor 1 → 0 |
| Stall on block | Case 0 E4 | Valid 1 → 0 |
| Consume first synchronizer stage | Case 2 E7 | Commit mask 0 → 2 |
| Reset even lane on odd fault | Case 0 E8 | Slot mask 1 → 0 |
| Borrow RX space on simultaneous poll | Even collision E24 | Commit mask 0 → 1 |

After removing the temporary copies, both clean simulations passed with zero failures and zero skips over 580,518.445 ns each, including setup. The native and cocotb clocks use a 16,666 ps period. The native watchdog is 20 µs and cocotb is bounded at 5 ms of simulated time and 180 seconds of wall time per invocation.

## Synthesis and risks

Verilator lint passed for both parameterizations of the production module and verification fixture. Yosys initially specialized the top name during parameter elaboration, so the subsequent synthesis command could not find it. The script now restores the top name and checks the resulting tag's bank bit. Structural checks and zero-loop assertions passed before and after generic flattened synthesis with ABC disabled.

| Bank | Rising-edge state bits | Combinational cells | Cells feeding successor | Longest successor logic depth | Latches / loops |
|---|---:|---:|---:|---:|---:|
| A | 501 | 2,202 | 989 | 35 | 0 / 0 |
| B | 501 | 2,203 | 990 | 35 | 0 / 0 |

The state count is consistent with 190 lane bits, 284 FIFO bits including 256 payload bits, and 27 scheduler bits. All sequential primitives use the same rising clock. The [synthesis audit](results/phase-2-5/synthesis.json) counts the union of generic gates feeding the seven successor bits, stopping at registers and primary inputs. These gates include shared decode, branch and commit logic and are part of the totals. The depth is a gate count without delay or load information. The simulation memory and fixture are excluded.

Retaining two executors preserves the verified lane controllers. Measuring a shared executor is a later design option. The return-to-prime path merits static timing analysis once a library, constraints and SRAM macro are selected. Area, power, 60 MHz closure, CDC and pad behavior remain open. Coverage is finite. No formal proof, production SPI, global IRQ, complete I/O fabric, concurrent operation of two RTL banks or full-chip protocol verification is claimed.

## Earlier regressions and reproduction

Both baseline and final runs passed doctor, register smoke, 39 quick tests, FIFO, fetch, decoder, lane and lane synthesis. FIFO checked 400 vectors and 10,000 stress edges. Fetch checked 600 bank rows and 10,000 stress edges. Decode compared 91,328 reference, 16 directed and 10,000 randomized cases. Lane compared 14,740 edges plus native checks and retained 95 state bits. Prior mutation checks caught 1 FIFO, 2 fetch, 3 decode and 5 lane faults.

Python full passed 39 tests, eight integrated scenarios and the 4,096-word loopback in 90.82 s. NACK and timeout scenarios produced the expected lane faults. The 46-point timing sweep matched the archived CSV byte for byte. Those whole-chip results are from the original Python model.

Linux, GNU Make 4.4.1, Python 3.12.14 with assertions, cocotb 2.0.1, Icarus and vvp 12.0 stable, Verilator package 5.38.0 (CLI revision UNKNOWN.REV), Yosys 0.72 fef57373c. The existing project toolchain was used. For a fresh environment see [Phase 2.4 setup](phase-2-4.md#reproduction-and-changes). Run from the repository root.

```sh
sha256sum -c docs/results/phase-2-5/source.sha256
make doctor check check-fifo check-fetch check-decode check-lane check-lane-synth
.venv/bin/python verification/vectors/check_mutation.py
make check-fetch-mutations check-decode-mutations check-lane-mutations
make check-pair-mutations
make check-pair
make check-pair-synth
mkdir -p build/phase25/recheck
.venv/bin/python -m pe512 full --out build/phase25/recheck/full
.venv/bin/python tools/sweep_review.py > build/phase25/recheck/sweep.csv
cmp docs/results/sweep.csv build/phase25/recheck/sweep.csv
cmp build/phase25/expected.csv build/phase25/observed.csv
git diff --check
```

[check_pair.py](../verification/check_pair.py) drives the [fixture](../verification/pe512_pair_fixture.sv). The [native bench](../verification/tb_pe512_pair.sv) records short timeout traces for [A](results/phase-2-5/bank0.vcd) and [B](results/phase-2-5/bank1.vcd). [run_pair.py](../verification/run_pair.py) regenerates the reference and verifies outputs. [check_pair_synth.py](../verification/check_pair_synth.py) generates and audits the netlists. The [evidence archive](results/phase-2-5/evidence.zip) includes baseline and regression logs, mutation XML and traces, clean XML, FSTs, Python summary, sweep and synthesis scripts and logs. The [checksums](results/phase-2-5/evidence.sha256) cover the published evidence.
