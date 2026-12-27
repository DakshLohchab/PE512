# PE-512 V4.1

A cycle-stepped Python model of a four-lane programmable protocol emulator. The processor executes the same instruction set on every lane. The supplied assembly runs UART TX, UART RX, a packed SPI controller and an open-drain I²C controller concurrently. It includes an external management master, pin-level targets and passive decoders.

[Verification report](docs/verification.md) · [Decisions and limitations](docs/decisions.md) · [Register map](docs/registers.md) · [Original specification](evidence/PE-512_Codex_Prompt.md)

## SystemVerilog workspace

Run `make setup` once and `make check` for Verilator lint, Icarus simulation, cocotb verification and the Python quick suite. [Development instructions](docs/systemverilog.md) cover dependencies, custom modules and waveforms. Production sources belong in [rtl/](rtl/). The default register test is a simulator fixture. Run `make check-fifo` to verify the [Phase 2.1 FIFO and XFER fixture](docs/phase-2-1.md).

## Timing review

The corrected firmware retains the 100 kHz Standard-mode target and the 60 MHz core. The wire monitor measures repeated START setup from resolved SCL rise to SDA fall. Normal UART RX waits indefinitely for a start bit. The assembler flags this intentional unbounded listener. The I²C watchdog remains at 64 attempts. HALT aborts active transfers immediately and leaves FIFO contents intact.

[Results summary](docs/PE-512_Results_Summary.md) · [Baseline measurements](docs/results/baseline.csv) · [Corrected measurements](docs/results/sweep.csv)

## Run from the repository root

Use Python 3.11 or later with assertions enabled. All runtime and test dependencies are in the standard library. On Windows, substitute `py -3.11` for `python` if necessary. Each command runs independently. The pe512 CLI enforces a wall-clock timeout. The standalone tools use bounded simulation windows.

| Goal | Command |
|---|---|
| Independent wire sweep, nominal plus 45 stretched cases | `python tools/sweep_review.py > sweep.csv` |
| Repeated START and delayed UART diagnostic | `python tools/reproduce.py` |
| Full validation | `python -m pe512 full --out artifacts` |
| Unit and short wire tests | `python -m pe512 quick` |
| One 10 ms run with variable host spacing | `python -m pe512 scenario --gap vary --out artifacts-vary` |
| Waveform around the stuck-clock timeout | `python -m pe512 scenario --variant timeout --wave 9000 --out artifacts-fault` |
| Longer run | `python -m pe512 scenario --ms 30 --gap vary --wave 0 --out artifacts-long` |

The full suite runs the 45-case regression internally. The standalone sweep also reconstructs timing from the wire log and emits CSV. The full suite includes a 512-word write and readback, eight concurrent experiments, finite SPI modes, an independent 4,096-word loopback, and abstract service checks. The short tests identify fixtures that inject internal state. The integrated experiments begin with a serial boot. Repeated cases copy its checked halted state before RUN. Reverse order and loopback use fresh serial boots.

## Architecture

Each bank must supply two independent instruction streams from one port. Alternating addresses give each lane one slot every two edges and one full edge for a synchronous read. The earlier lane's result selects its next address while the other lane is sampled. There is no shared execution unit across banks.

```text
RP2350 model    SCLK MOSI CS_n --> 2 stages + history --> management decoder
                MISO READY IRQ <-- response register  <-- grants and status
                                                      |          |
                                          halted load |          | live XFER
                              +-----------------------+          |
                              |                                  |
                 +------------+-------------+                    |
                 v                          v                    v
          bank A 256 x 16             bank B 256 x 16       4 TX + 4 RX
          even 0 / odd 1              even 2 / odd 3        private FIFOs
                 | tagged return            | tagged return      |
                 +--------------------------+--------------------+
                                            |
                       four PCs, dividers, X/Y, shifts, waits
                              |                     ^
                   owner and idle logic      two-stage inputs
                              |                     |
                      fixed pins and UIO <--> wires, pull-ups and targets
                                               |
                                   independent timed decoders
```

The example below uses lane 0 word 0 equal to JMP 37 and divider one. Bank B has the same cadence. A blocked lane retains its next address.

