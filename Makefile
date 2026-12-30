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
	@echo 'make setup | doctor | lint | sim | verify | check | check-fifo | check-fetch | check-decode | check-decode-mutations | check-lane | check-lane-mutations | check-lane-synth | check-pair | check-pair-mutations | check-pair-synth | check-core | check-core-mutations | check-core-synth | check-spi | check-spi-mutations | check-spi-synth | check-controller | check-controller-mutations | check-controller-synth | quick | full'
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

LANE_BUILD := build/pe512_lane
LANE_RTL := $(DECODE_RTL) rtl/pe512_lane.sv
LANE_IO := $(LANE_RTL) rtl/pe512_fifo.sv rtl/pe512_fetch_bank.sv verification/pe512_fetch_memory.sv
LANE_ARGS := TOP=pe512_lane SOURCES="$(LANE_RTL)"
YOSYS ?= $(if $(wildcard .tools/yosys-env/bin/yowasp-yosys),.tools/yosys-env/bin/yowasp-yosys,yosys)

.PHONY: lane-vectors check-lane check-lane-mutations check-lane-synth
lane-vectors:
	python verification/vectors/lane_rows.py

ifeq ($(TEST_MODULE),verification.check_lane)
verify: lane-vectors
endif

check-lane-mutations:
	python verification/vectors/check_lane_mutations.py

check-lane-synth:
	mkdir -p build/phase24/synth
	rm -f build/phase24/synth/lane.json build/phase24/synth/summary.json
	$(YOSYS) -s verification/lane_synth.ys > build/phase24/synth/yosys.log 2>&1 || { tail -40 build/phase24/synth/yosys.log; exit 1; }
	python verification/check_lane_synth.py

check-lane:
	$(MAKE) lint $(LANE_ARGS)
	$(VERILATOR) --lint-only --timing -Wall --assert --top-module tb_pe512_lane $(LANE_RTL) verification/tb_pe512_lane.sv
	$(VERILATOR) --lint-only --timing -Wall --assert --top-module tb_pe512_lane_io $(LANE_IO) verification/tb_pe512_lane_io.sv
	mkdir -p $(LANE_BUILD)
	rm -f $(LANE_BUILD)/lane.vcd $(LANE_BUILD)/lane_io.vcd $(LANE_BUILD)/results.xml \
		$(LANE_BUILD)/cocotb/pe512_lane.fst $(LANE_BUILD)/observed.csv $(LANE_BUILD)/coverage.json $(LANE_BUILD)/first_failure.json
	$(MAKE) sim $(LANE_ARGS) TB_TOP=tb_pe512_lane TB=verification/tb_pe512_lane.sv \
		> $(LANE_BUILD)/control.log 2>&1 || { cat $(LANE_BUILD)/control.log; exit 1; }
	cat $(LANE_BUILD)/control.log
	grep -qx 'PASS: lane control priority and X suppression' $(LANE_BUILD)/control.log
	cd $(LANE_BUILD) && timeout 60s vvp sim.vvp +long_wait > waits.log
	cat $(LANE_BUILD)/waits.log
	grep -qx 'PASS: WAIT boundaries' $(LANE_BUILD)/waits.log
	$(MAKE) sim TOP=pe512_lane SOURCES="$(LANE_IO)" TB_TOP=tb_pe512_lane_io TB=verification/tb_pe512_lane_io.sv \
		> $(LANE_BUILD)/io.log 2>&1 || { cat $(LANE_BUILD)/io.log; exit 1; }
	cat $(LANE_BUILD)/io.log
	grep -qx 'PASS: live fetch and FIFO collisions' $(LANE_BUILD)/io.log
	$(MAKE) verify $(LANE_ARGS) TEST_MODULE=verification.check_lane \
		> $(LANE_BUILD)/verify.log 2>&1 || { cat $(LANE_BUILD)/verify.log; exit 1; }
	cat $(LANE_BUILD)/verify.log
	grep -q 'PASS: 20 cases 1328 lane edges' $(LANE_BUILD)/verify.log
	grep -q 'PASS: random edges=10240 seed=512' $(LANE_BUILD)/verify.log
	grep -Eq 'TESTS=1 +PASS=1 +FAIL=0 +SKIP=0' $(LANE_BUILD)/verify.log
	test -s $(LANE_BUILD)/lane.vcd && test -s $(LANE_BUILD)/lane_io.vcd && test -s $(LANE_BUILD)/cocotb/pe512_lane.fst
	test -s $(LANE_BUILD)/coverage.json && test "$$(wc -l < $(LANE_BUILD)/observed.csv)" -eq 14741
	python -c 'import xml.etree.ElementTree as ET; case, = ET.parse("$(LANE_BUILD)/results.xml").iter("testcase"); assert case.get("classname") == "verification.check_lane" and case.get("name") == "lane" and len(case) == 0'
	@echo "PASS: Phase 2.4 lane checks"

.PHONY: check-pair check-pair-mutations check-pair-synth
check-pair:
	VERILATOR="$(VERILATOR)" python verification/run_pair.py clean

check-pair-mutations:
	python verification/run_pair.py mutations

