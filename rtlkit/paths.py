"""Where the Verilog half of the kit lives, relative to this package."""
from __future__ import annotations

import pathlib

__all__ = ["KIT_ROOT", "HDL_DIR", "bfm_sources"]

KIT_ROOT = pathlib.Path(__file__).resolve().parent.parent
HDL_DIR = KIT_ROOT / "hdl"            # also the include directory for tb_report.vh

_BFMS = ["clk_rst_gen.v", "stall_gen.v", "axis_source.v", "axis_sink.v",
         "axis_protocol_checker.v", "mem_port_bfm.v", "watchdog.v"]


def bfm_sources() -> list[pathlib.Path]:
    """All BFM source files. Modules a testbench does not use cost nothing."""
    return [HDL_DIR / f for f in _BFMS]
