# SystemVerilog development

Run from the repository root on Linux x86-64. The tested host is Debian 13 with Python 3.12. Use a checkout path without spaces. On Windows use a Linux checkout in WSL2. The initial installation needs Internet access, Python 3.11 or 3.12 with venv and pip, GNU Make, Perl, g++, curl, dpkg-deb and GNU coreutils.

```sh
make setup
make check
```

Setup creates a local .venv for the pinned Verilator wheel and cocotb. It uses Icarus Verilog on PATH if available (use version 12 or newer). Otherwise it verifies the SHA-256 of the Debian 12.0-2+b1 Icarus package and extracts it under .tools without root access. The Makefile sets PATH for the tools. The Verilator wheel may print UNKNOWN.REV, so make doctor also reports the installed package version. No installation is needed for the original Python-only regression commands.

| Command | Default check |
|---|---|
| `make doctor` | Show tool versions |
| `make lint` | Verilator lint with warnings and assertions enabled |
| `make sim` | Icarus SystemVerilog 2012 compilation and self-checking SV testbench |
| `make verify` | cocotb via Icarus VPI, including the Python reference import |
| `make check` | All three HDL checks and the quick Python tests |
| `make check-fifo` | [Phase 2.1](phase-2-1.md) FIFO and TX0/RX2 fixture lint, native simulation, vector generation, replay and stress |
| `make full` | Full Python model suite including integrated pin simulation |

The smoke fixture in verification/smoke exercises an enabled register. The SV test checks synchronous reset, capture and hold. The Python test runs 256 rising edges with seed 512, using the model's reset output as initial stimulus. This checks simulator integration only. No PE-512 design equivalence, synthesis or timing result is implied. Icarus supports a subset of SystemVerilog. Use immediate assertions or Python checks for portable simulation. Full SVA and UVM support is outside this setup.

## Adding a design

Keep production sources in rtl/ and test code in verification/. After adding a module, its SV testbench and a Python test with the indicated names, run for example

```sh
make lint TOP=fifo SOURCES="rtl/fifo.sv"
make sim TOP=fifo SOURCES="rtl/fifo.sv" TB_TOP=fifo_tb TB=verification/fifo_tb.sv
make verify TOP=fifo SOURCES="rtl/fifo.sv" TEST_MODULE=verification.check_fifo
```

For multiple files, supply a quoted space-separated list in dependency order. TOP is the DUT module, TB_TOP is the SV testbench module and TEST_MODULE is an importable Python module. The cocotb test drives the DUT directly. The defaults stay on the fixture until explicitly changed. When the top-level chip exists, drive identical inputs into the DUT and Chip.step and compare the three output bytes after the rising edge settles. Include output enables and retain the first divergent cycle.

## Waveforms

The native test runs in build/$(TOP)/. Use a relative dump filename in custom testbenches. The default native trace is build/smoke_reg/smoke.vcd. The cocotb run writes build/smoke_reg/cocotb/smoke_reg.fst and build/smoke_reg/results.xml. Generated products stay out of Git. Open either trace with GTKWave on a desktop with the viewer installed.

```sh
gtkwave build/smoke_reg/smoke.vcd
gtkwave build/smoke_reg/cocotb/smoke_reg.fst
```
