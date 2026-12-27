# PE-512 V4.1 · Phase 2.1 verification report

**Passed all requested Phase 2.1 checks. Ready for owner review.** The only production module is a four-entry, 16-bit synchronous FIFO. The TX0/RX2 pair and pending XFER reply live in a verification fixture. No later phase was started.

## Scope and baseline

- Review branch `rtl/phase-2-1-fifo` starts at reviewed main `096de012e68ef36c9c447ea2b4c19c23212c9d3f`. The initial setup checkout at `0d187b0` had the same tree.
- The reference packages and tests match Python baseline `939d5b98b1ee78815c20610a5f231c93d59dd320`. The golden model, ISA, firmware, original tests and reference evidence are unchanged.
- Linux, GNU Make 4.4.1, Python 3.12.14 with assertions enabled, cocotb 2.0.1, Icarus and vvp 12.0 stable. The Verilator wheel is 5.38.0. Its version command prints `rev UNKNOWN.REV`.
- The simulation period is 16,666 ps, approximating the 60 MHz target at 1 ps resolution.

The [cycle table](../rtl/README.md) specifies the old-occupancy rule. Neither operation can enable its peer on the same edge. A simultaneous read and write on empty accepts only the write. At full it accepts only the read. At counts one through three it consumes the old head and appends the new word. Synchronous reset and local flush suppress grants and clear pointers and count without clearing the array. The fixture captures the accepted RX head and the space remaining in TX after both grants on the XFER edge.

## Results

| Run | Measured result |
|---|---|
| Before FIFO changes, `make doctor` and `make check` | Passed. Default register lint and SV smoke passed, cocotb 1/1 over 256 edges, Python quick 39/39 in 13.341 s |
| Clean `make check` | Exit 0. Register lint and native smoke passed, cocotb 1/1 over 256 edges, Python quick 39/39 in 11.594 s |
| Production lint | `pe512_fifo` passed Verilator `-Wall --assert` with no warnings |
| Fixture lint | `pe512_fifo_xfer` passed the same checks with both sources |
| Native SV | Icarus compiled the fixture and self-checking bench. All 14 checked steps passed |
| Reference generation | 400 cases in each bank order. All 400 pairs matched. IDs 1–400, 400 unique input tuples, 22 columns, 401 CRLF line endings including header |
| CSV replay | 400/400 passed, including independent reset, oldest-first prefill, pre-edge grants and heads, post-edge flags and pending reply, shadow OSR0/ISR2 and ordered drains |
| Directed behavior | Passed wraps, independent flush with peer data, active-request reset and recovery, idle retention, retries, concurrent transfers, consecutive replies, tag 15 to 0, zero RX word and empty poll with successful TX |
| Stress | 10,000 additional edges, seed 512. Both queues drained and all required coverage bins hit |
| Clean `make check-fifo` | Exit 0 and final PASS. Cocotb XML 1/1 passed, 0 failures, 0 skips. 13,060 checked edges across all phases, 217,666.293 ns simulated with startup reset |

Both build directories were absent at the start of the clean rerun. The two XML files each contained the expected test with no failure, error or skip. The smoke and FIFO FST files were nonempty. No required stage was skipped.

The 3,127-byte generator matched the prompt's Python block byte for byte. It ran in a fresh build subdirectory against copies of the two reference packages. The raw CSV SHA-256 was `246a1990c018ec859a753791c2ba4f92777e8bb533abf58d5bab2489636c70d7`.

## Trace checkpoints

Both use request `D4C8BEEF`, PULL asserted and PUSH of `5AC3`. Grants are host TX, host RX, lane PULL, lane PUSH. Counts are TX/RX. The native VCD was read back to confirm the settled pre-edge grants and registered outputs. Cocotb also logged both cases.

| Case | Native rising edge | Old | Grants | Final | TX free | Pending reply |
|---|---:|---|---|---|---:|---|
| 304 | 41.665 ns | 0/0 | `1001` | 1/1 | 3 | `04980000` |
| 400 | 174.993 ns | 4/4 | `0110` | 3/3 | 1 | `04482201` |

## Stress coverage

The independent deque scoreboard snapshots both queues before computing grants. It drives on falling edges, samples settled signals before the rising edge and uses the read-only phase after that edge. Each denied request remains pending independently. The write payload stays stable until acceptance. The occupancy bins below count old states on stress edges only.

| Queue | Empty | 1 | 2 | 3 | Full | Write wraps | Read wraps |
|---|---:|---:|---:|---:|---:|---:|---:|
| TX0 | 1,771 | 2,688 | 2,022 | 2,293 | 1,226 | 1,123 | 1,122 |
| RX2 | 1,361 | 2,356 | 2,121 | 2,630 | 1,532 | 1,137 | 1,136 |

