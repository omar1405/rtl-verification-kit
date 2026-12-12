#!/usr/bin/env python3
"""Run every simulation test of the kit: BFM self-tests, the three examples with
their planted bugs, and the template.

    python scripts/run_tests.py                 # full regression, Icarus Verilog
    python scripts/run_tests.py --quick         # short subset
    python scripts/run_tests.py --sim verilator # the subset that also runs under Verilator
    python scripts/run_tests.py --list
    python scripts/run_tests.py fifo --seed 7 --jobs 8 --junit build/junit.xml

Needs iverilog and vvp on PATH (Verilator, a C++ compiler and make for
--sim verilator). Exits non-zero when any test fails.
"""
import importlib.util
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT)]

import rtlkit as rk       # noqa: E402
import kit_tests          # noqa: E402,F401  (registers the BFM self-tests)


def load(path: pathlib.Path, name: str):
    """Import a run_tests.py by path; importing it registers its tests."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


for example in ("skid_buffer", "pipe_adder", "ram_fifo"):
    load(ROOT / "examples" / example / "run_tests.py", f"{example}_tests")
load(ROOT / "template" / "run_tests.py", "template_tests")

if __name__ == "__main__":
    raise SystemExit(rk.main(title="rtl-verification-kit", build_dir=ROOT / "build"))
