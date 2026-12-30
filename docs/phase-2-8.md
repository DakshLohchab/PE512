# PE-512 V4.1 Phase 2.8 — Controller, registers and serial boot

**PASS for logical RTL and bounded pin-level verification.** The four firmware images booted through management SPI. All 1,253 reference frames matched. Five streaming schedules completed without an unexpected FIFO block, and the host rejected the deliberate 571-cycle gap. A clean rebuild reproduced the 19 native trace hashes across 25,029,900 core edges and 28,754 frames. Those totals count each scenario once and include repeated serial boot sequences.

**Physical integration remains blocked.** The memory subsystem needs a defined cold-start source and a guarantee that its written-prefix metadata is retained exactly as long as the program words. The longest measured fixed-output path grew from 42 to 46 generic levels. Neither constrained timing nor physical SRAM behavior is established.

[Results](results/phase-2-8/summary.json) · [Observed frames](results/phase-2-8/observed.csv) · [Edge checkpoints](results/phase-2-8/checkpoints.csv) · [Waveform](results/phase-2-8/boot.vcd) · [Evidence archive](results/phase-2-8/evidence.zip)

## Revision and boundaries

The local branch `rtl/phase-2-8-controller` starts directly at [fcfe08ae47ca9f65de8f295dd193fdb82ab57fc2](https://github.com/DakshLohchab/PE512/commit/fcfe08ae47ca9f65de8f295dd193fdb82ab57fc2). The Phase 2.7 source and evidence manifests passed on that revision. The supplied audit archive passed CRC and SHA-256 checks. Its results were treated as reference material. The reported simulations were run independently.

The [109-input manifest](results/phase-2-8/source.sha256) identifies the uncommitted source. Only the Makefile changed among historical inputs. The reviewed RTL, earlier wrappers, Python reference, instruction set, firmware, tests and earlier evidence remain intact. No external chip pin, execution cycle, queue entry or host reservation logic was added. No physical macro integration, commit, push, PR or merge was performed.

## Architecture

- [pe512_controller](../rtl/pe512_controller.sv) connects one management transport, one XFER decoder and one four-lane core. The pre-flatten hierarchy confirms those counts, two pairs and eight FIFOs. The previous managed wrapper remains available for earlier tests.
- The synchronized frame end qualifies same-edge requests. Legacy TX and RX validate the entire address before selecting its low two bits. They share the original queue ports with XFER. Old-state grants determine FULL, EMPTY and returned data. XFER keeps its independent directions, tag-only field errors and post-operation TX credit. No grant feeds a request.
- All 40 registers are read from current state. The command response captures the pre-edge value. The controller stores configuration, four LOAD lengths, pending read metadata and sticky errors. It reuses both banks' live status and the core's PC, age and queue state. STATE takes precedence for halted-only commands. Invalid operands suppress writes. A legal IDLE write takes effect immediately.
- RUN checks only the selected completion bits and preserves queues and errors. E0 primes, E1 samples both banks and E2 has the first L0/L2 slot. HALT cancels concurrent lane effects. FLUSH clears only selected halted queue pairs. New events from either bank and the transport win over CLEAR. IRQ directly combines sticky errors, DONE and nonempty RX. A cleared fault alone does not hold IRQ high.
- [pe512_known](../rtl/pe512_known.sv) has four separate 8-bit retained high-water marks. Only an accepted physical write advances a mark. Offset zero restarts LOAD at one. Nonzero offsets must equal LOAD. Since writes cannot create holes, the highest prefix ever written describes every readable physical word. LOAD clears on reset or deselection while KNOWN and the physical words survive.
- The logical top accepts the internal KNOWN and synchronous memory interfaces. An accepted read captures bank, tag, address and eligibility, then waits one edge for a matching return. An unwritten read still defers, masks unknown data, returns status 7 with zero and sets ERROR bit 14. Reset or deselection cancels the transaction. The [fixture](../verification/controller_fixture.sv) supplies a memory-only cold event at creation. It never resets the arrays. A second cold lifetime is tested separately. No ASIC initial value is assumed.

## Pin-level verification

The [verbatim appendix](../verification/vectors/controller_cases.py) and observed CSV both have SHA-256 `179f59554f80076b6d4c0d0fe9036403a3f6ec3858a06107541402a0f86d7cc4`. The [reference replay](../verification/controller_trace.py) supplies external stimuli only. The [native runner](../verification/controller.cpp) records pre-edge requests, event masks and grants, then settled outputs, response, counts, KNOWN and all 40 registers on every edge. The checker reconstructs MISO three 120 MHz quanta before each SCLK rise and compares the previous reply separately from the current end snapshot. The fixture has no program preload, forced register state, injected IRQ, boot override or response seed.

| Cold fixture | Frames | Edges | Result |
|---|---:|---:|---|
| Control | 43 | 21,566 | Unwritten and retained reads, gaps, warm resets, invalid fields and FIFO denials matched |
| Priority | 141 | 70,828 | All three timeout-edge races matched |
| Boot | 1,069 | 2,047,199 | Two initial reset edges, 512 writes and 512 readbacks at 1 MHz, configuration, prefill, RUN, HALT and dummy frame matched |

At WAIT_MAX 270 the three commands each committed 540 clocks after RUN. At E65734 CLEAR left ERROR `0440`. At E68782 HALT suppressed the fault and left zero error. At E69823 RCFG returned age 269 in `0A17010D` while age became zero and ERROR became `0440`. The [checkpoints](results/phase-2-8/checkpoints.csv) use decimal edge numbers and hexadecimal signal values.

### Boundary and coverage results

- [Opcode sweep](results/phase-2-8/sweep.json) covered all 16 opcodes × 256 addresses × two data patterns × two states, 16,384 requests. The matrix uses 0000 and FFFF. Directed cases supply legal masks, nonzero data and other boundary operands. All 16 mask values, all owner fields with codes 0–7, all 32 JP codes on each lane, load lengths 0/1/127/128, tag wraps, malformed lengths and invalid D were exercised.
- [Memory and IRQ checks](results/phase-2-8/boundaries.json) rewrote offset zero and rejected a gap in every window. All 512 words read correctly after reset and again after deselection. LOAD stayed zero, KNOWN was `80808080`, and incomplete RUN returned PARTIAL. All eight combinations of the three IRQ sources passed. The independent one-window prefix script from the audit also passed 8,385 reachable states and 1,090,050 transitions.
- [Four-state simulation](results/phase-2-8/controller.xml) passed one cocotb test with zero failures or skips. It checked two cold lifetimes, unknown SRAM data masking and cancellation by both reset and deselection immediately before a read return. The native Icarus boot test checked PARTIAL, ERROR, IRQ, CLEAR, final shifted data, zero retirements and no fetches.
- In the full-TX simultaneous PULL test, legacy TX returned `44000000` and XFER returned `04080000`. Both left three entries. In the empty-RX simultaneous PUSH test, RX returned `54020000` and XFER returned `04200000`. Both left one RX word. The independent queue scoreboard checked actual old heads, consumed OSR values, pre-PUSH ISR values and post-edge occupancies.
- Case 400 passed the previous harness in both bank orders and the new fully serial controller. At RUN-relative E502 the full TX0 rejected BEEF while L0 pulled 1111, RX2 supplied 2201 and the response was `04482201`. The next NOP shifted it. The offer-only retry returned `05800000`.

## Four-lane service

Each native process replayed the full raw boot. The Python driver reused the same deterministic boot stimulus prefix. No RTL state was copied. The twelve ordinary TX commands supplied these words in order.

| Queue | Prefill in hex |
|---|---|
| TX0 | 0000, 00FF, 0055, 00AA |
| TX2 | 8EDF, 134E, 2F23, 59DF |
| TX3 | A000, 0200, D800, A100 |

RUN and streaming used 4 MHz with the external S U S S I S scheduler, seed 512 and a 1 ms requested interval. A second scheduler consumed reconstructed MISO with no debug inputs. Fresh UART, SPI and I²C devices consumed recorded RTL outputs and reproduced the raw peripheral inputs. IRQ was included in every pin comparison. Durations span RUN to HALT, including the last 540 cycles. [Detailed service data](results/phase-2-8/service.json) includes slot times, replies, extrema, residual words and partial packets.

| Gap schedule | Slots | First / maximum gap | RUN–HALT cycles | TX2 range | Partial SPI bits |
|---|---:|---:|---:|---:|---:|
| 540 | 112 | 540 / 540 | 61,020 | 1–4 | 9 |
| 570 | 106 | 570 / 570 | 60,960 | 1–4 | 8 |
| Varying 540–570 | 109 | 540 / 570 | 61,004 | 1–4 | 9 |
| 570 with NOP at slots 0, 24, 48, 72, 96 | 106 | 570 / 570 | 60,960 | 0–4 | 8 |
| Margin witness | 106 | 540 / 570 | 60,813 | 0–4 | 6 |

Every completed run delivered 11 UART bytes and 63 SPI words in each direction, two I²C repeated STARTs and one STOP. All had zero unexpected FIFO blocks, faults, errors or pending reports. L0 TX ranged 2–4, L1 RX 0–1, L2 RX 0–2, L3 TX 2–4 and L3 RX 0–1. Unused directions remained empty. L2 pulled 64, pushed 63 and returned 62 words, with one RX word correctly queued at HALT. The 571-cycle negative run stopped at E2046727 after RUN at E2046156.

For the margin witness only the scheduler's gap choices changed. Four 540-cycle gaps, one 543 and then 570, with a single NOP at zero-based slot 12, gave empty TX2 at E7684, refill at E8403 and PULL at E8644. The **241-cycle lead** applies to this ordered continuous-supply witness with 960-cycle SPI demand. It provides no basis for increasing the 570-cycle bound.

## Failure investigation and regression gates

1. The buildable echo stub first failed at `72000001` with UO `02` and IRQ low. It discarded WA and acknowledged RUN unconditionally. Real prefix checks returned `62000000`, raised bit 5 and IRQ, and permitted CLEAR to drop both. The archive retains both waveforms.
2. The first stale-tag mutation also lost the address. The return-metadata assertion fired before the reply comparison. The isolated mutation now preserves the address and drops only the tag. Its first difference was E2508, expected `05010002`, observed `00010002`. Preliminary signature discovery is logged separately from the final gate. The Python oracle remained unchanged.
3. The initial synthesis checker indexed a constant as a register. All legal response statuses are below eight, so Yosys tied reply bit 31 low. The audit now requires that constant and checks the remaining 31 data flops. The first generic design also routed simple commands through the complete operand decoder. Direct qualifying conditions reduced the fixed-output D cone from 60 to 46 and reply D from 58 to 44 without adding a cycle. Final functional and structural gates passed.

All [14 controller mutations](results/phase-2-8/mutations.json) compiled and failed at their required first functional differences. Clean Icarus controls passed 5,517 and 69,786 edges. Faults covered legacy admission and RX selection, LOAD truncation, gaps, KNOWN reduction, read tag and delay, invalid writes, early RUN, HALT, CLEAR, IRQ, read snapshot and FLUSH.

The unchanged base passed doctor, smoke, FIFO through management SPI, prior synthesis and all 44 earlier fault injections. Phase 2.7 reproduced 120,544 edges and 99 frames. The separate full Python run passed 39 tests, eight scenarios including expected NACK and timeout, and 4,096 loopback words. All 46 timing sweep points matched the historical CSV byte for byte.

## Structural results and next decision

Verilator lint passed with warnings enabled. Yosys used flattened generic synthesis without ABC, checked hierarchy before flattening, excluded behavioral memories, detected no latch or combinational loop, and verified positive-edge clocking and all 16 input synchronizer chains. [Synthesis details](results/phase-2-8/synthesis.json) include the path endpoints.

| Generic design | State bits | Combinational cells |
|---|---:|---:|
| Phase 2.7 managed core | 1,131 | 5,355 |
| Phase 2.8 logical top | 1,391 | 7,958 |
| Change | +260 | +2,603 |
| Retained KNOWN adapter, separately synthesized | 32 | 236 |

Generic levels reached 25 for grants, 41 for credit, 22 for memory enable/write, 1 for memory address, 6 for IRQ, 16 for register readback and 44 for reply D. Fixed-output D reached 46, UIO data 44 and OE 45. These counts exclude SRAM access, interconnect, pads and physical constraints. The extra four fixed-output levels require technology timing analysis.

**Review decision.** No required logical gate was skipped and no behavioral mismatch remains in the tested scope. Preserve the warm-reset read contract. Require an agreed power-on source, matching memory and metadata retention, physical SRAM timing and constrained timing analysis before physical integration. RP2350 service jitter, pad behavior, CDC placement, area, power and 60 MHz closure are unverified. Stop here for independent review.

## Reproduction

The existing environment used Python 3.12.14 with assertions, cocotb 2.0.1, Icarus 12.0, Verilator package 5.38.0, g++ 14.2.0 and Yosys 0.72 fef57373c. Start at the pinned base in a disposable checkout. Historical manifests include the original Makefile.

```sh
sha256sum -c docs/results/phase-2-7/source.sha256
sha256sum -c docs/results/phase-2-7/evidence.sha256
make doctor check check-fifo check-fetch check-decode check-lane check-lane-synth check-pair check-pair-synth check-core check-core-synth
.venv/bin/python verification/vectors/check_mutation.py
make check-fetch-mutations check-decode-mutations check-lane-mutations check-pair-mutations check-core-mutations check-spi check-spi-mutations check-spi-synth
cmp build/phase26/expected.csv build/phase26/clean/sim/observed.csv
mkdir -p build/phase28
.venv/bin/python -m pe512 full --out build/phase28/full
.venv/bin/python tools/sweep_review.py > build/phase28/sweep.csv
cmp docs/results/sweep.csv build/phase28/sweep.csv
git apply ../PE512-phase-2-8.patch
sha256sum -c docs/results/phase-2-8/source.sha256
make check-controller
make check-controller-mutations
make check-controller-synth
cmp build/phase28/run/observed.csv docs/results/phase-2-8/observed.csv
sha256sum -c docs/results/phase-2-8/evidence.sha256
git diff --check
```

The clean source export passed both historical manifests before patching, all 109 input checksums afterward and the complete controller test target. All 26 saved run files matched after decompression. The [archive](results/phase-2-8/evidence.zip) contains trace decoding instructions, binary traces for the reference and directed cases, selected previous evidence, synthesis logs, component test records and the preliminary failures. Matrix and service runs retain full trace digests and measured results. The [evidence manifest](results/phase-2-8/evidence.sha256) covers the report and review files.