| Queue | Denied write edges | Successful write retries | Denied read edges | Successful read retries |
|---|---:|---:|---:|---:|
| TX0 | 790 | 437 | 1,198 | 586 |
| RX2 | 1,022 | 522 | 886 | 464 |

Wraps are inferred from every fourth accepted operation since reset. Pin-level data order and final drains check their effects. Multiple denied edges can precede one successful retry.

## Failure investigation and negative control

1. Before RTL existed, the new bench failed elaboration with missing module `pe512_fifo_xfer` and make exit 2. This established top selection only.
2. The first integrated cocotb run observed unknown counts at 1 ns. Icarus could deliver the initial clock transition from X to 0 as a falling edge before synchronous reset. The checker now waits for an initial rising edge and read-only phase under reset. All meaningful X/Z checks remain enabled.
3. A temporary copy admitted writes when full if a read was requested. The same checker compiled and ran, then failed at **case 118, cycle 870**, seed 512. TX was empty, RX held `2201 2202 2203 2204`, the host polled with `D4480000`, PULL was idle and PUSH offered `5AC3`. Expected grants were `0100`. Actual grants were `0101`. The runner checked the functional assertion in XML and make exit 2. It removed the temporary sources and outputs before the passing clean runs.

## Files and rerun

| File | Role |
|---|---|
| `rtl/pe512_fifo.sv`, `rtl/README.md` | Production FIFO and cycle contract |
| `verification/pe512_fifo_xfer.sv` | Two-instance fixture and pending response |
| `verification/tb_pe512_fifo_xfer.sv` | Native immediate assertions, watchdog and short VCD |
| `verification/check_fifo_xfer.py` | Pin checks, CSV replay, directed and stress tests |
| `verification/vectors/make_vectors.py`, `prepare.py`, `check_mutation.py` | Original generator, isolated generation and validation, repeatable negative control |
| `Makefile`, `README.md`, `docs/systemverilog.md`, `docs/phase-2-1.md` | Build targets, entry points and this report |

From the repository root, use `make setup` once if the pinned tools are absent. With the existing environment run

```sh
make doctor
.venv/bin/python verification/vectors/check_mutation.py
make check
make check-fifo
git diff --check
git status --short
```

For individual FIFO stages run

```sh
make lint TOP=pe512_fifo SOURCES="rtl/pe512_fifo.sv"
make lint TOP=pe512_fifo_xfer SOURCES="rtl/pe512_fifo.sv verification/pe512_fifo_xfer.sv"
make sim TOP=pe512_fifo_xfer SOURCES="rtl/pe512_fifo.sv verification/pe512_fifo_xfer.sv" TB_TOP=tb_pe512_fifo_xfer TB=verification/tb_pe512_fifo_xfer.sv
make verify TOP=pe512_fifo_xfer SOURCES="rtl/pe512_fifo.sv verification/pe512_fifo_xfer.sv" TEST_MODULE=verification.check_fifo_xfer
```

The last command runs `make fifo-vectors` automatically. The [published results](results/phase-2-1/) include [stress coverage](results/phase-2-1/stress-coverage.csv), [checkpoint observations](results/phase-2-1/checkpoints.csv) and the original cocotb XML for [FIFO](results/phase-2-1/pe512_fifo_xfer.xml) and [smoke](results/phase-2-1/smoke_reg.xml). The XML random seed is set by cocotb. The independent stimulus generator uses seed 512. Waveforms, logs and other per-run files remain in the ignored `build/` directory.

| Evidence | Path relative to the repository |
|---|---|
| Native waveform | `build/pe512_fifo_xfer/fifo_xfer.vcd` |
| Cocotb waveform | `build/pe512_fifo_xfer/cocotb/pe512_fifo_xfer.fst` |
| Results | `build/pe512_fifo_xfer/results.xml`, `build/smoke_reg/results.xml` |
| Vectors and stage logs | `build/pe512_fifo_xfer/fifo_xfer.csv`, `build/pe512_fifo_xfer/native.log`, `build/pe512_fifo_xfer/verify.log` |
| Run logs in this workspace | `build/phase21-{doctor,baseline,red,dev,mutation,check,fifo}.log` |

## Limits

This verifies the FIFO and a legal TX0/RX2 pending-reply fixture in simulation. OSR and ISR are checker shadows. Paused requests demonstrate data retention only. HALT control, SPI framing, decoding, scheduling, lane execution and full-chip equivalence remain unverified. Simulation provides no synthesis, timing closure, area or physical-design evidence. Work stopped before the SRAM scheduler.
