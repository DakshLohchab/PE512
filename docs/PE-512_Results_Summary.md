# PE-512 V4.1 — Verification results summary

**Status — Python reference model complete. All recorded simulation checks passed.**

26 December 2026 UTC · Linux · Python 3.12.14 · Tested revision `72199d8`

The four-lane model ran UART transmit, UART receive, full-duplex SPI and I²C concurrently at a simulated 60 MHz. The host loaded and read back all 512 instruction words through the management pins. Independent wire decoders checked traffic against the test data. The model is ready for pre-RTL design review.

## Verification coverage

| Check | Measured result |
|---|---|
| Automated tests | 35 of 35 passed |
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
| I²C | Minimum period 10.000 µs, mean 10.105 µs | 17 complete transactions, 27.15 kbit/s each way | 51 complete transactions |

The longer run used seeded host gaps from 540 to 570 cycles. It recorded no missed deadlines or unexpected faults. The continuous SPI rate assumes a target that permits chip select to remain asserted.

## Fault handling and timing margin

- I²C clock stretching preserved the required 10 µs minimum period after a firmware timing correction. A data NACK produced STOP and a lane-local fault. Stuck SCL produced a bounded timeout and released the controller pins without reporting STOP.
- Every concurrent FIFO request succeeded on its first eligible attempt. With one NOP every 24 host slots, SPI TX briefly reached zero between requests. The next PULL still succeeded. This is the tightest observed service margin.
- All pending host replies were checked. The nominal HALT left two received SPI words in the queue and interrupted active transfers. The detailed report accounts for the remaining data and partial words.

## Readiness and limits

**Recommendation — Proceed to architecture review before freezing RTL.** Confirm real RP2350 scheduling margin, UART idle timeout policy, and safe HALT behavior with intended targets. Physical timing, clock-domain crossings, electrical behavior, area and power remain unverified. No RTL was implemented.

The original reference bundle was unavailable. Verification used the supplied fallback specification and newly implemented checks. The results do not establish equivalence to the missing historical proof kit.

[Full report](verification.md) · [Design decisions](decisions.md) · [Full results](results/full.json) · [Long run](results/long.json) · [Trace archive](results/traces.zip)
