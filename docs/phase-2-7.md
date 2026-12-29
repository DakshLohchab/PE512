# PE-512 V4.1 Phase 2.7 — Management SPI and XFER

**Scoped PASS for independent review.** All eight reference cases, 99 frames and 120,544 measured edges matched. The integrated firmware completed every scheduled service run at or below 570 cycles without a blocked FIFO instruction. A deliberate 571-cycle gap stopped the host. The principal margin concern is that TX2 reached zero during NOP substitution. No behavioral mismatch remains open within the tested scope.

The local branch `rtl/phase-2-7-management-spi` starts directly at [7bdfa1d7b20c13f2724d37af75dfae047719c930](https://github.com/DakshLohchab/PE512/commit/7bdfa1d7b20c13f2724d37af75dfae047719c930). There were no intervening changes. Both Phase 2.6 manifests passed on the base. The Makefile is the sole modified historical input. All prior RTL, Python, firmware, ISA, queue depths, tests and evidence are unchanged. The new work is an uncommitted local diff. Phase 2.8 has not started.

[Measured summary](results/phase-2-7/summary.json) · [Frame table](results/phase-2-7/frames.csv) · [Mutations](results/phase-2-7/mutations.json) · [Synthesis](results/phase-2-7/synthesis.json) · [Evidence archive](results/phase-2-7/evidence.zip)

## Hardware and controller boundary

- [Transport](../rtl/pe512_mgmt_spi.sv) samples CS_n, MOSI and SCLK from UI bits 2, 1 and 0 through two dedicated stages initialized to binary 100. Old stage two and saved CS/SCLK determine events. A transition sampled at E acts at E+2. All state advances on the rising core clock. CS changes take priority. CS fall registers reply bit 31. SCLK rises shift MOSI left and count up to 33. Falls select the next MISO bit through count 31. Bit zero holds until CS rise, including extra clocks.
- `frame_end` marks an active synchronized CS rise. `valid` qualifies a length of 32, independently of opcode legality. A wrong length raises `frame_error`, suppresses requests and stores 10000000 hex. [XFER decode](../rtl/pe512_xfer.sv) checks opcode D, reserved bits and data without offer. Bad operands raise `field_error` and store status 3, tag and zeros. Disabled selectors may be nonzero. Legal requests present independent offer and poll intents before that same edge.
- [Composition](../rtl/pe512_managed_core.sv) contains one unchanged core. Admission uses old counts and head words. The response captures status zero, tag, both grant bits, four minus the selected post-operation TX count, three zeros and granted RX data or zero. This uses t even on a poll-only request. Shifting never stalls lane execution. No queue, count mirror, generated clock or extra arbitration cycle was added.
- For a valid non-XFER, `other_valid` qualifies `word` before the committing edge. Supply `response` then, or assert `defer` and return the original metadata and data with `return_valid` on the next edge. The responder owns metadata. The transport holds a pending request until return. It ignores unsolicited returns. Synchronous reset or deselection wins over every event and clears pending, reply, sampling history, active state, length, shifter and MISO. READY resets high. During operation it registers synchronized CS high with no pending read. An active frame necessarily has synchronized CS low. A wire error has reply priority, then an immediate valid reply, then a pending return. The master waits for READY before another frame.
- The [verification fixture](../verification/pe512_spi_fixture.sv) supplies a limited responder for legal NOP, RUN, HALT and eligible halted A/B reads, the original synchronous SRAM models and a test-only sticky error accumulator. The controller must enforce command and load eligibility later. UO is packed as `{core_uo[7:3],irq_in,ready,miso}`. UIO and OE pass through. Extended tests set the external IRQ input low and exclude the Python-generated IRQ from comparison. Error bits and the remaining pins are checked separately.

## Reference and failure analysis

The [unmodified appendix](../verification/vectors/spi_cases.py) produced the specified hashes before implementation. [Replay](../verification/spi_replay.py) drives raw pins before each edge. It samples frame events, requests, grants and lane operations before the edge, then reads outputs, counts and state after nonblocking updates. A separate decoder samples registered MISO at the Bus.raw sample times, three 120 MHz quanta before each rising SCLK. No command is driven from the expected request field.

| CSV | Rows | SHA-256 of reference and compared output |
|---|---:|---|
| edges.csv | 120,544 | `793b64329e231e0512541faa03d08143dc0ea3d05a894369365aff0b027b19f2` |
| frames.csv | 99 | `506703b0325a36dabb9743b252ee076716d6648f7be863a5a84899a7efb3c5a2` |

The archive preserves native traces separately. Their whitespace-separated hexadecimal fields follow `FIELDS` in the replay script. Pre-edge fields run through `push`, post-edge fields begin at `active`. Unqualified SRAM words can be unknown with no slot. A request of −2 means no end and −1 means wrong length. Three-bit count slices start with L0 at the low end.

1. The initial negative transport test observed bit 31 low instead of high when the test design selected bit 30. Selecting bit 31 passed the tagged NOP and dummy frame with diagnostic reply 81234567 hex, including held bit zero, a single completion and READY. Case 4 seeded 80000001 hex through a preceding responder frame.
2. The first integration discrepancy was case 6 E1, idle count 32 against 0. The Python fixture created a queue directly. Real serial prefill ended with a 32-bit NOP. In cases 4, 6 and 7 the checker explicitly requires raw count 32 during that initial idle interval and maps it to the model's zero until the first synchronized CS fall. The DUT receives no hierarchical writes. Raw traces include the setup prefix. All measured active counts and subsequent idle counts compare directly.
3. The first seeded traffic run missed empty-poll rejection. Three initial poll-only requests before supply now guarantee this boundary. The same random seed then covered both denials. Assertions and protocol speeds stayed unchanged.
4. An initial scratch patch check inherited the parent Git working tree and skipped the exported files. The source manifest caught the unchanged Makefile and missing files. Isolating Git discovery at the export boundary fixed the check. The clean export passed all 94 input hashes before simulation.

**Case 400.** Both bank orders loaded synchronous program memories while halted and accepted TX0 words 1111, 2222, 3333 and 4444 hex through serial XFER. Mask 5 ran at E0 with DIV 0100 hex. L2 pushed 2201 at E34. L0 completed WAIT at E500. D4C8BEEF began at q22 and raw CS rose at q999, first sampled at E500. At E502 the pull consumed 1111, the full-queue offer failed, and poll mask 4 returned 2201. Counts became TX0=3 and RX2=0 with credit 1. The q1102 NOP shifted **04482201**. The case 6 checker rejected the late-completion mutant at E502 because the request was absent. See [E34 through E503 checkpoints](results/phase-2-7/case6.json).

## Additional checks

| Test | Result |
|---|---|
| Icarus and [cocotb XML](results/phase-2-7/transport.xml) | 1 passed, 0 failed, 0 skipped. Lengths 0, 1, 30, 31, 32, 33, 48, 64, 96. Inactive X, stray clocks, coincident CS/SCLK, stuck selection, registered output stability and asymmetric replies passed |
| Cancellation | Reset and deselection each tested at 32 sampling positions, completion and pending return. All 68 suppressed stale state and requests |
| [Selected queue harness](../verification/tb_pe512_xfer.sv) | 6,400 combinations of 16 selector pairs, four direction masks, 25 occupancy pairs and four local request masks using two real FIFOs. Includes abstract local combinations impossible in one lane slot |
| Integrated collisions | Eight runs with actual PULL and PUSH at empty, interior and full. Retry only the unfinished direction. With two old RX words, the first poll returned 0 and a simultaneous PUSH appended a word. A TX-only retry left two words. Repeating the poll incorrectly took 1 and left one |
| Reads and lane schedule | Physical A/B/A replies retained metadata and had one-edge pending turnaround. E7 error events 2A80, E8 dual JMP to zero, E9 both reads at zero and E10 both HIGH passed amid serial traffic |
| Seed 270512 | 92,409 edges. Three poll-only probes and 128 seeded requests. 15 wrong lengths, 8 bad fields. 71 accepted and 3 rejected offers. 53 successful and 2 empty polls. Both grants 35, TX only 36, RX only 18, neither 19. Sample phases 0/1 covered 56/59 frames at 4 MHz and 8/8 at 1 MHz. Every FIFO read and write pointer wrapped at least twice by grant accounting |
| Negative controls | 10/10 independent builds produced the specified first functional difference. Early sampling E11, late completion E502, wrap E1554, invalid field E4724, lost bit 31 E11, wrong bank E502, old credit E501, coupled grants E501, stale reply E501 and early READY E1917. Clean cases 2, 4, 5 and 6 then passed |

The additional integrated runs covered 617,578 edges including serial setup, collision tests and the deliberate timing violation. This count excludes the appendix, native unit tests and repeat builds.

## Bounded firmware service

The [traffic driver](../verification/spi_traffic.py) loaded the actual UART TX, UART RX, SPI and I²C images through the halted memory interface. A test-only configuration port supplied the model's settings. Twelve serial offers and their dummy frames at 1 MHz prefilled four words each on TX0, TX2 and TX3. RUN and the following stream used 4 MHz. The measured half-periods were 30 setup cycles and alternating 7/8 streaming cycles. The [waveform audit](../verification/audit_spi.py) checked eight core cycles from CS fall to first rise and last fall to CS rise, at least eight before reselection, and every synchronized completion including RUN to first service.

The Python scheduler and device model generated the raw input script. The RTL replay checked the resulting outputs and state on every edge. A second scheduler then used only the reconstructed MISO and external CS times, checking every reserved command. Fresh devices consumed the recorded RTL outputs and reproduced all external input samples. FIFO counters and internal signals served only as passive checks. The archive includes raw stimulus, frame transcripts, device payloads, commits and occupancy results.

The host repeats S U S S I S with S=TX2/RX2, U=TX0/RX1 and I=TX3/RX3. At 570 cycles, six slots take 57 µs. The four S slots provide 70,175 opportunities/s per direction before substitutions, against 62,500 required. We requested 1 ms per run with seed 512. Durations below span synchronized RUN to HALT, including 540 cycles after the last service. They exclude setup and the trailing NOP.

| Schedule | Slots | First gap | Min–max cycles | RUN to HALT | UART TX/RX bytes | SPI words each way | I²C Sr / STOP | FIFO blocks |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 540 | 112 | 540 | 540–540 | 61,020 cycles / 1,017 µs | 11 / 11 | 63 | 2 / 1 | 0 |
| 570 | 106 | 570 | 570–570 | 60,960 / 1,016 µs | 11 / 11 | 63 | 2 / 1 | 0 |
| Varying | 109 | 540 | 540–570 | 61,004 / 1,016.733 µs | 11 / 11 | 63 | 2 / 1 | 0 |
| 570 with NOPs | 106 | 570 | 570–570 | 60,960 / 1,016 µs | 11 / 11 | 63 | 2 / 1 | 0 |
| 571 violation | 1 attempted | 571 | 571 | E46556 to E47127 | — | — | — | Expected host abort |

The five substitutions used absolute slots 0, 24, 48, 72 and 96. Occupancy ranges in the first three runs were L0 TX 2–4 / RX 0, L1 TX 0 / RX 0–1, L2 TX 1–4 / RX 0–2 and L3 TX 2–4 / RX 0–1. Only L2 TX changed under substitution, reaching **0–4**. That zero is a margin warning even with zero unexpected blocks. Every completed run pulled 12, 0, 64 and 8 TX words, pushed 0, 11, 63 and 2 RX words and returned 0, 11, 62 and 2 words in lane order. The final SPI RX word remained queued as predicted. Wire payloads, partial SPI bits, queued suffixes and packet order matched. No unexpected error or fault occurred.

Frame n reports during n+1. The host reserves n+1 before shifting n, so a report can first fund n+3 after deducting outstanding same-queue offers in n+1 and n+2. The tests covered first-use timing and a synthetic two-reservation deduction. Each completed run crossed six four-bit tag wraps while maintaining absolute indices. The first service received RUN, HALT shifted the last service reply, and the final NOP acknowledged HALT. No pending reports remained. Duplicate, missing, bad-status, wrong-tag, impossible-credit and missing-RUN reports stopped the stream. The Python epoch regression booted afresh with zero credits after abort. The 571-cycle test stopped after the first offending gap without blindly replaying a transfer.

## Prior gates and structural checks

All prior gates ran on an unmodified export. The 39 Python tests, register smoke test, FIFO through core regressions and lane, pair and core synthesis passed. Sample sizes included 400 FIFO cases in both bank orders, 600 fetch rows, 91,328 decode cases plus 10,000 random attempts, 1,328 lane rows, 342 pair rows and 1,056 core rows plus 20,480 randomized core edges. All 34 prior mutants were rejected (1 FIFO, 2 fetch, 3 decode, 5 lane, 16 pair, 7 core).

**Python-only measurements.** The separate full run passed eight scenarios including expected NACK and timeout responses. The nominal 601,020-cycle run completed 115 bytes per UART direction, 626 SPI words and 16 I²C stops. Loopback passed 4,096 words with 65,536 rising and 65,536 falling edges. All 46 sweep points passed and the CSV matched the historical file byte for byte. These longer measurements cover the Python reference. RTL service lengths are in the preceding table.

Verilator project lint passed with `-Wall --assert`. Icarus simulated four-state behavior. Flattened Yosys `synth -noabc` used the prior generic settings, primitive whitelist, latch exclusion, structural checks and zero-loop checks. The netlist audit verified all sequential clock inputs use the same positive-edge core clock. Every raw data input feeds only the corresponding first-stage D, each first-stage output feeds only its second-stage D, and both stage attributes survive. MISO and READY trace to registers.

| Generic block | State bits | Combinational cells | Two-stage chains |
|---|---:|---:|---:|
| Reviewed core | 1,049 | 5,087 | 13 |
| Transport alone | 82 | 176 | 3 |
| Managed core | 1,131 | 5,355 | 16 |
| Integrated change | +82 | +268 | +3 |

Stage-two CS to offer and poll grants was 12 levels each. CS to TX credit was 22, credit to reply D was 3 and CS to reply was 25. The full TX credit cone reached 33 levels and reply D reached 36. Fixed protocol pin D/E/reset paths remained 42/41/2, UIO data 40/36/40 and OE 41/36/40. The production controller, SRAM macros and pad delays are excluded. These structural levels establish neither achievable frequency nor tile fit.

## Reproduction and scope

Tools were Python 3.12.14 with assertions, cocotb 2.0.1, Icarus 12.0, Verilator package 5.38.0 and Yosys 0.72 fef57373c. Run the historical manifest commands on the approved base before applying the patch. Run the rest from the repository root with the existing environment.

```sh
sha256sum -c docs/results/phase-2-6/source.sha256
sha256sum -c docs/results/phase-2-6/evidence.sha256
make doctor check check-fifo check-fetch check-decode check-lane check-lane-synth check-pair check-pair-synth check-core check-core-synth
.venv/bin/python verification/vectors/check_mutation.py
make check-fetch-mutations check-decode-mutations check-lane-mutations check-pair-mutations check-core-mutations
cmp build/phase26/expected.csv build/phase26/clean/sim/observed.csv
mkdir -p build/phase27
.venv/bin/python -m pe512 full --out build/phase27/full
.venv/bin/python tools/sweep_review.py > build/phase27/sweep.csv
cmp docs/results/sweep.csv build/phase27/sweep.csv
# Apply the review patch after checking the base.
sha256sum -c docs/results/phase-2-7/source.sha256
.venv/bin/python verification/vectors/spi_cases.py build/phase27/model
make check-spi
make check-spi-mutations
make check-spi-synth
sha256sum -c docs/results/phase-2-7/evidence.sha256
git diff --check
```

A second run of `make check-spi` on the patched clean export passed. All 59 compared traces, stimuli, CSVs and JSON records matched the workspace run byte for byte after decompression. The archive includes their individual digests in `clean-comparison.sha256`.

The [source manifest](results/phase-2-7/source.sha256) covers the actual source inputs. The [evidence manifest](results/phase-2-7/evidence.sha256) covers the review records separately. No required gate was skipped. This is a bounded digital simulation and structural review. There is no RP2350 measurement, physical CDC or metastability signoff, constrained timing, area, power or SRAM characterization. Hardware validation still needs to demonstrate the actual service-gap bound under host load. Production register validation, load tracking, sticky policy, IRQ, memory macros and chip integration remain future work. **Proceed to Phase 2.8 only after independent review.**
