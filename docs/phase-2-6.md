# PE-512 V4.1 Phase 2.6 — Four-lane execution core

**Recommendation — proceed to Phase 2.7 after independent review.** Both banks executed together. All 1,056 reference edges matched across 44 fields. A local timeout, fault or stop did not suppress another owner's writes. The longest measured generic path into the pin registers was 42 logic levels. This path warrants timing analysis with the intended cell library and memory macro.

The local branch `rtl/phase-2-6-four-lanes` starts at [5f5ede7ffbcb1025bc76e6602574f6958677c902](https://github.com/DakshLohchab/PE512/commit/5f5ede7ffbcb1025bc76e6602574f6958677c902). The review covers the uncommitted diff identified by the [80-input source manifest](results/phase-2-6/source.sha256). All 71 previous input hashes matched the base. Only the Makefile changed among those inputs. The previous tests, model, firmware, RTL and evidence remain intact. No push, merge, pull request, management SPI or global controller work was performed.

## New hardware

- [pe512_core](../rtl/pe512_core.sv) integrates two unchanged pairs, A for L0/L1 and B for L2/L3. Lane 0 occupies the low slice of configuration, status, events and FIFO buses. Both schedulers receive the same accepted RUN and HALT. The controller must withhold an invalid global RUN, including mask zero. A valid RUN can give either bank a zero local mask. No additional phase counter or pipeline stage was introduced.
- Two independent single-port program memory interfaces remain external. A halted request goes only to its selected bank. The next edge uses the returning valid bit to select the tag and data, even when the current host request has changed banks. The verification fixture contains exactly two existing synchronous memory models.
- Decoded offers and polls have independent lane selectors. Pre-edge heads and occupancies determine admission. The selected RX word is qualified by its grant. TX credit uses four minus the selected next count. Pulse masks and sticky lane state use global lane bits. Fault and timeout events occupy bits 6+i and 10+i. The verification fixture alone accumulates the sticky error word.
- [pe512_inputs](../rtl/pe512_inputs.sv) continuously clocks 13 two-stage chains while selected, including while halted. Fixed inputs 3–7 map to logical 0–4 and UIO 0–7 to logical 10–17. Both pairs use the old second stage. Reset and deselection clear both stages. Management input bits 0–2 are unused and output bits 0–2 are reserved at zero.
- [pe512_pins](../rtl/pe512_pins.sv) decodes each pin independently. A pair qualifies each legal owner write before any OUT shift. Each output has one register driver. With disjoint ownership, writes from the two banks apply on the same edge. The three-bit owner code is the global lane ID plus one. A case statement maps only codes 1–4 to stop bits. Unassigned pins retain state on local stops.
- Reset or deselection clears all output data and enables. RUN or HALT restores fixed IDLE and releases UIO. A validated halted IDLE write applies the new data immediately. A change of ownership alone has no output effect. Local DONE or fault restores just the owner's IDLE bits and releases its UIOs. LOW drives zero, push-pull HIGH drives one, and open-drain HIGH or RELEASE clears both data and OE. Reads come from the external pad.

## What the tests established

The [verbatim generator](../verification/vectors/four_cases.py) compared both Python bank orders. The [scoreboard](../verification/check_core.py) reset and programmed each case through the halted host interface, then read back 512 addresses with alternating banks and offset physical addresses. The 44 cases performed 22,528 writes and 22,528 checked read replies. Prefill used actual queue handshakes. Each case ran 24 measured core edges after RUN at E0.

The driver changed stimuli off-edge. It captured returned tags, selected addresses, successor PCs, requests, grants and event pulses before the rising edge. It sampled registers, outputs, FIFO contents and sticky errors after nonblocking updates in ReadOnly. It preserved both synchronizer stages when completing a decoded command in the unmodified Chip model. The [observed CSV](results/phase-2-6/observed.csv) and reference both have SHA-256 `5883d9307b7a6396924805738b5b2d6ceea26eab6acbf3775eb31c5859947213`.

| Test | Measured result |
|---|---|
| Cases 0–14 | All nonzero masks. Both addresses 0 at E1. Slots alternated 5 and A hex from E2 regardless of enable or terminal state. Case 14 produced fixed 05 at E2 and 0F at E3 |
| Cases 15–18 and 35 | All four denied OUT attempts retained OSR 8001 hex. In case 35 only L0 wrote pin 5. L2 faulted and ERROR became 0100 hex |
| Cases 19–26 | All eight UIO positions. At case 19 E4 pin 10 had data 0 and OE 0 while the other bank still drove pin 14 low. The released input remained low until externally raised |
| Cases 27–30 | E4 and E5 rises met the E7 deadline. E6 and absent rises yielded concurrent L1/L3 timeouts, ERROR 2A80 hex. DONE at E9 preserved both transmitters |
| Cases 31–43 | Simultaneous release, HALT, divergent dividers, unowned attempts, JP and all five fixed inputs matched. Case 42 E4 retained fixed 04 and OE 80 hex. Case 43 E3 drove UIO data and OE E0 hex, with fixed ID 9 returning to nonzero idle at E6 |
| Concurrent jumps | All four combinations of odd-lane success and timeout passed. Both banks sampled 2 at E7, committed JMP to 0 at E8, sampled 0 at E9 and wrote HIGH at E10. Both transmitters changed only at E2, E6, E10, E14 and E18 |
| Simultaneous queue boundaries | Four orientations. An empty PULL plus offer coincided with a full PUSH plus poll in the other bank at E28 or E29. Only the host transfers were granted. ISR 8000 hex survived until both retries committed two clocks later. The PULL loaded A555 hex |
| Cancellations | HALT, reset and deselect at E1–E6 suppressed would-be writes, queue operations and terminal effects. All 18 cases passed. Six outstanding host reads were separately cancelled across both banks. Restart primed fresh tags. Reload followed reset or deselection |
| Halted configuration | IDLE changed through 31, 0 and 9. Owner changes preserved outputs. A selected L2 flush left L0 data intact. HALT and RUN retained queues and sticky ERROR |
| Input timing | Transitions 6 ns, 1 ns and 250 ps before E5 succeeded at E7. The same offsets after E5 timed out. Twenty additional open-drain cases varied external low time and rise delay across all four owner IDs |
| Isolation | Four choices of changed lane × six workloads × 96 edges = 2,304 edges. Replacing useful work with long WAIT, empty PULL, full PUSH, DONE or FAULT produced 5,760 matching unaffected lane-edge comparisons against the baseline. Shared controls, input samples, queue service and owners were fixed. No external feedback path linked these peers |

The [native four-state bench](../verification/tb_pe512_core.sv) checked the simultaneous write, uninitialized inactive odd windows, both timeouts and both jumps. The [short VCD](results/phase-2-6/core.vcd) captures the diagnostic sequence. An independent [VCD readback](results/phase-2-6/native.csv) confirmed the E7 error, E8 successor, E9 address and E10 dual HIGH. Its packed address has A in the low byte. The [checkpoints](results/phase-2-6/checkpoints.csv) include both tags and results on the same numbered edge. The testbench rejects unknown consumed values, unexpected ownership, bank desynchronization and conflicting driven pad samples.

## Seeded stress

Each seed ran ten 1,024-edge program epochs. Half the epochs used each Python bank order. Roles rotated across all four owners. DIV values were shuffled independently of the four WAIT limits. Input setup offsets varied between 250 ps and 6,999 ps before the active edge. The digital line model resolved external low holds against the current data and OE. It rejects a push-pull high against an external low.

| Observation | Seed 512 | Seed 2601 | Total |
|---|---:|---:|---:|
| Additional four-lane core edges | 10,240 | 10,240 | 20,480 |
| Edges with divergent peer PCs | 9,575 | 9,555 | 19,130 |
| Both banks committed | 2,288 | 2,562 | 4,850 |
| Both banks wrote pins | 107 | 108 | 215 |
| Denied writes | 2 | 2 | 4 |
| Open-drain release writes | 32 | 36 | 68 |
| Expected timeouts | 10 | 10 | 20 |
| Cross-bank offer and poll requests | 1,347 | 1,361 | 2,708 |
| Both cross-bank directions accepted | 67 | 71 | 138 |
| Lane attempts | 11,337 | 11,432 | 22,769 |
| Lane commits | 11,015 | 11,099 | 22,114 |
| Lane blocks | 310 | 321 | 631 |

Attempts equal commits plus blocks plus 24 expected faults. The checker compared all occupied FIFO words in order and confirmed 2,327 pointer wraps on fourth grants across the two seeds. [Coverage](results/phase-2-6/summary.json) provides lane-level counts.

## Failure investigation

The initial temporary priority fixture used the two reviewed pairs. Icarus required a local constant for the generated bank index. After that elaboration fix, the incorrect whole-bus priority compiled, both writes asserted and the check failed at E2 with fixed 01 instead of 05 hex. The clean per-pin design passed the same simultaneous write. The elaboration error was excluded from fault counts.

[Seven independent temporary mutations](results/phase-2-6/mutations.json) compiled and failed in the ordinary functional checker. The first discrepancies below use decimal masks. Each run required a failed XML assertion carrying the exact message and a matching diagnostic record. The original sources were never patched in place.

| Fault injected | First divergence | Expected | Observed |
|---|---|---:|---:|
| Drop B when both write | Case 4 E2 fixed | 5 | 1 |
| Clean up all unwritten pins on a local stop | Case 27 E9 fixed | 5 | 0 |
| Feed stage one to the lanes | Case 19 E7 L1 ISR | 0 | 1 |
| Drive HIGH on open drain | Case 19 E4 UIO data | 0 | 1 |
| Sample internal output instead of pad | Case 19 E11 L1 ISR | 1 | 0 |
| Discard the high bit of owner code 4 | Case 7 E3 commit | 8 | 0 |
| Route poll to the TX bank | L0 offer / L2 poll E28 packed RX count | 192 | 256 |

The poll mutation first reported registered count because the checker compares it before next count. The original runner expected next count first and correctly withheld a pass. The corrected runner requires the actual first message, **both** count differences and a missing poll grant (4 versus 0). The L2 old head remained in the faulty queue. No RTL expectation or reference data changed. The [clean cocotb rerun](results/phase-2-6/core.xml) after all mutations passed with zero skips and zero failures over 2,014,077.767 ns including setup. Sampler discrepancies are recorded alongside the first functional failure. An internal-only mismatch also fails the replay.

## Structure and timing risk

[Generic synthesis](results/phase-2-6/synthesis.json) used a flattened Yosys flow with ABC disabled, matching the pair study. The production top retains decoded host and queue ports, two external RAM interfaces, state and event masks, per-lane PC and age, and the two successor outputs. The 72 named ports comprise 817 bits at this module boundary. Internal shifters, instruction tags and timing registers are inspected hierarchically in simulation. There is no embedded program memory or fixture error register in the synthesized top.

| Measure | Four-lane result |
|---|---:|
| State bits on rising clk | 1,049 |
| Generic combinational cells | 5,087 |
| Latches / combinational loops | 0 / 0 |
| Direct two-flop input chains | 13 |
| Successor depth A / B | 35 / 35 |
| Unique cells feeding the combined successor outputs | 1,955 |

Two previous pair runs totaled 1,002 state bits and 4,405 combinational primitives. The additional 47 state bits correspond to 26 sampler flops, five fixed outputs, eight UIO data bits and eight enables. The flattened core has 682 more generic combinational primitives than the sum of the two separate pairs. Optimization and port visibility affect that difference. Each raw protocol bit feeds only its own first stage, each first stage feeds only its second stage, and the second stages map to the correct logical positions.

| Register group | Data depth | Enable depth | Synchronous reset depth |
|---|---:|---:|---:|
| Fixed outputs | 42 | 41 | 2 |
| UIO data | 40 | 36 | 40 |
| UIO enables | 41 | 36 | 40 |

Depth counts generic gates from an input or register output to the designated signal. These counts exclude physical delay, routing and SRAM access. Keep both intact executors per bank until a constrained comparison supports a change. Registering the successor or adding an output stage would change verified instruction timing.

## Regression record and reproduction

The base snapshot and the isolated regression copy both passed doctor, register smoke, 39 Python quick tests, FIFO, fetch, decode, lane, lane synthesis, pair and pair synthesis. The rerun also rejected 27 earlier injections (1 FIFO, 2 fetch, 3 decode, 5 lane, 16 pair). The full Python run passed 39 tests, eight scenarios and the 4,096-word loopback in 119.14 s. NACK and timeout scenarios produced the intended faults. All 46 timing sweep points passed and matched the saved CSV byte for byte. Minimum period and repeated-START setup were 1,239 and 645 quanta respectively. The whole-chip protocol tests exercise Python. The new RTL tests stop at the decoded command boundary.

Linux, GNU Make 4.4.1, Python 3.12.14 with assertions, Icarus and vvp 12.0 stable, cocotb 2.0.1, Verilator package 5.38.0 (CLI UNKNOWN.REV), Yosys 0.72 fef57373c. The simulation period is 16,666 ps. The native simulation has a 4 µs watchdog and cocotb has a 6 ms simulated limit and a 480 s subprocess limit. The [runner](../verification/run_core.py) recreates separate output directories, checks the reference and stimulus hashes and requires fresh traces, XML and coverage. [Synthesis checks](../verification/check_core_synth.py) audit both topology and cell types.

Use the repository root with the existing toolchain. For installation see [Phase 2.4](phase-2-4.md#reproduction-and-changes). The earlier gates ran in separate source copies to keep prior build products intact. The same commands can be run in a fresh review checkout.

```sh
sha256sum -c docs/results/phase-2-6/source.sha256
sha256sum -c docs/results/phase-2-6/evidence.sha256
make doctor check check-fifo check-fetch check-decode check-lane check-lane-synth check-pair check-pair-synth
.venv/bin/python verification/vectors/check_mutation.py
make check-fetch-mutations check-decode-mutations check-lane-mutations check-pair-mutations
make check-core-mutations
make check-core
make check-core-synth
cmp build/phase26/expected.csv build/phase26/clean/sim/observed.csv
mkdir -p build/phase26/recheck
.venv/bin/python -m pe512 full --out build/phase26/recheck/full
.venv/bin/python tools/sweep_review.py > build/phase26/recheck/sweep.csv
cmp docs/results/sweep.csv build/phase26/recheck/sweep.csv
git diff --check
```

See the [results directory](results/phase-2-6/) and [evidence archive](results/phase-2-6/evidence.zip) for the clean XML, waveforms, diagnostic records, command logs, initial failures, mutation XML, Python summary, sweep and synthesis log. No required Phase 2.6 gate was skipped. No unresolved functional mismatch remains in the tested scope.

**Limits.** These finite digital checks do not prove arbitrary programs, metastability immunity, pad voltage behavior, actual pull-up timing or contention safety on a board. The two-stage input logic still needs CDC and physical implementation review. Technology mapping, SRAM timing, area, power and 60 MHz closure remain open. Management SPI, production error and IRQ policy, command validation and load-prefix tracking remain outside this phase.
