# PE-512 V4.1 Phase 3 | Integrated verification from the pins

**Local engineering review · 30 December 2026 UTC**

The production controller passed the serial integration tests with the historical fixture's creation pulse. **A physical startup contract still needs approval.** Removing that pulse exposed an unknown first read and IRQ. Clearing KNOWN on reset or deselection fixed the startup tests in a verification wrapper and changes warm-read behavior. Production RTL, firmware, Python, the Makefile and all archived results are unchanged.

[Commands](results/phase-3/commands.md) · [Run ledger](results/phase-3/runs.csv) · [Queue contents](results/phase-3/queues.csv) · [Refill events](results/phase-3/leads.csv) · [Formal results](results/phase-3/formal/summary.json) · [Reproduction](../verification/phase3/README.md)

The [18 completed schedules](results/phase-3/totals.json) covered **9,313,498 running edges**, 46,154,864 total native edges including repeated boots and drain, and 36,005 physical frames. These counts exclude directed trials, the intentional abort and repeated verification passes. The [clean quick suite](results/phase-3/logs/quick.log) reproduced all [19 compared outputs](results/phase-3/logs/quick-compare.log) byte for byte. The [clean formal suite](results/phase-3/logs/formal-clean.log) reproduced its complete summary.

## Baseline and traceability

The clean checkout of `rtl/phase-2-8-controller` and the new local `rtl/phase-3-verification` branch point at `12ea7a77220a50a12e30779548031fb1a70ef57a`. The revision beginning `fcfe08a` in the Phase 2.8 summary identifies its parent. The [before state](results/phase-3/baseline/status-before), [environment](results/phase-3/baseline/environment.txt), [214 tracked SHA-256 hashes](results/phase-3/baseline/tracked.sha256) and [command ledger](results/phase-3/baseline/gates.tsv) record the provenance. Times in the ledger overlap.

Two clean source exports isolated the controller and earlier regressions. Both historical manifests passed, covering 109 inputs and 13 evidence files. The new controller run reproduced all 19 trace digests, **25,029,900 rising edges and 28,754 physical frames**. These totals include repeated boots. All 26 run files matched after decompression, including the 16,384-command address matrix. Both structural summaries and all 14 controller mutation signatures matched. The retention XML showed one pass, zero failures or skips, seed 280512 and 135,584 simulated ns. XML paths, elapsed times and simulator speed are machine-dependent.

All 1,253 observed CSV rows matched at SHA-256 `179f59554f80076b6d4c0d0fe9036403a3f6ec3858a06107541402a0f86d7cc4`. See [fresh measurements](results/phase-3/logs/baseline.log) and [rebuilt XML](results/phase-3/baseline/results.xml). The optional companion passed CRC, 38 file checksums and the pinned Git blob comparison. Its scripts ran separately after the baseline. Their [cross-check](results/phase-3/logs/compare.log) and [drain](results/phase-3/logs/drain.log) corroborate the maintained tests.

Earlier FIFO through management SPI regressions, structural checks and 44 previous mutations passed, including the 91,328 decoder attempts and 10,000 randomized cases. The [Python full run](results/phase-3/logs/full.log) passed 39 tests, eight experiments and 4,096 loopback words. The separate Python and RTL sweeps matched the historical 46-row CSV byte for byte. No gate in the [38-command ledger](results/phase-3/baseline/gates.tsv) returned a nonzero exit.

## Startup decision

The [four-state test](../verification/phase3/startup.sv) applied four reset edges and eight idle edges, checked READY and sampled the preceding reply. WA `1300A55A` shifted an acknowledgment of `03000000` on the following RA frame. A subsequent dummy frame returned `0400A55A`. RA keeps the one-edge deferred return. Both reset and disable canceled an interrupted frame and a pending read in the reference and candidate runs.

| Lifetime policy | First unread RA | Read after WA | After warm reset | After logical disable |
|---|---|---|---|---|
| Fixture creation pulse only | 71000000, IRQ | 0400A55A | 0500A55A | 0600A55A |
| Cold held low, fresh four-state instance | X100xxxx, IRQ X | Stopped at the intended failure | — | — |
| Verification candidate `!rst_n || !ena` | 71000000, IRQ | 0400A55A | 75000000 | 76000000 |

