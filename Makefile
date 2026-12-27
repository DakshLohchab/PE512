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
	@echo 'make setup | doctor | lint | sim | verify | check | check-fifo | quick | full'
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

FIFO_TOP := pe512_fifo_xfer
FIFO_SOURCES := rtl/pe512_fifo.sv verification/pe512_fifo_xfer.sv
FIFO_ARGS := TOP=$(FIFO_TOP) SOURCES="$(FIFO_SOURCES)"
FIFO_BUILD := build/$(FIFO_TOP)

.PHONY: fifo-vectors check-fifo
fifo-vectors:
	python verification/vectors/prepare.py

ifeq ($(TEST_MODULE),verification.check_fifo_xfer)
verify: fifo-vectors
endif

check-fifo:
	$(MAKE) lint TOP=pe512_fifo SOURCES="rtl/pe512_fifo.sv"
	$(MAKE) lint $(FIFO_ARGS)
	mkdir -p $(FIFO_BUILD)
	rm -f $(FIFO_BUILD)/fifo_xfer.vcd $(FIFO_BUILD)/results.xml $(FIFO_BUILD)/cocotb/$(FIFO_TOP).fst
	$(MAKE) sim $(FIFO_ARGS) TB_TOP=tb_pe512_fifo_xfer TB=verification/tb_pe512_fifo_xfer.sv > $(FIFO_BUILD)/native.log 2>&1 || { cat $(FIFO_BUILD)/native.log; exit 1; }
	cat $(FIFO_BUILD)/native.log
	grep -q '^PASS: native FIFO XFER cycles=14' $(FIFO_BUILD)/native.log
	$(MAKE) verify $(FIFO_ARGS) TEST_MODULE=verification.check_fifo_xfer > $(FIFO_BUILD)/verify.log 2>&1 || { cat $(FIFO_BUILD)/verify.log; exit 1; }
	cat $(FIFO_BUILD)/verify.log
	grep -q 'PASS: FIFO XFER cases=400 directed=pass stress=10000 seed=512' $(FIFO_BUILD)/verify.log
	grep -Eq 'TESTS=1 +PASS=1 +FAIL=0 +SKIP=0' $(FIFO_BUILD)/verify.log
	test -s $(FIFO_BUILD)/fifo_xfer.vcd && test -s $(FIFO_BUILD)/cocotb/$(FIFO_TOP).fst
	python -c 'import xml.etree.ElementTree as ET; case, = ET.parse("$(FIFO_BUILD)/results.xml").iter("testcase"); assert case.get("name") == "fifo_xfer" and len(case) == 0'
	@echo "PASS: Phase 2.1 FIFO checks"
