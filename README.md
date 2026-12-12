# RTL verification kit

[![ci](https://github.com/omar1405/rtl-verification-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/omar1405/rtl-verification-kit/actions/workflows/ci.yml) ![Verilog-2005](https://img.shields.io/badge/Verilog-2005-blue) ![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

A small kit for testing streaming RTL against a Python golden model, using only Icarus Verilog or Verilator and the Python standard library. It has bus-functional models with seeded random stalls, a protocol checker, a test runner, and three worked examples with planted bugs that the kit must catch.

![Random stalls on both sides of a link](docs/img/stalls.png)

Most handshake bugs only show when the two sides of a link stall at different times. The kit makes that the default: every test runs under a matrix of stall patterns, and each pattern is reproducible from its seed.

## Features

- **AXI4-Stream source and sink.** They read stimulus and expected data from hex files, stall at random from a seed, compare every beat, and record the clock of each transfer.
- **Protocol checker.** A passive monitor that reports a dropped `tvalid`, data that changes while waiting, and unknown values.
- **Memory-port model.** Replays reads and writes on a RAM port and checks the read data, for any read latency.
- **Watchdog and uniform reporting.** A test that hangs ends with a clear `TIMEOUT` line. Every testbench ends with one `TB_RESULT` line.
- **Python package `rtlkit`.** Writes vectors, compiles and runs the simulator, parses the result, compares streams, and runs a registry of tests in parallel with JUnit output.
- **Bit-exact stall model.** `rtlkit.StallGen` reproduces the Verilog stall sequence, so a model can predict the clock of every transfer.
- **Two simulators.** The same tests run on Icarus Verilog and on Verilator.
- **A template.** Copy `template/`, edit three marked places, and you have a self-checking testbench.

## What is in the kit

| File | Role |
|---|---|
| `hdl/axis_source.v` | Drives a stream from a file, with random gaps |
| `hdl/axis_sink.v` | Accepts a stream with random back-pressure and compares it with a file |
| `hdl/axis_protocol_checker.v` | Checks the valid/ready rules on any link |
| `hdl/mem_port_bfm.v` | Replays and checks operations on a memory port |
| `hdl/stall_gen.v` | Seeded stall decisions, single cycles or bursts |
| `hdl/watchdog.v` | Ends a simulation that stops making progress |
| `hdl/clk_rst_gen.v` | Clock, reset, cycle counter, optional VCD dump |
| `hdl/tb_report.vh` | `tb_check`, `tb_error`, `tb_finish` and the result line |
| `rtlkit/` | Vectors, simulators, results, comparison, runner, VCD reader |

The models in `hdl/` are for simulation only. The designs in `examples/` are synthesizable.

## Writing a test

A test is a Python function that builds a simulation, makes stimulus, asks the model for the expected output, and runs the stream under each stall pattern.

```python
import rtlkit as rk

SOURCES = rk.bfm_sources() + ["my_block.v", "tb_my_block.v"]

def model(data, dw):
    return [(d + 1) & ((1 << dw) - 1) for d in data]

def check(ctx, dw):
    sim = ctx.sim("tb_my_block", SOURCES, include_dirs=[rk.HDL_DIR], params={"DW": dw})
    data = rk.random_words(ctx.rng(dw), 1000, dw)
    exp = model(data, dw)
    for i, (src, snk, src_burst, snk_burst) in enumerate(rk.STALL_MATRIX):
        ctx.run_stream(sim, f"run{i}", data, None, exp, None, dw, dw,
                       src_stall=src, sink_stall=snk,
                       src_burst=src_burst, sink_burst=snk_burst).check()

rk.register(lambda ctx: check(ctx, 8), "my_block_dw8")

if __name__ == "__main__":
    raise SystemExit(rk.main(title="my_block"))
```

Stall settings are probabilities in units of 1/256. Seeds, stall rates and file names reach the testbench as plusargs, so one compiled simulation serves every run. To reproduce a failure, rerun with the seed the runner prints.

```bash
python template/run_tests.py                 # all tests
python template/run_tests.py --quick --jobs 4
python template/run_tests.py --seed 7 --junit build/junit.xml
python template/run_tests.py --sim verilator
```

## Examples with planted bugs

Each example has a correct design, a golden model, and a copy with bugs selected by a `BUG` define. A bug test passes only when the kit reports the bug.

| Example | Design | Planted bugs |
|---|---|---|
| `skid_buffer` | Registered ready/valid stage | A lost beat, a dropped `tvalid`, an overwritten output and a lost `tlast`, all under back-pressure |
| `pipe_adder` | Two-stage pipelined adder | A missing carry, and two stall bugs that pass when the sink is always ready |
| `ram_fifo` | Block-RAM FIFO, any depth | A late full flag, a read that is too early, an overwritten output, and a pointer wrap that shows only when the depth is not a power of two |

The stall bugs are the point of the kit: the tests also confirm that those bugs go unnoticed on a link that never stalls.

## PPA

The table reports the three example designs. The bus-functional models are not synthesizable and have no PPA.

<!-- PPA-TABLE:BEGIN -->
| Config | Parameters | LUT | FF | BRAM | DSP | Fmax (MHz) | Dynamic power (mW) |
|---|---|--:|--:|--:|--:|--:|--:|
| `skid_dw64` | DW=64 | 37 | 133 | 0 | 0 | 775 | 4 |
| `adder_w32` | W=32 | 34 | 86 | 0 | 0 | 775 | 3 |
| `adder_w128` | W=128 | 130 | 326 | 0 | 0 | 600 | 9 |
| `fifo_d16_dw8` | DW=8, DEPTH=16, OUT_REG=0 | 24 (8 as RAM) | 29 | 0 | 0 | 703 | 3 |
| `fifo_d1024_dw32` | DW=32, DEPTH=1024, OUT_REG=1 | 36 | 35 | 1 | 0 | 637 | 7 |

- **Vivado**: Vivado 2025.2, part `xczu7ev-ffvc1156-2-e` (ZCU104), out-of-context, placed and routed. Fmax is the lowest of three limits: the worst logic path, 1 / (clock period − WNS); the minimum clock period of the cells used, from the pulse-width checks of the timing report (637 MHz for a RAMB36, 600 MHz for an UltraRAM); and the 775 MHz limit of the clock buffer (DS925, speed grade -2), which an out-of-context run does not contain. BRAM counts RAMB36 tiles (a RAMB18 is 0.5); UltraRAM blocks are listed beside it.
- **Dynamic power** is Vivado's vectorless estimate at the constrained clock, so compare it between configurations, not against measurements.
- n/a means the run is missing or failed. Raw tool reports are not committed; the parsed CSV files are in [`ppa/results/`](ppa/results/).
<!-- PPA-TABLE:END -->

![LUTs, flip-flops and Fmax per configuration](docs/img/ppa.png)

All five configurations meet their clock constraint. The skid buffer and the 32-bit adder reach the 775 MHz clock-buffer limit of the device, and the deep FIFO reaches the 637 MHz minimum clock period of its block RAM. The small FIFO (703 MHz) and the 128-bit adder (600 MHz) are limited by logic paths.

## Verification of the kit

- **Package:** 155 pytest cases on vectors, comparison, result parsing, the runner and the stall model.
- **Models:** the source and sink are wired together and run at widths from 1 to 200 bits, and the transfer clocks are compared with the Python stall model. The protocol checker is tested against a driver that breaks each rule. The memory model is tested against a reference RAM and a RAM with a stuck bit.
- **Examples:** every planted bug is caught.
- **Totals:** 62 tests, 646 simulations and 521,197 checks in about one minute. `make quick` runs 36 tests in about ten seconds.

Limits: the checker's unknown-value rules need a 4-state simulator, so they do not fire under Verilator. The kit covers AXI4-Stream and a simple memory port, not AXI4 memory-mapped buses.

## Running it

Needs Python 3.10+ with numpy, matplotlib and pytest, Icarus Verilog and Verilator. The OSS CAD Suite has the tools.

```bash
make lint            # Verilator -Wall on the examples and every testbench
make quick           # short subset
make test            # package tests and the full simulation regression
make test-verilator  # the tests that also run under Verilator
make synth           # Yosys check of the PPA configurations
```

On Windows use `make PY=python`.

## Repository layout

```
hdl/        bus-functional models and reporting include
rtlkit/     Python package
examples/   three designs with models, testbenches and planted bugs
template/   starting point for a new testbench
tb/, tests/ tests of the kit itself
scripts/    regression, figures, PPA report
ppa/        FPGA flow inputs, scripts and parsed results
```

## References

- Arm, *AMBA 4 AXI4-Stream Protocol Specification*, IHI 0051A, 2010.

## License

MIT. See [LICENSE](LICENSE).