check-pair-synth:
	python verification/check_pair_synth.py "$(YOSYS)"

.PHONY: check-core check-core-mutations check-core-synth
check-core:
	VERILATOR="$(VERILATOR)" python verification/run_core.py clean

check-core-mutations:
	python verification/run_core.py mutations

check-core-synth:
	python verification/check_core_synth.py "$(YOSYS)"

SPI_BUILD := build/phase27
SPI_TOP := pe512_mgmt_spi
SPI_RTL := rtl/$(SPI_TOP).sv
SPI_TEST := $(SPI_BUILD)/transport

.PHONY: check-spi check-spi-mutations check-spi-synth
check-spi:
	$(MAKE) lint TOP=pe512_managed_core SOURCES="$(wildcard rtl/*.sv)"
	$(MAKE) lint TOP=pe512_spi_fixture SOURCES="$(wildcard rtl/*.sv) verification/pe512_fetch_memory.sv verification/pe512_spi_fixture.sv"
	rm -rf $(SPI_TEST)
	$(MAKE) sim TOP=$(SPI_TOP) SOURCES=$(SPI_RTL) TB_TOP=tb_$(SPI_TOP) TB=verification/tb_$(SPI_TOP).sv OUT=$(SPI_TEST)
	$(MAKE) sim TOP=pe512_xfer SOURCES="rtl/pe512_fifo.sv rtl/pe512_xfer.sv" TB_TOP=tb_pe512_xfer TB=verification/tb_pe512_xfer.sv OUT=$(SPI_TEST)/table
	COCOTB_RANDOM_SEED=270512 $(MAKE) verify TOP=$(SPI_TOP) SOURCES=$(SPI_RTL) OUT=$(SPI_TEST) TEST_MODULE=verification.check_spi
	test -s $(SPI_TEST)/transport.vcd && test -s $(SPI_TEST)/cocotb/$(SPI_TOP).fst
	python -c 'import xml.etree.ElementTree as ET; case, = ET.parse("$(SPI_TEST)/results.xml").iter("testcase"); assert __debug__ and case.get("name") == "transport" and len(case) == 0'
	python -u verification/run_spi.py integration
	python verification/audit_spi.py
	python -m unittest -v tests.test_regressions.Regression.test_explicit_epoch

check-spi-mutations:
	python -u verification/run_spi.py mutations

check-spi-synth:
	python verification/check_spi_synth.py "$(YOSYS)"

CTRL := build/phase28
CTRL_RTL := $(wildcard rtl/*.sv)
CTRL_SIM := $(CTRL_RTL) verification/pe512_fetch_memory.sv verification/controller_fixture.sv
.PHONY: check-controller check-controller-mutations check-controller-synth
check-controller:
	python -c 'import sys; sys.exit(not __debug__)'
	rm -rf $(CTRL)/run $(CTRL)/native $(CTRL)/checks $(CTRL)/model
	mkdir -p $(CTRL)/checks
	python verification/vectors/controller_cases.py $(CTRL)/model
	echo "179f59554f80076b6d4c0d0fe9036403a3f6ec3858a06107541402a0f86d7cc4  $(CTRL)/model/controller.csv" | sha256sum -c -
	$(MAKE) lint TOP=pe512_controller SOURCES="$(CTRL_RTL)"
	$(MAKE) lint TOP=controller_fixture SOURCES="$(CTRL_SIM)"
	iverilog -g2012 -Wall -s tb_controller -o $(CTRL)/checks/stub rtl/pe512_mgmt_spi.sv verification/controller_stub.sv verification/tb_controller.sv
	cd $(CTRL)/checks && { timeout 30 vvp stub >stub.log 2>&1; test $$? = 1; } && grep -F 'cmd=72000001 expected irq=1 got uo=02' stub.log && mv boot.vcd stub.vcd
	$(MAKE) sim TB_TOP=tb_controller SOURCES="$(CTRL_SIM)" TB=verification/tb_controller.sv OUT=$(CTRL)/checks
	COCOTB_RANDOM_SEED=280512 $(MAKE) verify TOP=controller_fixture SOURCES="$(CTRL_SIM)" TEST_MODULE=verification.check_controller OUT=$(CTRL)/checks
	test -s $(CTRL)/checks/boot.vcd && test -s $(CTRL)/checks/cocotb/controller_fixture.fst
	python -c 'import xml.etree.ElementTree as ET; t,=ET.parse("$(CTRL)/checks/results.xml").iter("testcase"); assert t.get("name")=="retention" and not len(t)'
	$(VERILATOR) --cc --exe --build -j 2 --assert -Wall --top-module controller_fixture --Mdir $(CTRL)/native $(CTRL_SIM) $(abspath verification/controller.cpp)
	python -u verification/controller_trace.py
	cmp $(CTRL)/model/controller.csv $(CTRL)/run/observed.csv
	python -u verification/controller_sweep.py
	python -u verification/controller_boundaries.py
	python -u verification/controller_service.py
	@echo "PASS controller"

check-controller-mutations:
	python -u verification/controller_mutations.py

check-controller-synth:
	python -u verification/controller_synth.py "$(YOSYS)"
