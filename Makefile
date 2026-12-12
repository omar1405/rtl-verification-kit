# rtl-verification-kit: lint, tests, figures and PPA report.
# Needs python3 (numpy, matplotlib, pytest), iverilog/vvp and verilator.
# `make test-verilator` also needs a C++ compiler; `make synth` needs yosys.
# The OSS CAD Suite has all the tools. On Windows use: make PY=python

PY   ?= python3
JOBS ?= 4

BFM  := hdl/clk_rst_gen.v hdl/stall_gen.v hdl/axis_source.v hdl/axis_sink.v \
        hdl/axis_protocol_checker.v hdl/mem_port_bfm.v hdl/watchdog.v
EX   := examples
VLINT := verilator --lint-only -Wall
# the BFMs and testbenches use delays, so they are linted with --timing
TBLINT := $(VLINT) --timing -Ihdl $(BFM)

.PHONY: all test quick pytest sim test-verilator lint lint-rtl lint-tb synth figures ppa-report clean
all: lint test

test: pytest sim     ## everything: package tests, then the full simulation regression

pytest:              ## tests of the Python package
	$(PY) -m pytest -q tests

sim:                 ## BFM self-tests, examples with planted bugs, template (Icarus)
	$(PY) scripts/run_tests.py --jobs $(JOBS) --junit build/junit.xml

quick:               ## a short subset of both
	$(PY) -m pytest -q tests -x -k "not every_width"
	$(PY) scripts/run_tests.py --quick --jobs $(JOBS)

test-verilator:      ## the tests that also run under Verilator (skipped without a C++ compiler)
	$(PY) scripts/run_tests.py --sim verilator --jobs $(JOBS)

lint: lint-rtl lint-tb

lint-rtl:            ## the synthesizable example designs, at their default and corner parameters
	$(VLINT) --top-module skid_buffer $(EX)/skid_buffer/skid_buffer.v
	$(VLINT) --top-module skid_buffer -GDW=1 $(EX)/skid_buffer/skid_buffer.v
	$(VLINT) --top-module skid_buffer_bug $(EX)/skid_buffer/skid_buffer_bug.v
	$(VLINT) --top-module pipe_adder $(EX)/pipe_adder/pipe_adder.v
	$(VLINT) --top-module pipe_adder -GW=2 $(EX)/pipe_adder/pipe_adder.v
	$(VLINT) --top-module pipe_adder -GW=3 $(EX)/pipe_adder/pipe_adder.v
	$(VLINT) --top-module pipe_adder_bug $(EX)/pipe_adder/pipe_adder_bug.v
	$(VLINT) --top-module ram_fifo $(EX)/ram_fifo/ram_fifo.v
	$(VLINT) --top-module ram_fifo -GDEPTH=2 -GDW=1 $(EX)/ram_fifo/ram_fifo.v
	$(VLINT) --top-module ram_fifo -GDEPTH=5 -GOUT_REG=1 $(EX)/ram_fifo/ram_fifo.v
	$(VLINT) --top-module ram_fifo -GDEPTH=1024 -GDW=32 -GOUT_REG=1 $(EX)/ram_fifo/ram_fifo.v
	$(VLINT) --top-module ram_fifo_bug -GDEPTH=5 $(EX)/ram_fifo/ram_fifo_bug.v
	$(VLINT) --top-module ram_fifo_bug -GDEPTH=5 -GOUT_REG=1 $(EX)/ram_fifo/ram_fifo_bug.v
	$(VLINT) --top-module my_block template/my_block.v

lint-tb:             ## the BFMs, through every testbench that uses them
	$(TBLINT) --top-module tb_loopback tb/tb_loopback.v
	$(TBLINT) --top-module tb_loopback -GDW=1 tb/tb_loopback.v
	$(TBLINT) --top-module tb_loopback -GDW=200 tb/tb_loopback.v
	$(TBLINT) --top-module tb_protocol_checker tb/bad_axis_driver.v tb/tb_protocol_checker.v
	$(TBLINT) --top-module tb_watchdog tb/tb_watchdog.v
	$(TBLINT) --top-module tb_mem_port_bfm tb/ref_ram.v tb/tb_mem_port_bfm.v
	$(TBLINT) --top-module tb_mem_port_bfm -GRD_LATENCY=2 -GAW=1 -GDW=1 tb/ref_ram.v tb/tb_mem_port_bfm.v
	$(TBLINT) --top-module tb_skid_buffer $(EX)/skid_buffer/skid_buffer.v $(EX)/skid_buffer/tb_skid_buffer.v
	$(TBLINT) --top-module tb_skid_buffer -DBUG=1 $(EX)/skid_buffer/skid_buffer_bug.v $(EX)/skid_buffer/tb_skid_buffer.v
	$(TBLINT) --top-module tb_pipe_adder $(EX)/pipe_adder/pipe_adder.v $(EX)/pipe_adder/tb_pipe_adder.v
	$(TBLINT) --top-module tb_pipe_adder -DBUG=1 $(EX)/pipe_adder/pipe_adder_bug.v $(EX)/pipe_adder/tb_pipe_adder.v
	$(TBLINT) --top-module tb_ram_fifo $(EX)/ram_fifo/ram_fifo.v $(EX)/ram_fifo/tb_ram_fifo.v
	$(TBLINT) --top-module tb_ram_fifo -DBUG=1 $(EX)/ram_fifo/ram_fifo_bug.v $(EX)/ram_fifo/tb_ram_fifo.v
	$(TBLINT) --top-module tb_my_block template/my_block.v template/tb_my_block.v

synth:               ## Yosys synth_xilinx sanity check of every PPA configuration
	$(PY) scripts/check_ppa_configs.py --yosys

figures:             ## docs/img/*.png and *.svg (runs simulations for the waveform)
	$(PY) scripts/make_figures.py

ppa-report:          ## README table and docs/img/ppa.png from ppa/results/*.csv
	$(PY) scripts/ppa_report.py

clean:
	rm -rf build template/build
