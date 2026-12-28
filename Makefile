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
	@echo 'make setup | doctor | lint | sim | verify | check | check-fifo | check-fetch | check-decode | check-decode-mutations | quick | full'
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

FETCH_TOP := pe512_fetch_pair
FETCH_SOURCES := rtl/pe512_fetch_bank.sv verification/pe512_fetch_memory.sv verification/pe512_fetch_pair.sv
FETCH_ARGS := TOP=$(FETCH_TOP) SOURCES="$(FETCH_SOURCES)"
FETCH_TB := verification/tb_pe512_fetch_pair.sv
FETCH_BUILD := build/$(FETCH_TOP)

.PHONY: fetch-vectors check-fetch check-fetch-mutations
fetch-vectors:
	python verification/vectors/make_fetch_vectors.py
	python verification/vectors/fetch_rows.py

ifeq ($(TEST_MODULE),verification.check_fetch)
verify: fetch-vectors
endif

check-fetch-mutations:
	python verification/vectors/check_fetch_mutations.py

check-fetch:
	$(MAKE) lint TOP=pe512_fetch_bank SOURCES=rtl/pe512_fetch_bank.sv
	$(MAKE) lint $(FETCH_ARGS)
	$(VERILATOR) --lint-only -Wall --assert --timing --top-module tb_pe512_fetch_pair $(FETCH_SOURCES) $(FETCH_TB)
	mkdir -p $(FETCH_BUILD)
	rm -f $(FETCH_BUILD)/fetch.vcd $(FETCH_BUILD)/results.xml $(FETCH_BUILD)/cocotb/$(FETCH_TOP).fst
	rm -f build/phase22/observed.csv build/phase22/controls.csv build/phase22/coverage.json
	$(MAKE) sim $(FETCH_ARGS) TB_TOP=tb_pe512_fetch_pair TB=$(FETCH_TB) > $(FETCH_BUILD)/native.log 2>&1 || { cat $(FETCH_BUILD)/native.log; exit 1; }
	cat $(FETCH_BUILD)/native.log
	grep -qx 'PASS: native fetch pair' $(FETCH_BUILD)/native.log
	$(MAKE) verify $(FETCH_ARGS) TEST_MODULE=verification.check_fetch > $(FETCH_BUILD)/verify.log 2>&1 || { cat $(FETCH_BUILD)/verify.log; exit 1; }
	cat $(FETCH_BUILD)/verify.log
	grep -q 'PASS: fetch pair stress=10000 seed=512' $(FETCH_BUILD)/verify.log
	grep -Eq 'TESTS=1 +PASS=1 +FAIL=0 +SKIP=0' $(FETCH_BUILD)/verify.log
	test -s $(FETCH_BUILD)/fetch.vcd && test -s $(FETCH_BUILD)/cocotb/$(FETCH_TOP).fst
	test -s build/phase22/controls.csv && test -s build/phase22/coverage.json
	cmp build/phase22/fetch.csv build/phase22/observed.csv
	python -c 'import xml.etree.ElementTree as ET; case, = ET.parse("$(FETCH_BUILD)/results.xml").iter("testcase"); assert case.get("name") == "fetch_pair" and len(case) == 0'
	@echo "PASS: Phase 2.2 fetch checks"

DECODE_TOP := pe512_decode_fixture
DECODE_RTL := rtl/pe512_decode.sv rtl/pe512_execute_comb.sv
DECODE_SOURCES := $(DECODE_RTL) verification/pe512_decode_fixture.sv
DECODE_INTEGRATION := $(DECODE_SOURCES) rtl/pe512_fifo.sv rtl/pe512_fetch_bank.sv verification/pe512_fetch_memory.sv
DECODE_TB := verification/tb_pe512_decode.sv
DECODE_BUILD := build/$(DECODE_TOP)

.PHONY: check-decode check-decode-mutations
check-decode-mutations:
	python verification/vectors/check_decode_mutations.py

check-decode:
	$(MAKE) lint TOP=pe512_decode SOURCES=rtl/pe512_decode.sv
	$(MAKE) lint TOP=pe512_execute_comb SOURCES="$(DECODE_RTL)"
	$(MAKE) lint TOP=$(DECODE_TOP) SOURCES="$(DECODE_SOURCES)"
	$(VERILATOR) --lint-only -Wall --assert --timing --top-module tb_pe512_decode $(DECODE_INTEGRATION) $(DECODE_TB)
	mkdir -p $(DECODE_BUILD) build/phase23
	rm -f $(DECODE_BUILD)/decode.vcd $(DECODE_BUILD)/integration.fst $(DECODE_BUILD)/results.xml \
		$(DECODE_BUILD)/cocotb/$(DECODE_TOP).fst build/phase23/coverage.json
	python -m verification.vectors.decoder_cases > $(DECODE_BUILD)/reference.log
	cat $(DECODE_BUILD)/reference.log
	grep -qx 'digest 6d51e2b61be71e50b270d06ee154136ba17a974a5a5152e9bd8ae402716c4adf' $(DECODE_BUILD)/reference.log
	$(MAKE) sim TOP=$(DECODE_TOP) SOURCES="$(DECODE_INTEGRATION)" TB_TOP=tb_pe512_decode TB=$(DECODE_TB) \
		> $(DECODE_BUILD)/native.log 2>&1 || { cat $(DECODE_BUILD)/native.log; exit 1; }
	cat $(DECODE_BUILD)/native.log
	grep -qx 'PASS: FIFO boundaries and retries' $(DECODE_BUILD)/native.log
	grep -qx 'PASS: native decode integration' $(DECODE_BUILD)/native.log
	cd $(DECODE_BUILD) && timeout 60s vvp sim.vvp -fst +short_fst
	$(MAKE) verify TOP=$(DECODE_TOP) SOURCES="$(DECODE_SOURCES)" TEST_MODULE=verification.check_decode \
		> $(DECODE_BUILD)/verify.log 2>&1 || { cat $(DECODE_BUILD)/verify.log; exit 1; }
	cat $(DECODE_BUILD)/verify.log
	grep -q 'PASS: 91328 reference attempts' $(DECODE_BUILD)/verify.log
	grep -q 'PASS: decode directed=16 random=10000 seed=512' $(DECODE_BUILD)/verify.log
	grep -Eq 'TESTS=1 +PASS=1 +FAIL=0 +SKIP=0' $(DECODE_BUILD)/verify.log
	test -s $(DECODE_BUILD)/decode.vcd && test -s $(DECODE_BUILD)/integration.fst
	test -s $(DECODE_BUILD)/cocotb/$(DECODE_TOP).fst && test -s build/phase23/coverage.json
	python -c 'import xml.etree.ElementTree as ET; case, = ET.parse("$(DECODE_BUILD)/results.xml").iter("testcase"); assert case.get("classname") == "verification.check_decode" and case.get("name") == "decode" and len(case) == 0'
	@echo "PASS: Phase 2.3 decode checks"
