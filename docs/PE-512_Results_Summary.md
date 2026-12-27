# PE-512 V4.1 — Verification results summary

**Status — Python reference model complete. All corrected simulation checks passed.**

27 December 2026 UTC · Linux · Python 3.12.14 · Tested revision `1433ad65d61b4b22bb8d1fc344f42acd71f7865c`

The four-lane model ran UART transmit, UART receive, full-duplex SPI and I²C concurrently at a simulated 60 MHz. The host loaded and read back all 512 instruction words through the management pins. Independent wire decoders checked traffic against the test data. The model is ready to guide modular RTL development.

## Verification coverage

| Check | Measured result |
|---|---|
| Automated tests | 39 of 39 passed |
| Instruction decoding | All 65,536 encodings checked. All 24,416 legal words round-tripped |
| Concurrent tests | All eight scenarios passed, each exceeding 10 ms after RUN |
| Host service | Zero missed deadlines. Maximum observed gap was 570 cycles (9.5 µs) |
| Separate SPI loopback | All 4,096 words matched, with 65,536 rising and 65,536 falling edges |
| Fault isolation | Zero differences across 26,223 timed UART and SPI observations per I²C perturbation |
| Evaluation order | Reversing bank evaluation reproduced the nominal execution and output trace |

## Measured protocol performance

The nominal run lasted 601,020 core cycles (10.017 ms). Payload rates count complete data units over the measured interval. They exclude framing and addressing overhead.

| Interface | Wire timing | Nominal payload | Additional 30 ms run |
|---|---|---|---|
| UART | TX measured 115,190.83 baud against a 115,200 target | 115 bytes each way, 91.84 kbit/s per direction | 345 bytes each way |
| SPI | 1 Mbit/s per direction with continuous mode 0 | 626 duplex words, 999.90 kbit/s per direction | 1,875 duplex words |
| I²C | Minimum period 10.333 µs, mean 10.401 µs | 16 complete transactions, 27.15 kbit/s write and 25.56 kbit/s read | 50 complete transactions |

The longer run used seeded host gaps from 540 to 570 cycles. It recorded no missed deadlines or unexpected faults. The continuous SPI rate assumes a target that permits chip select to remain asserted.

## Changes measured against main at f1a6987

One quantum is 1/120 µs. Independent runs in separate worktrees reproduced the original defects and verified the corrections.

| Check | Before | After |
|---|---:|---:|
| Nominal repeated START setup, minimum allowed 564 q | 555 q | 675 q |
| Minimum setup across stretched cases | 525 q | 645 q |
| Minimum rising-edge period, minimum allowed 1,200 q | 1,199 q | 1,239 q |
| Stretched cases passing both limits | 0/45 | 45/45 |
| UART 0x55 after 1 ms of silence | Timeout, no word | One 0x5500 word |
| Completed I²C transactions in 30 ms | 51 | 50 |

The firmware adds timing margin without changing the dividers. The long run carried 26,656.52 bit/s of I²C data each way. The UART receiver now listens indefinitely by default. The bounded 320-attempt profile still times out as expected. I²C keeps its 64-attempt limit.

## Fault handling and timing margin

- I²C clock stretching preserved the required 10 µs minimum period after a firmware timing correction. A data NACK produced STOP and a lane-local fault. Stuck SCL produced a bounded timeout and released the controller pins without reporting STOP.
- Every concurrent FIFO request succeeded on its first eligible attempt. With one NOP every 24 host slots, SPI TX briefly reached zero between requests. The next PULL still succeeded. This is the tightest observed service margin.
- All pending host replies were checked. The nominal HALT left two received SPI words in the queue and interrupted active transfers. The detailed report accounts for the remaining data and partial words.

## Readiness and limits

**Recommendation — Proceed to modular RTL development with the verified model as the reference.** Confirm real RP2350 scheduling margin, UART idle timeout policy, and safe HALT behavior with intended targets. Physical timing, clock-domain crossings, electrical behavior, area and power remain unverified. No RTL was implemented.

The review handoff supplied corrections and a timing script. All reported measurements were regenerated. The earlier historical proof kit was outside this review. The publication commit contains reports and evidence only.

[Sweep results](results/sweep.csv) · [Full report](verification.md) · [Design decisions](decisions.md) · [Full results](results/full.json) · [Long run](results/long.json) · [Trace archive](results/traces.zip)
