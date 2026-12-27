.DEFAULT_GOAL := help
export PATH := $(CURDIR)/.venv/bin:$(CURDIR)/.tools/usr/bin:$(PATH)
export PYTHONPATH := $(CURDIR):$(CURDIR)/verification/smoke:$(PYTHONPATH)
TOP ?= smoke_reg
SOURCES ?= verification/smoke/smoke_reg.sv
TB_TOP ?= smoke_tb
TB ?= verification/smoke/smoke_tb.sv
TEST_MODULE ?= check_register
OUT = build/$(TOP)
VERILATOR ?= verilator-cli

.PHONY: help setup doctor lint sim verify check quick full
help:
	@echo 'make setup | doctor | lint | sim | verify | check | quick | full'
	@echo 'See docs/systemverilog.md for custom DUTs and waveform locations.'

setup:
	bash tools/setup-sv.sh
	$(MAKE) doctor

doctor:
	@command -v iverilog >/dev/null && command -v vvp >/dev/null
	@python -c "import importlib.metadata as m; print('cocotb', m.version('cocotb'), 'Verilator package', m.version('verilator'))"
	@$(VERILATOR) --version
	@iverilog -V | sed -n '1p'
	@vvp -V 2>&1 | sed -n '1p'

lint:
	$(VERILATOR) --lint-only -Wall --assert --top-module $(TOP) $(SOURCES)

sim:
	mkdir -p $(OUT)
	iverilog -g2012 -Wall -s $(TB_TOP) -o $(OUT)/sim.vvp $(SOURCES) $(TB)
	cd $(OUT) && timeout 60s vvp sim.vvp

verify:
	mkdir -p $(OUT)
	VERILOG_SOURCES="$(abspath $(SOURCES))" $(MAKE) -B -f "$$(cocotb-config --makefiles)/Makefile.sim" SIM=icarus TOPLEVEL_LANG=verilog \
		COCOTB_TOPLEVEL=$(TOP) \
		COCOTB_TEST_MODULES=$(TEST_MODULE) SIM_BUILD=$(OUT)/cocotb \
		COCOTB_RESULTS_FILE=$(OUT)/results.xml WAVES=1 $(OUT)/results.xml

check: lint sim verify quick

quick:
	python -m pe512 quick

full:
	python -m pe512 full --out artifacts
