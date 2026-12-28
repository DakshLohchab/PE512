# PE-512 V4.1 · Phase 2.3 decode and execution

## Combinational contract

`pe512_decode` exposes unqualified `legal`, `opcode[3:0]`, `delay_field[3:0]`, `operand[7:0]` and `pin_id[4:0]` from `word[15:0]`. The selector depends only on the word, so the parent can use it to supply `direct_bit` and `owner_ok`. Ignore raw fields when the word is untrusted.

`pe512_execute_comb` includes that decoder. It takes one `attempt_valid`, PC (7 bits), X/Y (8 bits each), OSR/ISR and TX head (16 bits each), and single-bit samples, ownership, old queue status and timeout-on-miss. It returns next PC and register values at the same widths without storing anything.

| Condition | Result | PC, delay and side effects |
|---|---|---|
| Inactive, even with X word | No result | Hold PC and data, no requests or pin writes |
| Illegal or explicit FAULT | Fault | Hold offending PC and data. Only FAULT is legal |
| WAIT miss | Block or timeout fault | Hold state. A matching direct sample always commits |
| PIN or OUT without ownership | Fault | Hold state, no drive or shift |
| PULL empty or PUSH full | Block | Keep request asserted and hold state for retry |
| Accepted PULL / PUSH | Commit | Replace OSR with old head / present original ISR and clear ISR |
| PIN / OUT / IN / DROP | Commit | Emit mode / emit old OSR end bit and shift / shift direct bit into ISR / shift OSR right |
| JMP / DJX / DJY | Commit | Jump unconditionally / decrement and jump only on a nonzero old counter |
| JP / JBIT | Commit | Jump if polarity matches JP sample / old OSR bit 0 |
| SETX / SETY / NOP / DONE | Commit | Load immediate / preserve data. DONE also raises done |

Only commits load `delay_next[3:0]` and advance modulo 128 unless a branch is taken. Otherwise delay is zero. `push_data[15:0]` is meaningful throughout `push_req`, including denial. Only `pin_write` qualifies the output ID and `pin_mode[1:0]` (low 0, high 1, release 2). FIFO requests use eligibility and encoding alone. A later lane controller must supply attempt eligibility and keep sticky state.

## Verification record

**All requested simulation checks passed.** Local branch `rtl/phase-2-3-decode` starts at `b976b2e0604b8bed2e4560cdd9234363e82a15a0`. The tested change is an uncommitted diff. [Source hashes](results/phase-2-3/source.sha256) identify the exact build inputs. The Python model and tests, ISA, firmware, FIFO, fetch scheduler, behavioral memory and prior evidence are unchanged. No contract conflict was found.

Linux, Python 3.12.14 with assertions, GNU Make 4.4.1, Icarus/vvp 12.0 stable, cocotb 2.0.1, Verilator wheel 5.38.0 (CLI reports `UNKNOWN.REV`). Existing tools were used. `make doctor`, `make check`, `make check-fifo` and `make check-fetch` passed before implementation and again after the mutation tests in fresh build directories.

| Suite | Measured result |
|---|---|
| Register and Python quick | 256 smoke edges, Python 39/39 before and after. Final Python run 13.006 s |
| FIFO | 14 native steps, 400 cases, 10,000 stress edges. Original mutant rejected at case 118 |
| Fetch | Native pair passed. 600 rows, 300 paired edges, 10,000 stress edges. Both previous mutants rejected at E2 |
| Python full | 39 tests, eight 10 ms scenarios including expected NACK and timeout behavior, 4,096-word loopback. Passed in 84.629 s |
| Wire timing | 46/46 passed. Sweep CSV identical to the saved reference |
| Decode | Four Verilator lint tops passed with `-Wall`. Icarus native integration passed in VCD and FST runs. Cocotb checked 101,344 inputs in 101,344 ns simulated, 29.37 s wall time |
| Final gate | All five Make targets exited 0. Each of the four freshly built XML files had the expected single passing test with no skips, failures or errors |

### Reference comparisons

The appendix matches `verification/vectors/decoder_cases.py` byte for byte. Both its standalone command and the checker measured SHA-256 `6d51e2b61be71e50b270d06ee154136ba17a974a5a5152e9bd8ae402716c4adf`. Profile 0 covers every word once, 24,416 legal and 41,120 illegal. Profile 1 repeats the legal words with different state. Profile 2 targets WAIT, PIN and OUT. The checker verifies the exact word sets, rejects duplicates and X/Z on qualified fields, compares all expected keys plus raw fields and requires one result per active attempt. A correctly signaled architectural fault counts as a passed comparison.

| Profile | Attempts | Commits | Blocks | Faults | Timeouts | DONE |
|---|---:|---:|---:|---:|---:|---:|
| 0 | 65,536 | 24,192 | 208 | 41,136 | 0 | 16 |
| 1 | 24,416 | 24,160 | 240 | 16 | 0 | 16 |
| 2 | 1,376 | 208 | 0 | 1,168 | 208 | 0 |
| **Total** | **91,328** | **48,560** | **448** | **42,320** | **208** | **32** |

Per-opcode counts include all profiles. [Detailed coverage](results/phase-2-3/coverage.json) includes qualified pin writes and FIFO requests.