**First failure.** Without an initialization event, KNOWN stayed X. The unread comparison propagated unknown status, payload and IRQ into the first dummy frame. This is evidence of an unspecified source. It predicts no particular power-up bit pattern. See [log](results/phase-3/logs/startup-first.log) and the [negative](results/phase-3/waves/reset-1.vcd), [reference](results/phase-3/waves/reset-0.vcd) and [candidate](results/phase-3/waves/reset-2.vcd) waves.

LOAD is the current contiguous image length. KNOWN is the highest consecutive written extent of a memory lifetime. The 1,105-frame candidate run checked both banks and all four windows. A rewrite at zero shortened each LOAD to one, a gap at two was rejected, and offset 127 remained readable within the same lifetime. The first unwritten offset returned status 7 and zero. A LOAD-only rule would also hide the suffix immediately after the rewrite. Clearing KNOWN at the existing wrapper boundary is the smallest option to evaluate because it preserves the prefix logic, array contents, interface, memory latency and same-lifetime behavior.

[Two fresh Verilator instances](results/phase-3/power.json) used randomized metadata and word zero, respectively `C773B97E/FB52` and `C773B9F4/FBC8`. Each received reset before use, masked eight stale boundary reads, rejected incomplete RUN with PARTIAL, performed 512 new writes and readbacks, configured the chip, prefilled the FIFOs and ran 61,020 edges. The pre-RUN checks observed no unsolicited drive. HALT stops lanes and preserves queues. FLUSH discards selected queue pairs while halted. Reset cancels in-flight state. Reselection after power loss needs reset and a new image. The [competition description](https://blog.janestreet.com/protocol-emulator-asic-competition/) makes a retained logical disable an inadequate model of physical deselection.

## Independent observations

1. **Native comparison.** The unchanged controller, two synchronous banks, four lanes and eight queues received raw external pins. The host wrote and read all 512 words at 1 MHz, checked configuration and prefilled four words each on L0, L2 and L3. It switched to 4 MHz for RUN F, service, HALT and NOP. Each native run starts fresh. Copying a Python boot prefix only saves stimulus-generation time. The original 112-byte records include pre-edge actions, memory control and pulses, settled pins, counts, reply, KNOWN and 40 registers. A second RTL pass adds passive pre-PC, return tags, instructions and addresses plus settled delay and shifters. Invalid prime data is ignored. Ordered scoreboards check old occupancy, consumed OSR, pushed ISR and returned heads.
2. **Independent wires.** [The decoder](../verification/phase3/wires.py) imports only standard libraries. It reconstructs command and response from CS, SCLK, MOSI and MISO, checks tags, stream credits and byte/word order, samples UART centers and SPI edges and decodes resolved I²C transitions. An exact drive timeline covers boot through drain. One q is 8⅓ ns, with two q per rising core edge. A drive coincident with a core edge precedes its sample. The bus settles previous releases before sampling, then applies new outputs and target reactions. The host samples MISO at SCLK rise minus 3 q. The synchronized commit is `ceil(CS_rise_q / 2) + 2`. A 15 q half period alternates core alignments.
3. **Fresh and live targets.** For each completed schedule, fresh UART, SPI and I²C peers consumed the recorded RTL outputs. Regenerated inputs matched at every attached edge, including the HALT response. The q timeline preserves odd releases. Live targets and a host using sampled MISO separately matched all 2,647,314 pin records per run for seed 512 normal, NACK and timeout. Both fault runs then cleared errors, flushed queues, reconfigured and read back, refilled and restarted for 61,020 clean edges with 63 SPI words. [Live results](results/phase-3/live.json)

## Directed races and service

[Case 400 and priority evidence](results/phase-3/races.json) · [E502 waveform](results/phase-3/E502.vcd)

At E502, `D4C8BEEF` offered to full TX0. L0 pulled `1111` while the host write was denied. RX2 supplied `2201`. TX0 had three entries and one free credit. The next frame shifted `04482201`. The offer-only retry returned `05800000`. Simultaneous empty RX/PUSH returned no data and left the new word queued. Legacy commands reported FULL or EMPTY, matching old occupancy. No slot borrowing or duplicate read occurred.

In separate DIV 1, WAIT_MAX 270 trials, age was 269 before E540 and zero after. CLEAR left ERROR `0440`. HALT suppressed timeout and left zero. RCFG returned `0317010D` with age 269 and the new timeout set `0440`. All eight IRQ-source combinations matched. Malformed 31/33-bit frames, aliases, bad XFER fields and write gaps preserved unrelated registers, counts and validity. Illegal `F000` faulted L0, and disabled L1 retained its queued word.

The SUSSIS host indexes absolute slots despite 4-bit tag wraps. A report for slot n first informs n+3 after reserving offers at n+1 and n+2. The independent decoder checks TX and RX separately and consumes NOP reports. Fixed bank slots determine execution opportunities. Host service bounds determine how early data is available.

| 1 ms schedule | Service slots | First / maximum gap | Running edges | SPI partial bits |
|---|---:|---:|---:|---:|
| 540 | 112 | 540 / 540 | 61,020 | 9 |
| 570 | 106 | 570 / 570 | 60,960 | 8 |
| Seeded varying | 109 | 540 / 570 | 61,004 | 9 |
| 570, NOP at 0, 24, 48, 72, 96 | 106 | 570 / 570 | 60,960 | 8 |
| Margin, NOP at 12 | 106 | 540 / 570 | 60,813 | 6 |

The first 571 gap aborted at absolute edge 2,046,727. NOP spacing 23 was rejected and 24 accepted. The margin sequence used four gaps of 540, one of 543 and then 570. TX2 emptied at E7684, received data at E8403 and pulled at E8644. Its leads were 241, 631, 451, 841, 661 and 871 clocks. The five-NOP case yielded 424, 814, 634, 844, 934, 694, 904, 454, 844, 664, 874, 424, 814 and 634. The [ledger](results/phase-3/leads.csv) records every empty-to-refill-to-PULL sequence. Writes behind queued data are excluded. The 241-clock observation is specific to this stimulus.

## Isolation and long traffic

All four variants for a given seed used the same firmware, initial data, service gaps and UART phase 17 q. Additional seeds vary both payloads and gaps. The comparison spans E0 inclusive to HALT exclusive, with absolute edge numbers starting at one. It compares UI mask `18`, UO `78`, UIO data and OE `FC`, L0–L2 PC, delay, shifters, register state, fetch slots, active addresses, tag selection, commits, queue actions and lane pulses. Lane 3 data, its PC, global errors, IRQ and differing host replies are excluded. Independent native queue checks plus equal payload sequences and ordered residuals establish the item order for those three lanes.

| Seed | First gap | Slots | E0 | HALT exclusive | Running edges | Last native edge | SPI partial bits |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 512 | 540 | 1,082 | 2,046,156 | 2,646,811 | 600,655 | 2,647,314 | 11 |
| 2601 | 566 | 1,081 | 2,046,156 | 2,646,774 | 600,618 | 2,647,277 | 10 |
| 4096 | 561 | 1,081 | 2,046,156 | 2,646,897 | 600,741 | 2,647,400 | 12 |

At seed 512 all four variants shared the same 600,655-sample comparison digest `bd7f63a41323d801b59e0e4e532441097c0f31883e83d09d1c514c819fcbcedd`. Each run across all three seeds delivered 115 UART bytes in each direction and 625 complete SPI words. ERROR was `0000` for normal and stretch, `0200` at E12483 for data NACK and `2200` at E7223 for timeout. The errors remained local to L3. No unexpected FIFO block, late service, missed demand bound or unconsumed host report occurred.

### 30 ms, seed 512

The original **3,847,344-edge** native stream, including 4,314 physical frames, matched SHA-256 `a26757de0ae7fdb07e2155b8d30f7ea22cf393d3cc4cb133467eb8257c560503`. From RUN at 2,046,156 to HALT at 3,846,841 there were 1,800,685 edges and 3,245 SUSSIS slots. The wire decoder measured 345 UART bytes each way, 1,875 complete duplex SPI words, 11 additional sampled bits and 50 complete I²C transactions. A further I²C transaction had three sampled bits, `101`. L0 had started another byte. These in-flight units explain consumed words beyond the complete wire totals.

| Lane | TX accepted / pulled | Queued TX, hex | RX pushed / returned | Queued RX, hex |
|---|---:|---|---:|---|
| L0 UART TX | 349 / 346 | 00B0 00C0 004C | 0 / 0 | — |
| L1 UART RX | 0 / 0 | — | 345 / 345 | — |
| L2 SPI | 1,877 / 1,876 | E048 | 1,875 / 1,874 | 95B8 |
| L3 I²C | 204 / 201 | 2100 6F00 A100 | 100 / 100 | — |

The [independent capture](results/phase-3/long-wires.json) decoded SPI MISO bits 29,985–30,000 one-based as `95B8`. Keeping the original prefix fixed, the extra [three frames](results/phase-3/drain.vcd) gave the following results. The second RX request found EMPTY. Only the first request consumed a word.

| Absolute commit | MOSI | Previous MISO |
|---:|---|---|
| 3,847,844 | 6B020000 | 00000000 |
| 3,848,345 | 6C020000 | 0B0295B8 |
| 3,848,847 | 00000000 | 5C020000 |

The extended 3,848,848-edge hash is `21ba195f8d2b2fb4f2a4ebced8a021fb64c56c02296a529329e77de4c5c8b880`. The first 1,874 words reached the host before HALT. Counting the partial 11 bits as another word would overstate delivery.

## Protocol timing

* [UART](results/phase-3/uart.json) used 115200 8N1 with independent start, eight data-center and stop samples. Back-to-back `00 FF 55 AA` passed at offsets 0, 1, 2, 17, 32, 33, 64 and 65 q. After 1 ms idle the listener returned `5500`. Its zero WAIT_MAX permits unbounded idle. A 260 q false start ended before validation, leaving only `A500` from the following real byte. A low stop produced lane fault `0080` with no push. Firmware checks a start sample and stop level. The test supplies no evidence of analog filtering, metastability tolerance or general baud-mismatch limits. Long-run TX measured 115,190.83 baud.
* [SPI](results/phase-3/finite.json) continuous mode 0 kept CS active, with 30 clocks per half period and 960 per 16 bits. Finite modes 0–3 all sent `4231` and received `B38A`. CPOL set the inactive level. CPHA 0 sampled the leading edge, CPHA 1 the trailing edge. For phases 0 and 1, select setup/release measured 60/20 and 20/60 q respectively. MISO launched at selection or the opposite edge. The OUT instruction updated MOSI 20 or 4 q into the launch interval, giving 40 or 56 q of setup.
* [I²C](results/phase-3/sweep.csv) passed the 5 q nominal case and every combination of 0, 5, 34, 60 and 120 q rise with 161 q stretch at positions 1–9. Nominal low/high, data setup, period, free time and repeated START setup were 645/595, 525, 1240, 715 and 675 q. The stretched minima for period and repeated START setup were 1,239 and 645 q. A core-only capture rounds 675 q to 338 intervals. Moving only the repeated START in a full-resolution trace rejected 563 q and accepted 564 q. The 564 q point is synthetic. At SCL rises the controller released SDA for target ACK and read data, drove the first read ACK low and released for the final NACK. Open drain never actively drove high. [Address and data NACK](results/phase-3/i2c.json) ended in STOP and `0200`. Stuck SCL produced `2200` with OE zero and no STOP. Recovery uses a newly responsive target.

## Sensitivity and proof boundaries

[Copied-trace controls](results/phase-3/negatives.json) store the changed field and 32 preceding and following original edges. Edge numbers below refer to the affected request or sampled pin. Frame indices start at zero.

| Change | First detected symptom |
|---|---|
| Flip UO5 at edge 2,046,186 | MOSI mismatch at SPI sample 1 |
| Hold UI4 at edge 2,046,217 | Regenerated peer input 24, captured 8 |
| Copy MISO frame 1067 into 1068 | Request 1067 received the previous tag |
| Copy frame 1078 credit into 1084 | Request at edge 2,055,336 reported 0 free instead of 1 |
| Permit a full write during read | Both grants at level 4, first failure at SAT step 9 |
| Let a timeout disable both lanes | Timeout at step 9, peer progress diverged at 10 |

The [FIFO harness](../verification/phase3/queue.sv) uses an independent shift queue and old occupancy, arbitrary 16-bit input, independent requests, mandatory initial reset and arbitrary later reset and flush. Production SAT passed 9 and 10 steps. A derived copy exposes pointers and physical cells only for strengthening. The pointer relation and each live rotated cell equaling the logical prefix enabled one-step temporal induction for legal count, next count, full/empty, grants and nonempty head order. This is an unbounded safety result for that FIFO model. It gives no eventual service guarantee without a servicing reader. A [single cover](results/phase-3/formal/wrap.vcd) reached empty, full, pointer wrap and simultaneous accepted read/write. [The full-write mutant](results/phase-3/formal/full-write.vcd) failed for the specified grants.

The [pair harness](../verification/phase3/relation.sv) resets on the first step and RUNs on the second. The even program loops through JMP 2, pin 5 high and JMP 0 on synchronous ROM. Odd WAIT polarity differs between copies, with common arbitrary input, DIV 1, odd WAIT_MAX 3 and disjoint ownership. Host service is idle in both copies and the program needs no FIFO service. SAT compared even selection, addresses, return tag, PC, commits, pin updates and progress for 16 steps. A [witness](results/phase-3/formal/timeout.vcd) shows the odd timeout at 9, a subsequent even pin event at 12 and taken jump at 16. [Shared stall](results/phase-3/formal/shared-stall.vcd) broke the comparison one step after timeout. This result is bounded to these programs and controls. Arbitrary firmware, active host service and unbounded pair noninterference remain open.

### Investigation and limitations

* Verilator initially rejected unused passive wires. Exporting commit and RAM controls resolved the warnings. The initial finite-SPI checker assumed MOSI was already stable at the launch edge. Inspecting the OUT timing led to explicit instruction-relative checks of the old and new levels. Four modes then passed. The [initial logs](results/phase-3/logs/protocol1.log) are kept for diagnosis.
* A separate plain FIFO SAT attempt at depth 14 hit the external 350-second process limit and is **inconclusive**. See [attempt](results/phase-3/logs/attempt14.log) and [exception](results/phase-3/logs/formal1.log). The maintained extension at 10 steps and the strengthened induction both passed. The first untapped FIFO harness referenced a cover-only pointer without a driver. Guarding the unused cover logic removed this warning. Tool errors and timeouts counted as zero fault detections.
* The verification uses digital clocks and idealized peripheral models. The four-state startup harness uses a functional clock and conservative serial spacing. Nominal frequency tests use the 120 MHz integer timeline. Debug evidence is bounded to short VCDs and compressed per-edge data. There was no physical macro, place and route or board experiment.

## Decisions

1. **Baseline integration passes** within the historical creation-pulse model. All integrated traffic was booted serially.
2. **Candidate startup passes in verification.** Evaluate reset/deselect invalidation first. It needs no chip pin and keeps same-lifetime suffix reads.
3. **The contract remains open.** Approve the changed warm and disable read semantics before adopting the candidate. Confirm after-selection reset, clock availability and the SRAM power-domain specification. Retention would need a reliable cold source and guaranteed metadata/data co-retention.
4. **Hold mapped synthesis sign-off.** The controller measured 1,391 state bits, 7,958 generic combinational cells and a longest observed fixed-output D path of 46 generic levels. KNOWN adds 32 state bits. These are structural results. They establish neither mapped area nor 60 MHz closure. Select the wrapper and SRAM macro, constrain clocks and I/O, check power/reset sequencing and measure RP2350 service jitter before claiming physical readiness.
