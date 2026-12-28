# PE-512 V4.1 · Phase 2.2 synchronous fetch

## Interface and timing

One `pe512_fetch_bank` per physical port. Parameter `BANK_ID` (one bit) selects lanes 0/1 or 2/3. The pair packs bank A into the low slice of each vector and B into the high slice. All controls are one bit unless specified. One rising clock `clk` serves the scheduler and memory.

| Ports per bank | Contract |
|---|---|
| `rst_n`, `ena`, `halt`, `run` | Synchronous clear on reset, deselect or accepted HALT, in priority over RUN. Suppress both the old response and the new access on a clear edge. RUN from idle primes both banks. |
| `running`, `prime_addr[7:0]` | Registered prime valid and physical address for the next edge. Even and odd windows alternate locally from a common RUN. |
| `successor_pc[6:0]` | Decision for this edge's returning lane, including a hold on block, delay, disable or termination. E1 ignores this input. |
| `host_req`, `host_write`, `host_addr[7:0]`, `host_wdata[15:0]` | Physical access while halted. Pair selects one port with `host_bank`. A running fetch or RUN takes priority over a new host command. |
| `mem_en`, `mem_we`, `mem_addr[7:0]`, `mem_wdata[15:0]`, `mem_rdata[15:0]` | One synchronous port. A read samples the address and registers the word at H. A write has no response. |
| `slot_valid`, `slot_lane[1:0]`, `slot_pc[6:0]`, `slot_word[15:0]` | Scheduled return, qualified by the saved read tag. The pair latches `mask[3:0]` at RUN and reports `allowed` for enabled slots. Actual lane readiness is external. |
| `host_valid`, `host_tag[7:0]`, `host_word[15:0]` | Read completion on the selected bank at H+1. The physical tag includes bit 7. Valid denotes transaction timing only. |

Use one accepted command per edge. HALT wins any conflict. A second RUN while running is ignored. A previous halted read can finish alongside a following access. Reset, deselection and HALT cancel pending reads. Real RUN acceptance after reset or deselection requires an upstream reload check.

| Bank A edge | Sample before edge | Consume before edge | Prime after edge |
|---|---:|---|---:|
| E0 RUN | — | — | 0 |
| E1 | 0 | — | 128 |
| E2 | 128 | L0 PC 0, `1025`, jump | 37 |
| E3 | 37 | L1 PC 0, `B000`, hold | 128 |
| E4 | 128 | L0 PC 37, `605A`, advance | 38 |

The tag and registered memory output from E1 remain stable until consumed at E2. At E2 the live address already selects the other window. The successor chosen at E2 supplies the E3 request and the E4 return.

## Verification record

**All required simulation gates passed.** Local branch `rtl/phase-2-2-fetch` starts at the verified FIFO commit `ef702b59cb817bf5c1472a5dac628f0e99121727`. This report covers the uncommitted changes on that base. No model, ISA, firmware, prior test, FIFO or saved evidence changed. No contract conflict was found.

Linux, Python 3.12.14 with assertions enabled, cocotb 2.0.1, Icarus/vvp 12.0 and Verilator package 5.38.0 (CLI reports `UNKNOWN.REV`). Both simulators use the repository setup. The native and cocotb clocks have a 16,666 ps period. Native timeout is 2 µs and cocotb timeout is 1 ms.

| Check | Measured outcome |
|---|---|
| Starting `make doctor`, `make check`, `make check-fifo` | All passed. Register smoke, Python 39/39 in 12.462 s, FIFO 14 native checks, 400 cases and 10,000 stress edges |
| Clean rerun after mutations | All four Make gates exited 0. Register smoke 256 edges, Python 39/39 in 10.641 s, FIFO 400/400 plus 10,000 stress edges. Each of the three cocotb XML files had one passing test and no failures, errors or skips |
| Additional reference regressions | Python full passed in 67.503 s including eight scenarios and 4,096-word loopback. All 46 wire timing cases passed and matched the saved sweep byte for byte. FIFO mutation rejected at case 118 |
| Fetch lint and native simulation | Production bank, pair and timed bench passed Verilator with warnings enabled. Native assertions passed for host accesses, startup, branches, holds, HALT and restart |
| Reference replay | All 15 masks × 20 edges × 2 banks, 600 unique rows, 300 paired edges. Reverse bank order identical. All primes through E18 and E19 cancellation checked |
| Host isolation | All 512 distinct words read back by physical address, including 0, 127, 128 and 255 on both banks. Four full read passes and three individual readbacks per bank. Running requests and conflicting writes left memory intact |
| Controls | HALT after 1, 2, 3 and 4 samples. Pending host reads killed by HALT, reset and deselect on each bank. Fetch cancellation, no automatic resume and warm memory retention passed |
| Fetch cocotb | 15,118 checked paired edges overall, 251,964.921 ns including initial reset. No unexplained losses, duplicates, misrouting, donated slots or deselected accesses |

