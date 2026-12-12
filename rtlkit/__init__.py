"""rtlkit: a small verification kit for streaming RTL.

Python side of the kit in `hdl/`: write vector files, compile and run a testbench
with Icarus Verilog or Verilator, parse its PASS/FAIL report, compare streams,
and run a registry of tests from the command line. Needs only the Python
standard library; numpy arrays are accepted wherever values are.
"""
from .compare import Diff, compare
from .memory import mem_layout, mem_ops, mem_width
from .paths import HDL_DIR, KIT_ROOT, bfm_sources
from .results import Result, parse_log
from .runner import REGISTRY, Context, Registry, Skip, main, register, run_tests, test
from .sim import SIMULATORS, Sim, SimError, SimulatorUnavailable, simulator_status
from .stall import StallGen, axis_link_times
from .stream import STALL_MATRIX, StreamRun, run_stream
from .vcd import read_vcd, sample_on_rising, value_at
from .vectors import (hex_digits, mask, pack_words, random_words, read_stream, read_vectors,
                      to_signed, to_unsigned, total_width, unpack_words, write_stream,
                      write_vectors)

__version__ = "1.0.0"

__all__ = [
    "Diff", "compare", "mem_layout", "mem_ops", "mem_width", "Result", "parse_log", "REGISTRY", "Context", "Registry", "Skip",
    "main", "register", "run_tests", "test", "SIMULATORS", "Sim", "SimError",
    "SimulatorUnavailable", "simulator_status", "StallGen", "axis_link_times", "read_vcd",
    "sample_on_rising", "value_at", "hex_digits", "mask", "pack_words", "read_stream",
    "read_vectors", "to_signed", "to_unsigned", "total_width", "unpack_words",
    "write_stream", "write_vectors", "random_words", "HDL_DIR", "KIT_ROOT", "bfm_sources",
    "STALL_MATRIX", "StreamRun", "run_stream",
]
