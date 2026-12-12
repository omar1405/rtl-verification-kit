#!/usr/bin/env python3
"""Tests of the ram_fifo example, written with the kit.

    python examples/ram_fifo/run_tests.py [--quick] [--seed N] [--sim verilator]

The FIFO is checked against its model for several widths, depths (including
depths that are not powers of two) and both output options, under a matrix of
stall settings. The tests also require that the FIFO really filled up and that
its measured capacity and latency are the documented ones. Then every planted
bug of ram_fifo_bug.v is run: those tests pass only if the checkers report it.
"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]

import rtlkit as rk                      # noqa: E402
import ram_fifo_model as model           # noqa: E402

SOURCES = rk.bfm_sources() + [HERE / "ram_fifo.v", HERE / "ram_fifo_bug.v",
                              HERE / "tb_ram_fifo.v"]

MUTANTS = {1: "DATA_MISMATCH", 2: "DATA_MISMATCH", 3: "DATA_UNSTABLE", 4: "DATA_MISMATCH"}
# Bugs 1 and 3 need a slow sink (a full FIFO, a stalled output). Bugs 2 and 4
# fail under any traffic, but bug 4 only when DEPTH is not a power of two.
HIDDEN_WITHOUT_STALLS = {1, 3}
MUTANT_DEPTH = 5


def build(ctx, dw, depth, out_reg, bug=None):
    return ctx.sim("tb_ram_fifo", SOURCES, include_dirs=[rk.HDL_DIR],
                   params={"DW": dw, "DEPTH": depth, "OUT_REG": out_reg},
                   defines={"BUG": bug} if bug else None)


def stimulus(ctx, dw, n):
    rng = ctx.rng(dw)
    data = rk.random_words(rng, n, dw)
    last = [int(v) for v in (rng.integers(0, 8, n) == 0)]
    last[-1] = 1
    return data, last


def run_mutant(ctx, bug, src_stall, sink_stall, seed, tag="mutant", depth=MUTANT_DEPTH):
    """One run of planted bug `bug`. Returns the StreamRun (not judged)."""
    sim = build(ctx, 8, depth, 0, bug)
    data, last = stimulus(ctx, 8, 400)
    exp, exp_last = model.ram_fifo(data, last)
    return ctx.run_stream(sim, f"{tag}_d{depth}", data, last, exp, exp_last, 8, 8, seed=seed,
                          src_stall=src_stall, sink_stall=sink_stall)


def check_config(ctx, dw, depth, out_reg):
    sim = build(ctx, dw, depth, out_reg)
    n = 400 if ctx.quick else max(1000, 3 * depth)
    data, last = stimulus(ctx, dw, n)
    exp, exp_last = model.ram_fifo(data, last)
    latency, capacity = model.latency(out_reg), model.capacity(depth, out_reg)
    matrix = rk.STALL_MATRIX[:4] if ctx.quick else rk.STALL_MATRIX
    filled = False
    for s in range(1 if ctx.quick else 2):
        for i, (ss, ks, sb, kb) in enumerate(matrix):
            run = ctx.run_stream(sim, f"seed{s}_stall{i}", data, last, exp, exp_last, dw, dw,
                                 seed=ctx.seed + s, src_stall=ss, sink_stall=ks,
                                 src_burst=sb, sink_burst=kb).check()
            lat, info = run.latencies(), run.result.info
            assert len(lat) == n and min(lat) >= latency, (min(lat), len(lat))
            assert info["max_level"] <= depth
            assert run.max_occupancy() <= capacity
            if (ss, ks) == (0, 0):       # free-running: fixed latency, one item per clock
                assert set(lat) == {latency}
                assert run.t_out[-1] - run.t_out[0] == n - 1
                assert info["full_cycles"] == 0
            if info["max_level"] == depth:
                filled = True
                assert run.max_occupancy() == capacity, (run.max_occupancy(), capacity)
    if depth <= 64:                      # deeper FIFOs get their own fill test below
        assert filled, "no run filled the FIFO: the full flag was never exercised"


def check_fill(ctx, dw, depth, out_reg):
    """A fast source and a very slow sink: the FIFO must fill to the brim and stay correct."""
    sim = build(ctx, dw, depth, out_reg)
    n = 3 * depth + 50
    data, last = stimulus(ctx, dw, n)
    exp, exp_last = model.ram_fifo(data, last)
    run = ctx.run_stream(sim, "fill", data, last, exp, exp_last, dw, dw, seed=ctx.seed,
                         src_stall=0, sink_stall=240, sink_burst=16,
                         plusargs={"watchdog_timeout": 20000}).check()
    assert run.result.info["max_level"] == depth
    assert run.max_occupancy() == model.capacity(depth, out_reg)


def check_mutant(ctx, bug):
    code = MUTANTS[bug]
    for s in range(1 if ctx.quick else 3):
        run = run_mutant(ctx, bug, 96, 96, ctx.seed + s, f"stalls{s}")
        run.result.expect_fail(code)
        if code == "DATA_MISMATCH":
            assert run.diff is not None and not run.diff
    free = run_mutant(ctx, bug, 0, 0, ctx.seed, "free")
    if bug in HIDDEN_WITHOUT_STALLS:
        free.result.expect_pass()
    else:
        free.result.expect_fail(code)


def check_bug4_needs_odd_depth(ctx):
    """The wrap bug cannot be seen with a power-of-two depth, whatever the traffic."""
    for i, (ss, ks, sb, kb) in enumerate(rk.STALL_MATRIX[:4]):
        run_mutant(ctx, 4, ss, ks, ctx.seed, f"pow2_{i}", depth=8).result.expect_pass()


CONFIGS = [  # DW, DEPTH, OUT_REG, quick, simulators
    (8, 2, 0, False, ("icarus",)),
    (8, 2, 1, False, ("icarus",)),
    (8, 5, 0, True, ("icarus", "verilator")),
    (8, 5, 1, False, ("icarus",)),
    (1, 3, 1, False, ("icarus",)),
    (8, 16, 1, True, ("icarus", "verilator")),
    (64, 16, 0, False, ("icarus",)),
    (33, 63, 1, False, ("icarus",)),
    (32, 1024, 1, False, ("icarus",)),
]
for _dw, _depth, _out, _quick, _sims in CONFIGS:
    rk.register(lambda ctx, a=_dw, b=_depth, c=_out: check_config(ctx, a, b, c),
                f"ram_fifo_dw{_dw}_d{_depth}_out{_out}", quick=_quick, simulators=_sims)
rk.register(lambda ctx: check_fill(ctx, 32, 1024, 1), "ram_fifo_fill_d1024", quick=False)
rk.register(lambda ctx: check_fill(ctx, 8, 5, 0), "ram_fifo_fill_d5", quick=True)
for _bug in MUTANTS:
    rk.register(lambda ctx, bug=_bug: check_mutant(ctx, bug), f"ram_fifo_bug{_bug}_is_caught",
                quick=True)
rk.register(check_bug4_needs_odd_depth, "ram_fifo_bug4_hidden_at_depth8", quick=True)

if __name__ == "__main__":
    raise SystemExit(rk.main(title="ram_fifo example", build_dir=HERE.parents[1] / "build"))
