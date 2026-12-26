# PE-512 V4.1 verification report

**26 December 2026 UTC · Linux · CPython 3.12.14 · Python model only**

**Result.** The clean-copy regression passed all 35 tests and eight concurrent experiments. The independent 30 ms run also passed. Every principal experiment exceeded 600,000 running core edges. No host deadline or FIFO demand bound was missed. The intended I²C failures remained local. The model is suitable as an executable baseline for design review. Before an RTL freeze, review the interface choices, real host scheduling margin and interrupted-transfer behavior described below.

[Full measurements](results/full.json) · [Long run](results/long.json) · [Full console log](results/final.log) · [Long console log](results/long-final.log) · [Waveforms, traces and images](results/traces.zip) · [Architecture decisions](decisions.md)

## Reproduction and scope

The final run used a fresh Git index export, new output folders and the same Python source and firmware as the project. No proof kit or old fixture was imported. The two commands ran as separate processes, with some overlap in wall time. Durations include test and logging overhead.

| Command from repository root | Wall time | Result |
|---|---:|---|
| `python -m pe512 full --out artifacts` | 67.574 s | Pass |
| `python -m pe512 scenario --ms 30 --gap vary --wave 0 --out artifacts-long` | 15.440 s | Pass |

Traffic and variable service gaps use independent generators seeded with 512. UART phase offsets in the full cases were 17 quanta for nominal and isolation, 0 for fixed 570 and NOP, and 1 for varying gaps. Loopback uses seed 4096. Random interpreter comparisons use seeds 0–31. Simulated time is integer, independent of host execution speed.

The prompt was the only supplied reference. The reported historical 9,184 projected states, 11,950 transitions, 360,000 host frames and separate mode-0 loopback remain prior evidence only. No original architecture files or archived executable checks were available for inspection or rerun. The fresh measurements below use the fallback contract and explicitly defined projections.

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
| Nominal | 601,020 | 1,112 | 540 / 540 | 115 / 115 | 626 | 17 | 4.803 s |
| Maximum gap | 600,750 | 1,053 | 570 / 570 | 115 / 115 | 625 | 17 | 4.421 s |
| Seeded gaps | 600,655 | 1,082 | 540 / 570 | 115 / 115 | 625 | 17 | 4.201 s |
| Stretch | 601,020 | 1,112 | 540 / 540 | 115 / 115 | 626 | 16 | 4.286 s |
| Data NACK | 601,020 | 1,112 | 540 / 540 | 115 / 115 | 626 | 1 | 4.380 s |
| Stuck SCL | 601,020 | 1,112 | 540 / 540 | 115 / 115 | 626 | 0 | 6.700 s |
| Reversed evaluation | 601,020 | 1,112 | 540 / 540 | 115 / 115 | 626 | 17 | 4.701 s |
| 44 explicit NOPs | 600,750 | 1,053 | 570 / 570 | 115 / 115 | 625 | 17 | 4.588 s |
| Long, seeded | 1,800,685 | 3,245 | 540 / 570 | 345 / 345 | 1,875 | 51 | 13.239 s |

Application rates below count eight bits per complete UART character, 16 per complete SPI wire word, eight per ACKed I²C write data byte and eight per I²C receive PUSH. Headers, UART framing, incomplete SPI words and I²C addresses are excluded. Receive data can remain queued. These rates measure payload movement through the emulated interfaces, separate from delivery to host software.

| Scenario | UART TX and RX each, bit/s | SPI TX and RX each, bit/s | I²C write / read, bit/s |
|---|---:|---:|---:|
| Nominal and reverse | 91,843.87 | 999,900.17 | 27,153.84 / 27,153.84 |
| Maximum gap and NOP | 91,885.14 | 998,751.56 | 27,166.04 / 27,166.04 |
| Seeded gaps | 91,899.68 | 998,909.52 | 27,170.34 / 27,170.34 |
| Stretch | 91,843.87 | 999,900.17 | 27,153.84 / 27,153.84 |
| Data NACK and stuck SCL | 91,843.87 | 999,900.17 | 0 / 0 |
| Long, seeded | 91,965.00 | 999,619.59 | 27,722.78 / 27,189.65 |

UART TX measured **115,190.8328 baud** from start intervals of 10,416–10,420 quanta. The receiver’s external source ran at 115,200 baud. Received UART data occupy bits 15:8. The bad-stop test produced the lane-1 fault with zero RX pushes.

SPI clock spacing measured exactly 60 quanta per half-period, or 15 lane ticks. The selected target accepted continuous 1,000,000 bit/s in each direction, with 480 lane ticks per 16-bit word. The nominal trace had 20,033 clock transitions. The separate loopback compared 4,096 words in both directions and the returned host stream, with 65,536 rises and 65,536 falls. It used 7,334 service frames and 19.704 s wall time. The driver polled for 28,740 extra core cycles after the last falling edge to drain the result before HALT. The exhausted program then waited at PULL without producing extra clocks. This tail is outside the concurrent service guarantee. Targets requiring per-word CS gaps need separate rate analysis.