The prompt generator matched verbatim. The generated and observed CSV files both hashed to SHA-256 `4b37c2b2a4324841ec4d1d20a711a9124e9f98e50e8278c333de6b4d573d3234`. Only the command, mask and applicable successor PCs drive execution during replay. The checker drives on falling edges, samples settled port signals before the next rising edge and checks registered primes in the read-only phase afterward. Meaningful X/Z values fail. The scoreboard maintains two PCs and one outstanding read per bank, independently of the RTL. It compares both banks to the same alternating phase, including fully masked banks.

### Stress and trace evidence

Seed 512 drives 10,000 extra paired edges over 20 RUN epochs. All 256 physical addresses and all 256 lane/PC tags were exercised per bank. Each bank sampled 9,960 fetches, delivered 9,940 and deliberately cancelled 20 on HALT. Counts below classify successor decisions, including random branch choices that can select any legal PC.

| Bank | Hold | Sequential | Branch | Inactive | Total returns |
|---|---:|---:|---:|---:|---:|
| A | 2,779 | 2,737 | 2,683 | 1,741 | 9,940 |
| B | 2,785 | 2,833 | 2,832 | 1,490 | 9,940 |

[Native waveform checkpoints](results/phase-2-2/native.csv) use decimal fields with −1 for absent values. E2 at 224.991 ns returned L0 PC 0 while sampling 128. E5 at 274.989 ns returned L3 PC 127 from physical 255 with word `70C3`. HALT at 291.655 ns suppressed both samples and both returns. RUN at 308.321 ns primed 0/0. At 324.987 ns both banks sampled 0 with no return. At 341.653 ns L0 and L2 returned PC 0 again. The first three startup edges matched exactly after removing timestamps.

[Mask 15](results/phase-2-2/mask15.csv) includes the L0 wrap at E8, held L1 and final unused primes 37/1 at E18. [Control sequences](results/phase-2-2/controls.csv), [coverage](results/phase-2-2/coverage.json) and [first divergences](results/phase-2-2/mutations.json) accompany the report. Coverage readback and unwritten counters span the directed tests. Fetch counts and address/tag sets cover stress only.

### Failures and fixes

- Icarus initially treated a generate index in a port expression as an implicit net. A local constant per generated bank fixed elaboration. This did not establish functional sensitivity.
- The first functional run incorrectly used the unused E1 successor. The native pair primed `FFFF` instead of `8080`. Cocotb mask 1 E1 saw bank A address 255 instead of 128. Both runs exited 2. Qualifying successor use with the pending fetch tag fixed the first odd prime. The unused input stays at 127 during replay.
- Timed bench lint flagged clock initialization and unused host data. A single clock process and explicit host return assertions resolved the warnings.
- Two isolated mutations each compiled, ran and exited 2 with a checked assertion at partial-load mask 1, E2, cycle 134, bank A. Using the live lane returned `slot_lane=1` instead of 0. Delaying the successor one edge produced `prime_addr=127` instead of 37. Temporary RTL was removed before the clean rerun.

## Independent rerun

From the repository root, run `make setup` only if the toolchain is absent. Use fresh build directories for a clean rerun. The mutation targets succeed only when their inner simulations fail as expected.

```sh
make doctor
.venv/bin/python verification/vectors/check_mutation.py
make check-fetch-mutations
make check
make check-fifo
make check-fetch
.venv/bin/python -m pe512 full --out build/phase22-review/python-full
.venv/bin/python tools/sweep_review.py > build/phase22-review/sweep.csv
cmp build/phase22-review/sweep.csv docs/results/sweep.csv
cmp build/phase22/coverage.json docs/results/phase-2-2/coverage.json
cmp build/phase22/controls.csv docs/results/phase-2-2/controls.csv
git diff --check
git status --short
```

`make check-fetch` selects `pe512_fetch_pair`, `tb_pe512_fetch_pair` and `verification.check_fetch`. It regenerates `build/phase22/fetch.csv`, validates tuple coverage and hash, compares `observed.csv`, and requires fresh waves, XML, logs and PASS markers. Under `build/pe512_fetch_pair/` find `fetch.vcd`, `cocotb/pe512_fetch_pair.fst`, `results.xml`, `native.log` and `verify.log`. This run's baseline, clean logs and mutation evidence are under `build/phase22-baseline/`, `build/phase22-review/` and `build/phase22-mutations/`.

## Open boundaries

The test-only memory has one registered read port and no initialization. The checker records physical write history separately from reload eligibility. Two unwritten host transactions and three inactive slots from uninitialized windows were checked for timing and routing only. Their data never qualified as trusted instruction data. The Python sentinel and status 7 remain reference semantics. How hardware will retain physical history and encode unwritten reads is an open integration decision.

No stage required for this milestone was skipped. These simulations establish the scheduler contract at the memory boundary. Macro integration, synthesis, timing closure at 60 MHz, area, load authorization, serial framing, lane execution and full-chip equivalence remain open. Phase 2.3 has not started.
