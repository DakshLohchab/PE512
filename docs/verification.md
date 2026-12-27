# PE-512 V4.1 verification report

**27 December 2026 UTC · Linux · CPython 3.12.14 · Python model only**

**Result.** The clean-worktree regression passed all 39 tests and eight concurrent experiments. The independent 30 ms run also passed. Every principal experiment exceeded 600,000 running core edges. No host deadline or FIFO demand bound was missed. The intended I²C failures remained local. The model is suitable as an executable baseline for design review. Before an RTL freeze, review the interface choices, real host scheduling margin and interrupted-transfer behavior described below.

[Full measurements](results/full.json) · [Long run](results/long.json) · [Full console log](results/final.log) · [Long console log](results/long-final.log) · [Waveforms, traces and images](results/traces.zip) · [Architecture decisions](decisions.md)

## Reproduction and scope

The starting revision was `f1a6987cc2157126831e5bd9b4f327c340fe630f` on origin/main. The reviewed implementation matched the handoff. After a clean compatibility check, the combined patch was applied once. Additional work included the setup threshold and false-start controls, a complete transaction comparison, measured boot counters, per-Sr records and diagnostic tools.

**Tested source** — [`1433ad65d61b4b22bb8d1fc344f42acd71f7865c`](https://github.com/DakshLohchab/PE512/commit/1433ad65d61b4b22bb8d1fc344f42acd71f7865c). All corrected runs used a fresh detached worktree at this SHA with assertions enabled and new output directories. The following commit carries documentation and evidence only. Prior evidence is preserved in the parent history. No supplied result was used as a new measurement. Some commands overlapped in wall time.

| Command from repository root | Time or coverage | Result |
|---|---:|---|
| `python -m pe512 quick` | 15.344 s | 39 passed |
| `python -m pe512 full --out artifacts` | 83.257 s | Pass |
| `python -m pe512 scenario --ms 30 --gap vary --wave 0 --out artifacts-long` | 19.190 s | Pass |
| `python tools/sweep_review.py > sweep.csv` | 1 control + 45 stretches | Pass |
| `python tools/reproduce.py` | 2 I²C and 2 UART observations | As expected |

[Quick log](results/quick.log) · [Extended sweep log](results/sweep.log) · [Handoff script run](results/supplied.log) · [Corrected probe](results/probe.log). The corrected command logs retain stdout, stderr and exit status. The handoff script was run from both checkout roots using `python ../handoff/sweep_review.py`. Its timing columns matched the repository sweep on all 46 rows in each checkout.

Traffic and variable service gaps use independent generators seeded with 512. UART phase offsets in the full cases were 17 quanta for nominal and isolation, 0 for fixed 570 and NOP, and 1 for varying gaps. Loopback uses seed 4096. Random interpreter comparisons use seeds 0–31. Simulated time is integer, independent of host execution speed.

## Reproduced defects and corrections

The [original 35 tests](results/base-quick.log) passed on the unmodified baseline. To repeat the diagnosis, check out the starting revision in a sibling worktree. From that directory run the two Python scripts above by their paths in the corrected checkout. They import the implementation under the current working directory. The extended baseline sweep intentionally exits 1 after emitting its failing rows. The supplied script reports failures via its timing_pass column.

[Baseline diagnostic](results/base-probe.log) · [Baseline supplied-script output](results/base-supplied.csv) · [Baseline extended sweep](results/baseline.csv) · [Corrected extended sweep](results/sweep.csv) · [Baseline long run](results/baseline-long.json) · [Baseline long log](results/base-long.log)

| Measurement | Baseline | Corrected | Criterion |
|---|---:|---:|---|
| Nominal repeated START setup | 555 q | 675 q | ≥564 q |
| Clock 3 period, 5 q rise and 161 q stretch | 1,199 q | 1,239 q | ≥1,200 q |
| Minimum setup across 45 stretches | 525 q | 645 q | ≥564 q |
| Minimum period across 45 stretches | 1,199 q | 1,239 q | ≥1,200 q |
| Stretched cases meeting both limits | 0/45 | 45/45 | All |
| Default UART after 1 ms idle | 0x0880, no word | ERROR 0, one 0x5500 | Receive 0x55 |
| I²C transactions in 30 ms | 51 | 50 | Report actual progress |
| I²C write / read payload in 30 ms, bit/s | 27,722.78 / 27,189.65 | 26,656.52 / 26,656.52 | Excludes addresses |
| UART bytes each way / duplex SPI words in 30 ms | 345 / 1,875 | 345 / 1,875 | Preserve peer traffic |

The old monitor accepted a nominal Sr at q=41,260 after SCL rose at q=40,705. It missed the 9 q setup deficit. All 45 stretched cases violated setup and 24 also violated period. The new monitor rejects 563 q and accepts 564 q. The extra delay is confined to the data and address loops and preparation for Sr. The timing margin cost one completed transaction in the long run. The clock, dividers, credit rules, FIFO depth, ISA and protocol targets did not change.

The UART source started at q=122,002 after synchronized RUN at q=2,002. The external decoder observed 0x55 for both limits. WAIT_MAX=320 still gives the expected 0x0880 and no RX data. Only the normal listener now uses zero. A short pulse is discarded before a valid 0xA5. I²C retains a limit of 64.

The historical proof kit remains separate from this handoff. Its reported 9,184 states and 11,950 transitions are not fresh results. The projections below use their own explicit state definition.

## What the tests established

* **Assembler and decoder** — Checked all 65,536 encodings against independent operand sets. All 24,416 legal words round-tripped. All 41,120 illegal words were rejected by the disassembler. Sample raw illegal classes trapped locally. The assembler reproduced the specified 17-word SPI binary. Random programs compared 16,384 scheduled states to a separate interpreter, including countdown branches, delay, synchronizer history and wrap.
* **Timing and isolation** — Both banks reproduced the phase-zero output transitions at E2, E6, E10, E14 and E18. The odd lane faulted on the third miss at E7 or matched at E7 when raw input changed at E5. The even trace was unchanged. Also covered jump to 37 at E4, fixed inactive slots, 0x0180 and maximum divider behavior, limits 1, 2, 3 and 65,535, timeout-off, stale return invalidation, fresh-fault priority, simultaneous legal writes and unauthorized writes.
* **Management** — Checked 31, 32, 33 and 48 samples at 1 and 4 MHz with both input phases, MISO registration and final-bit hold, READY timing, reserved commands, field and state checks, sticky errors, tag wrap, stale responses, stopped-stream recovery and direction-specific retries. The 25 combinations of TX and RX occupancies covered both empty and full collisions and every intermediate occupancy. The harness separately rejected a 650-cycle commit gap.
* **Boot through pins** — The checked halted starting state took 1,066 host frames and 2,045,655 core cycles. A one-word load rejected RUN. The host read and cleared the sticky error, wrote 512 program words with padding, compared all 512 through both read ports, read back the configuration, prefilled 12 real TX words and verified clean status. No RUN, data or SRAM injection was used in the integrated path. The primary RUN committed at core edge 2,046,155. Repeated cases copied the verified pre-RUN state. The reverse case booted independently.
* **External protocols** — UART used independent back-to-back data, the four required patterns, eight directed receive offsets and an invalid stop. All four finite SPI modes transmitted 0x4231, received 0xB38A, restored idle and drained the result. I²C checks covered repeated START, controller ACK and final NACK, address and data rejection, stretching, stuck SCL, rise delay, safe output enables and STOP. Directed unit fixtures may inject setup state. The four-lane experiments use the real serial management interface and live peripheral wires.

## Concurrent measurements

Cycles span accepted RUN through HALT. Slots count stream frames, including explicit substitutions. First and maximum gaps are measured between synchronized commits starting at RUN. UART counts are complete transmitted bytes and received firmware pushes. SPI counts are complete decoded duplex words. STOP counts include the deliberate error STOP.

| Scenario | Cycles | Slots | First / max gap | UART TX / RX | SPI words | I²C STOP | Run time |
|---|---:|---:|---:|---:|---:|---:|---:|
| Nominal | 601,020 | 1,112 | 540 / 540 | 115 / 115 | 626 | 16 | 5.785 s |
| Maximum gap | 600,750 | 1,053 | 570 / 570 | 115 / 115 | 625 | 16 | 4.868 s |
| Seeded gaps | 600,655 | 1,082 | 540 / 570 | 115 / 115 | 625 | 16 | 4.753 s |
| Stretch | 601,020 | 1,112 | 540 / 540 | 115 / 115 | 626 | 16 | 4.888 s |
| Data NACK | 601,020 | 1,112 | 540 / 540 | 115 / 115 | 626 | 1 | 4.784 s |
| Stuck SCL | 601,020 | 1,112 | 540 / 540 | 115 / 115 | 626 | 0 | 6.125 s |
| Reversed evaluation | 601,020 | 1,112 | 540 / 540 | 115 / 115 | 626 | 16 | 5.008 s |
| 44 explicit NOPs | 600,750 | 1,053 | 570 / 570 | 115 / 115 | 625 | 16 | 5.073 s |
| Long, seeded | 1,800,685 | 3,245 | 540 / 570 | 345 / 345 | 1,875 | 50 | 16.852 s |

Application rates below count eight bits per complete UART character, 16 per complete SPI wire word, eight per ACKed I²C write data byte and eight per I²C receive PUSH. Headers, UART framing, incomplete SPI words and I²C addresses are excluded. Receive data can remain queued. These rates measure payload movement through the emulated interfaces, separate from delivery to host software.

| Scenario | UART TX and RX each, bit/s | SPI TX and RX each, bit/s | I²C write / read, bit/s |
|---|---:|---:|---:|
| Nominal and reverse | 91,843.87 | 999,900.17 | 27,153.84 / 25,556.55 |
| Maximum gap and NOP | 91,885.14 | 998,751.56 | 27,166.04 / 25,568.04 |
| Seeded gaps | 91,899.68 | 998,909.52 | 27,170.34 / 25,572.08 |
| Stretch | 91,843.87 | 999,900.17 | 27,153.84 / 25,556.55 |
| Data NACK and stuck SCL | 91,843.87 | 999,900.17 | 0.00 / 0.00 |
| Long, seeded | 91,965.00 | 999,619.59 | 26,656.52 / 26,656.52 |

UART TX measured **115,190.8328 baud** from start intervals of 10,416–10,420 quanta. The receiver’s external source ran at 115,200 baud. Received UART data occupy bits 15:8. The bad-stop test produced the lane-1 fault with zero RX pushes.

SPI clock spacing measured exactly 60 quanta per half-period, or 15 lane ticks. The selected target accepted continuous 1,000,000 bit/s in each direction, with 480 lane ticks per 16-bit word. The nominal trace had 20,033 clock transitions. The separate loopback compared 4,096 words in both directions and the returned host stream, with 65,536 rises and 65,536 falls. It used 7,334 service frames and 19.776 s wall time. The driver polled for 28,740 extra core cycles after the last falling edge to drain the result before HALT. The exhausted program then waited at PULL without producing extra clocks. This tail is outside the concurrent service guarantee. Targets requiring per-word CS gaps need separate rate analysis.

## I²C timing and corrections

One quantum is 1/120 µs. NXP UM10204 Table 11 specifies Standard-mode timing. The monitor measures setup from resolved SCL rise to SDA fall while SCL stays high on an active bus. It distinguishes initial START and STOP. The nominal run had 17 repeated STARTs and 16 completed transactions. The integrated stretch run had 99 ninth-clock holds, 16 repeated STARTs and 16 STOPs. All measured Sr intervals are retained under i2c_sr_setup_q in the JSON.

The separate sweep used rise delays 0, 5, 34, 60 and 120 q crossed with clock positions 1–9, each stretched by 161 q. A separate unstretched control used rise 5. Each trial queued A000, 5A00, 3300 and A100 hex. The upper bytes encode address 0x50 with the write bit, two data bytes and the same address with the read bit. It checked all ACKs, repeated START, AA with controller ACK, BB with final NACK and STOP. The 45-case column gives the minimum for each quantity across the sweep.

| Interval in quanta | Nominal | Integrated stretch | 45-case minimum | Required minimum |
|---|---:|---:|---:|---:|
| SCL low | 645 | 645 | 640 | 564 |
| SCL high | 595 | 594 | 565 | 480 |
| Data setup | 525 | 560 | 520 | 30 |
| Bus free | 715 | 715 | 640 | 564 |
| Repeated START setup | 675 | 675 | 645 | 564 |
| Rising-edge period | 1,240 | 1,239 | 1,239 | 1,200 |

Nominal periods averaged 1,248.115 q (10.401 µs), maximum 1,320. With stretch they averaged 1,265.889 q (10.549 µs), maximum 1,441. These include synchronization and modeled rise delay. The sweep's smallest setup and period margins were 81 and 39 quanta respectively.

## Queues, service margin and tails

All attempted FIFO accesses retired on their first eligible attempt during the integrated runs. Minimum spacing in core cycles was identical for attempts and commits. An exhausted or faulted lane with fewer than two accesses has no measured spacing for that direction. Each JSON case retains counts, first and last times, minima and misses separately.

| Lane | Nominal TX / RX occupancy | Minimum TX / RX spacing | Bound |
|---|---|---|---:|
| 0 UART TX | 2–4 / 0 | 5,208 / unused | 5,100 |
| 1 UART RX | 0 / 0–1 | unused / 5,176 | 5,100 |
| 2 SPI | 1–4 / 0–2 | 960 / 960 | 960 |
| 3 I²C | 2–4 / 0–1 | 5,620 / 5,640 | 5,340 |

With stretch, I²C minima increased to 5,700 and 5,720 cycles. With NACK or timeout, I²C TX ranged from 3 to 4 and RX remained empty. With a NOP every 24 slots, SPI TX reached zero between demands. The next PULL still succeeded. This is the narrowest observed margin and warrants a physical host timing test.

Nominal inventory at HALT follows. Accepted includes prefill. The end check verified every residual queue word and both partial SPI bit streams against the input vectors.

| Lane | TX accepted / pulled / left | RX pushed / returned / left | OSR / ISR decimal | PC |
|---|---|---|---|---:|
| 0 | 119 / 116 / 3 | 0 / 0 / 0 | 1 / 0 | 4 |
| 1 | 0 / 0 / 0 | 115 / 115 / 0 | 0 / 49152 | 4 |
| 2 | 628 / 627 / 1 | 626 / 624 / 2 | 26796 / 1 | 7 |
| 3 | 72 / 68 / 4 | 32 / 32 / 0 | 0 / 0 | 40 |

The nominal HALT interrupted a UART character, one SPI bit into the next word, and part of another I²C transaction. Both write bytes in transaction 17 had been ACKed. Only three read bits had arrived, so those bits did not count as a complete byte. HALT released the controller immediately without guaranteeing a STOP or a bus idle state. No fabricated STOP was counted. The two pending SPI words remained readable. All runs shifted out the last XFER and HALT replies, leaving zero unconsumed reports and a known idle NOP reply. Per-case trailing words, partial bits and recorded abort edges appear in full.json.

## Isolation and negative controls

The stretch, data-NACK and timeout runs preserved all **26,223** timed peer records each, with zero differences and no first divergent cycle. This comparison includes UART and SPI levels, peer OE and data, decoded UART and SPI streams and edge timestamps. Lane 2 shares bank B with lane 3. Lanes 0 and 1 use bank A. Global IRQ and the changed lane were intentionally outside the peer comparison. The NACK branch produced STOP and faulted at E12,483, PC 65. Stuck SCL timed out at E7,223, PC 14, with ERROR 0x2200 and no STOP. No early HALT was used. Reverse bank evaluation reproduced the full nominal output, PC and slot/tick/attempt/commit digest as well as peer records.

The separate-command design needs 125,000 commands/s for packed SPI alone against 111,111.11 available at 540 cycles, a deficit of 13,888.89 commands/s. The new XFER abstraction passed 360,000 slots at 570 cycles and an additional 10,000 slots with a NOP every 24. A separate fixed-period projection explored 398,460 unique states across six graphs, each with one successor. It used all first-demand phases and six rotations at each fixed gap. The explored state definition differs from the historical proof.

| Fixed gap | SPI states | UART states | I²C states |
|---:|---:|---:|---:|
| 540 | 31,560 | 81,540 | 83,700 |
| 570 | 32,460 | 83,520 | 85,680 |

Each negative test below produced a genuine SPI TX-empty demand in the abstract service model. These are deliberate changes to proof assumptions. They were never inserted into an integrated passing trace.

| Perturbation | First failing abstract cycle |
|---|---:|
| Five-frame credit delay, rotation 1 | 3,841 |
| TX depth two | 1,921 |
| 650-cycle slots | 64,321 |
| S U S I | 9,601 |
| Eight-bit SPI packing | 1,921 |
| Every third slot replaced by NOP | 4,801 |

For the five-frame case, SPI demand occurred at 1, 961, 1,921, 2,881 and 3,841. With UART first, the initial SPI service was at 1,140 and the delayed credit could not fund the fifth demand. These times match the prompt’s witness description. The archive itself was unavailable. The last events for every negative control are in full.json under controls.

## Artifacts and readiness

The archived runs include all CSV logs, firmware binaries, hex, listings, warning files and four VCDs. Core traces cover 8,192 cycles and fault windows retain 192 observations. An additional PyVCD parse confirmed 29 declared signals per file. CSV counts matched the corresponding JSON, the peer CSVs matched byte for byte across isolation cases, and the reverse and nominal management logs matched. PyVCD was used only for this independent format check. Rerunning the model requires no third-party packages.

**Recommendation.** Proceed to modular RTL development using the corrected model as the comparison reference. Keep integration sign-off open. Confirm the proposed register map, HALT and reset semantics, UART silence policy, safe target abort behavior and worst-case RP2350 service latency before freezing RTL. The Windows target has not been executed. Neither digital simulation nor the bounded proof establishes physical timing, analog behavior, exhaustive asynchronous safety or compatibility with unseen reference documents. No Verilog or RTL was produced.
