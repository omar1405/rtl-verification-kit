#!/usr/bin/env python3
"""Test runner template. Copy this folder, then edit the three marked places.

    python run_tests.py [--quick] [--seed N] [--jobs N] [--sim verilator] [--junit out.xml]
"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))     # (1) the folder that holds rtlkit/ and hdl/

import rtlkit as rk                      # noqa: E402

SOURCES = rk.bfm_sources() + [HERE / "my_block.v", HERE / "tb_my_block.v"]   # (2) your files


def model(data, last, dw):               # (3) your golden model
    """What my_block must output for an input stream."""
    return [(d + 1) & ((1 << dw) - 1) for d in data], list(last)


def check(ctx, dw):
    sim = ctx.sim("tb_my_block", SOURCES, include_dirs=[rk.HDL_DIR], params={"DW": dw})
    n = 200 if ctx.quick else 1000
    rng = ctx.rng(dw)
    data = rk.random_words(rng, n, dw)
    last = [int(v) for v in rng.integers(0, 2, n)]
    exp, exp_last = model(data, last, dw)
    for i, (src_stall, sink_stall, src_burst, sink_burst) in enumerate(rk.STALL_MATRIX):
        ctx.run_stream(sim, f"run{i}", data, last, exp, exp_last, dw, dw,
                       src_stall=src_stall, sink_stall=sink_stall,
                       src_burst=src_burst, sink_burst=sink_burst).check()


rk.register(lambda ctx: check(ctx, 8), "my_block_dw8", simulators=("icarus", "verilator"))
rk.register(lambda ctx: check(ctx, 48), "my_block_dw48", quick=False)

if __name__ == "__main__":
    raise SystemExit(rk.main(title="my_block", build_dir=HERE / "build"))