## I²C timing and corrections

One quantum is 1/120 µs. The normal workload completed 17 write/read transactions and began the next one. The stretch run applied 102 ninth-clock holds of 161 quanta. The seventeenth read had pushed its second byte at cutoff, before the final NACK and STOP.

| Measured interval | Nominal minimum | Stretch minimum | Required minimum |
|---|---:|---:|---:|
| SCL low | 5.375 µs | 5.375 µs | 4.7 µs |
| SCL high | 4.625 µs | 4.625 µs | 4.0 µs |
| Data setup | 4.375 µs | 4.667 µs | 0.25 µs |
| Bus free | 5.958 µs | 5.958 µs | 4.7 µs |
| Rising-edge period | 10.000 µs | 10.000 µs | 10.0 µs |

Nominal periods averaged 1,212.600 quanta (10.105 µs), maximum 1,320. With stretch they averaged 1,230.175 quanta (10.251 µs), maximum 1,401. These include modeled synchronization and rise delay. The first firmware revision yielded a 1,199-quantum minimum under stretch. The final revision adds a tick after clock nine and checks the minimum directly. [Decisions](decisions.md) records this reproducer, the corrected host SRAM read address and how the HALT cutoff is handled.

## Queues, service margin and tails

All attempted FIFO accesses retired on their first eligible attempt during the integrated runs. Minimum spacing in core cycles was identical for attempts and commits. An exhausted or faulted lane with fewer than two accesses has no measured spacing for that direction. Each JSON case retains counts, first and last times, minima and misses separately.

| Lane | Nominal TX / RX occupancy | Minimum TX / RX spacing | Bound |
|---|---|---|---:|
| 0 UART TX | 2–4 / 0 | 5,208 / unused | 5,100 |
| 1 UART RX | 0 / 0–1 | unused / 5,176 | 5,100 |
| 2 SPI | 1–4 / 0–2 | 960 / 960 | 960 |
| 3 I²C | 2–4 / 0–1 | 5,460 / 5,480 | 5,340 |

With stretch, I²C minima increased to 5,540 and 5,560 cycles. With NACK or timeout, I²C TX ranged from 3 to 4 and RX remained empty. With a NOP every 24 slots, SPI TX reached zero between demands. The next PULL still succeeded. This is the narrowest observed margin and warrants a physical host timing test.

Nominal inventory at HALT follows. Accepted includes prefill. The end check verified every residual queue word and both partial SPI bit streams against the input vectors.

| Lane | TX accepted / pulled / left | RX pushed / returned / left | OSR / ISR decimal | PC |
|---|---|---|---|---:|
| 0 | 119 / 116 / 3 | 0 / 0 / 0 | 1 / 0 | 4 |
| 1 | 0 / 0 / 0 | 115 / 115 / 0 | 0 / 49152 | 4 |
| 2 | 628 / 627 / 1 | 626 / 624 / 2 | 26796 / 1 | 7 |
| 3 | 73 / 70 / 3 | 34 / 34 / 0 | 7168 / 0 | 8 |

The nominal HALT interrupted a UART character, one SPI bit into the next word, and part of another I²C transaction. Physical UIO release occurred five quanta later. No fabricated STOP was counted. The two pending SPI words remained readable. All runs shifted out the last XFER and HALT replies, leaving zero unconsumed reports and a known idle NOP reply. Per-case trailing words, partial bits and recorded abort edges appear in full.json.

## Isolation and negative controls

The stretch, data-NACK and timeout runs preserved all **26,223** timed peer records each, with zero differences and no first divergent cycle. This comparison includes UART and SPI levels, peer OE and data, decoded UART and SPI streams and edge timestamps. Lane 2 shares bank B with lane 3. Lanes 0 and 1 use bank A. Global IRQ and the changed lane were intentionally outside the peer comparison. The NACK branch produced STOP and faulted at E12,163, PC 65. Stuck SCL timed out at E7,063, PC 14, with ERROR 0x2200 and no STOP. No early HALT was used. Reverse bank evaluation reproduced the full nominal output, PC and slot/tick/attempt/commit digest as well as peer records.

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

**Recommendation.** Use this model for a pre-RTL interface and timing review. Confirm the proposed register map, HALT and reset semantics, UART silence policy, safe target abort behavior and worst-case RP2350 service latency before freezing RTL. The Windows target has not been executed. Neither digital simulation nor the bounded proof establishes physical timing, analog behavior, exhaustive asynchronous safety or compatibility with unseen reference documents. No Verilog or RTL was produced.