```text
core edge             E0        E1        E2        E3        E4
management            RUN
bank A sampled         -        0:0       1:0       0:37      1:next
execute                -         -        0:0       1:0       0:37
address prepared      0:0       1:0       0:37      1:next    0:next

host time q            0         16        31        46       ... 961  977  1080
CS_n                   fall     low       low       low          low  rise fall
SCLK                   low      rise      fall      rise         fall low  low
MOSI sample                       31                  30         ... bit 0 at 946
```

One quantum is 1/120 MHz. The core samples on even quanta. A 4 MHz half-cycle is 15 quanta. CS setup and hold are each 16 quanta, recovery at nominal speed is 103 quanta. Boot uses 60 quanta per half-cycle. Synchronizer latency shifts observed commits and preserves the spacing between equal-phase frames.

## Programming and observation

```python
from pe512 import Chip, assemble
from pe512.host import Bus
from pe512.spec import Cmd

program = assemble("loop: PIN TX HIGH [1]\nPIN TX LOW\nJMP loop")
chip = Chip(debug=True)
host = Bus(chip)
host.boot([program], {4: 1}, {})
host.issue(Cmd.RUN, d=1)
host.advance(host.q + 40)
host.issue(Cmd.HALT)
host.flush()
```

For an external driver call `chip.step(ui_in=4, uio_in=0, rst_n=True, ena=True)` once per rising edge. The returned `Pins(uo_out, uio_out, uio_oe)` is immutable. Supply resolved UIO inputs. Raw input bytes are sampled before the outputs change. With debugging enabled, copy `tuple(chip.events)` before the next step. Attempt and commit events include the lane, PC and word. Fault events include the lane and retained PC. The four bit masks `slot`, `tick`, `attempt` and `commit` are available on every edge. Only one driver should advance a chip. `Bus.advance(q)` advances to an absolute quantum and `Bus.drive(q, value)` schedules management pins before that sample.

Management SCLK, MOSI and active-low CS occupy ui_in bits 0–2. MISO, READY and IRQ occupy uo_out bits 0–2. Logical inputs 0–4 map to ui_in bits 3–7, outputs 5–9 to uo_out bits 3–7, and pins 10–17 to UIO bits 0–7. The firmware aliases RX, MISO, TX, SCLK, MOSI, CS, SDA, SCL denote 0, 1, 5, 6, 7, 8, 10, 11. The peripheral SPI and management SPI are independent.

Use `assemble(source)` with decimal, 0x or 0b integers, labels, # or semicolon comments and optional [0..15] additional ticks. Branch targets precede the test level. PIN uses LOW, HIGH or RELEASE. OUT and IN use RIGHT for direction zero and LEFT for one. `Program.save("image")` emits padded little-endian .bin, .hex and a source .lst. `disassemble(word)` returns canonical assembly. The original specification lists each instruction and command field. See [firmware](firmware) for complete examples. Regenerate the register table with `python -c "from pathlib import Path; from pe512.spec import register_doc; Path('docs/registers.md').write_text(register_doc())"`.

## Reading a run

Start with `summary.json`. Each case has change records in peers.csv, uio.csv and drive.csv, decoded data in uart.csv, spi.csv and i2c.csv, and synchronized request commits with prepared replies in host.csv. CSV times are absolute quanta or core cycles as indicated. Open nominal/core.vcd or timeout/core.vcd in GTKWave. Single-scenario folders use the variant name. VCD time starts at the first captured edge and is rounded down to integer ps from absolute offsets. Tags encode valid at bit 9, lane at 8:7 and PC at 6:0. Counts pack RX above TX in nibbles. Credit uses three bits per lane, low lane first.

The default full run retains 8,192 consecutive cycles for nominal and timeout, plus compact event windows for faults. A failed integrated case writes failure.csv and failure.vcd with up to 192 recent observations. Event windows omit inactive edges. Full timing comparisons use the original uncompressed observations. Logs retain changes and words in memory, so memory grows with traffic while the VCD writer streams changes to disk. Use a fresh output folder to avoid mixing records from different runs.