| Opcode | Cases | Legal cases | Commits | Blocks | Faults |
|---|---:|---:|---:|---:|---:|
| 0 | 4,144 | 96 | 64 | 0 | 4,080 |
| 1 | 6,144 | 4,096 | 4,096 | 0 | 2,048 |
| 2 | 6,144 | 4,096 | 4,096 | 0 | 2,048 |
| 3 | 6,144 | 4,096 | 4,096 | 0 | 2,048 |
| 4 | 8,192 | 8,192 | 8,192 | 0 | 0 |
| 5 | 4,928 | 1,248 | 624 | 416 | 3,888 |
| 6 | 8,192 | 8,192 | 8,192 | 0 | 0 |
| 7 | 8,192 | 8,192 | 8,192 | 0 | 0 |
| 8 | 5,184 | 1,632 | 1,088 | 0 | 4,096 |
| 9 | 4,928 | 1,248 | 832 | 0 | 4,096 |
| A | 4,512 | 832 | 832 | 0 | 3,680 |
| B | 4,112 | 32 | 16 | 16 | 4,080 |
| C | 4,112 | 32 | 16 | 16 | 4,080 |
| D | 8,192 | 8,192 | 8,192 | 0 | 0 |
| E | 4,112 | 32 | 32 | 0 | 4,080 |
| F | 4,096 | 0 | 0 | 0 | 4,096 |

### Additional state and integration checks

The 10,000 independent seed-512 cases used randomized lane state and the unchanged Python instruction boundary. Results were 6,595 commits, 593 blocks and 2,812 faults. Stimuli covered all 128 PCs, every value of both counters, all four OSR end-bit pairs, all 16 delays, four availability pairs, 16 combinations of direct/JP/owner/timeout inputs and 9,264 distinct TX heads. Sixteen further directed checks separated the three branch/sample sources, final WAIT match and timeout, legal FAULT and illegal padding, ownership, wrap, zero/max counters, retries and inactive gating.

The native bench wires requests to two real FIFOs. Empty PULL remained blocked during a simultaneous write, preserved OSR `8123` and loaded `BEEF` on retry. Full PUSH remained blocked during a simultaneous read, preserved ISR `5AC3`, then cleared it only when accepted. Draining confirmed the original order and final payload. The fixture checked actual grants against commits.

[Fetch checkpoints](results/phase-2-3/fetch.csv) come from the real bank A and single-port memory. Only the DUT drives the successor input. At E2 L0 returned `1025` at PC 0 and chose 37. E3 sampled 37 while L1 held PC 0 on empty PULL. E4 returned `605A`, selected PC 38 and produced X = `5A`. Disabled PULL at E5, an unwritten X-valued return at E6 and HALT cancellation at E7 produced no effects. A separate four-state test applied a completely unknown word while inactive.

### First failures and fixes

Before production behavior was added, an isolated sequential-only implementation compiled and failed the first directed jump at 1 ns. Word `1025` at PC 127 produced 0 instead of 37. The implemented jump selects the local target. Timed bench lint subsequently flagged open ports. Named connections and extra field, count and host-response checks resolved the warnings.

Each independent temporary mutation compiled and failed the ordinary checker with make exit 2. [First failures](results/phase-2-3/mutations.json) include all inputs and observed fields. Temporary sources were removed. Clean coverage then matched the development run exactly.

| Mutation | Word | First divergent output | Expected | Observed |
|---|---|---|---:|---:|
| JBIT uses ISR bit 0 | D0A5 | pc_next | 37 | 0 |
| Denied PUSH clears ISR | CF00 | isr_next | 0x4210 | 0 |
| OUT shifts before ownership check | 9005 | osr_next | 0x8001 | 0x4000 |

## Review and reproduction

The two production modules are under `rtl/`. The verification additions are `pe512_decode_fixture.sv`, `tb_pe512_decode.sv`, `check_decode.py`, `vectors/decoder_cases.py` and `vectors/check_decode_mutations.py` under `verification/`. The Makefile adds two decode targets and leaves prior gates intact. The [results directory](results/phase-2-3/) includes the [machine summary](results/phase-2-3/summary.json), [decode XML](results/phase-2-3/decode.xml) and [compact evidence archive](results/phase-2-3/evidence.zip) with logs, negative controls, XML, full Python summary, sweep and short waves.

Run from the repository root. Use `make setup` once if the toolchain is missing.

```sh
sha256sum -c docs/results/phase-2-3/source.sha256
make doctor
.venv/bin/python -m verification.vectors.decoder_cases
.venv/bin/python verification/vectors/check_mutation.py
make check-fetch-mutations
make check-decode-mutations
make check
make check-fifo
make check-fetch
make check-decode
cmp build/phase23/coverage.json docs/results/phase-2-3/coverage.json
.venv/bin/python -m pe512 full --out build/phase23/full
.venv/bin/python tools/sweep_review.py > build/phase23/sweep.csv
cmp docs/results/sweep.csv build/phase23/sweep.csv
git diff --check
git status --short
```

Open `build/pe512_decode_fixture/decode.vcd` or `integration.fst` in that directory for the short trace. The complete cocotb waveform is `build/pe512_decode_fixture/cocotb/pe512_decode_fixture.fst`. Raw logs and bulk outputs remain in ignored build paths.

## Limits

All requested stages ran. Every encoding was checked, with finite coverage of input states. Random cases and reference profiles share the same Python model. No formal equivalence, synthesis, timing closure at 60 MHz or area result is claimed. Tests use short integration fixtures. Divider and watchdog state, clocked lane control, safe pin release, electrical resolution and Phase 2.4 remain outside this change.
