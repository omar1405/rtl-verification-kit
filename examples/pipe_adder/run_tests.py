#!/usr/bin/env python3
"""Tests of the pipe_adder example, written with the kit.

    python examples/pipe_adder/run_tests.py [--quick] [--seed N] [--sim verilator]

The sums are checked against the model for several widths under a matrix of
stall settings. Then every planted bug of pipe_adder_bug.v is run: those tests
pass only if the checkers report the bug.
"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]

import rtlkit as rk                      # noqa: E402
import pipe_adder_model as model         # noqa: E402

SOURCES = rk.bfm_sources() + [HERE / "pipe_adder.v", HERE / "pipe_adder_bug.v",
                              HERE / "tb_pipe_adder.v"]

MUTANTS = {1: "DATA_MISMATCH", 2: "DATA_MISMATCH", 3: "DATA_UNSTABLE", 4: "LAST_MISMATCH"}
# Bugs 2 and 3 are stall bugs: they pass when the sink is always ready. Bugs 1
# and 4 corrupt the result itself and fail under any traffic.
HIDDEN_WITHOUT_STALLS = {2, 3}


def build(ctx, w, bug=None):
    return ctx.sim("tb_pipe_adder", SOURCES, include_dirs=[rk.HDL_DIR], params={"W": w},
                   defines={"BUG": bug} if bug else None)


def stimulus(ctx, w, n):
    """Random operands, after the corner pairs that exercise the carry chain."""
    rng = ctx.rng(w)
    m, lo = (1 << w) - 1, (1 << (w // 2)) - 1
    corners = [(0, 0), (m, m), (m, 1), (1, m), (lo, 1), (lo, lo), (m ^ lo, m ^ lo),
               (m, 0), (lo + 1, m - lo - 1)]
    a = [p[0] for p in corners] + rk.random_words(rng, n - len(corners), w)
    b = [p[1] for p in corners] + rk.random_words(rng, n - len(corners), w, corners=False)
    last = [int(v) for v in (rng.integers(0, 8, n) == 0)]
    last[-1] = 1
    return model.pack_operands(a, b, w), last


def run_mutant(ctx, bug, src_stall, sink_stall, seed, tag="mutant"):
    """One run of planted bug `bug`. Returns the StreamRun (not judged)."""
    sim = build(ctx, 16, bug)
    data, last = stimulus(ctx, 16, 400)
    exp, exp_last = model.pipe_adder(data, last, 16)
    return ctx.run_stream(sim, tag, data, last, exp, exp_last, 32, 17, seed=seed,
                          src_stall=src_stall, sink_stall=sink_stall)


def check_width(ctx, w):
    sim = build(ctx, w)
    n = 300 if ctx.quick else 1000
    data, last = stimulus(ctx, w, n)
    exp, exp_last = model.pipe_adder(data, last, w)
    matrix = rk.STALL_MATRIX[:4] if ctx.quick else rk.STALL_MATRIX
    for s in range(1 if ctx.quick else 2):
        for i, (ss, ks, sb, kb) in enumerate(matrix):
            run = ctx.run_stream(sim, f"seed{s}_stall{i}", data, last, exp, exp_last,
                                 2 * w, w + 1, seed=ctx.seed + s, src_stall=ss,
                                 sink_stall=ks, src_burst=sb, sink_burst=kb).check()
            lat = run.latencies()
            assert len(lat) == n and min(lat) >= model.LATENCY, (min(lat), len(lat))
            assert run.max_occupancy() <= 2
            if (ss, ks) == (0, 0):       # free-running: fixed latency, one sum per clock
                assert set(lat) == {model.LATENCY}
                assert run.t_out[-1] - run.t_out[0] == n - 1


def check_mutant(ctx, bug):
    code = MUTANTS[bug]
    for s in range(1 if ctx.quick else 3):
        run = run_mutant(ctx, bug, 96, 96, ctx.seed + s, f"stalls{s}")
        run.result.expect_fail(code)
        if code == "DATA_MISMATCH":      # the comparison in Python sees it too
            assert run.diff is not None and not run.diff
    free = run_mutant(ctx, bug, 0, 0, ctx.seed, "free")
    if bug in HIDDEN_WITHOUT_STALLS:
        free.result.expect_pass()
    else:
        free.result.expect_fail(code)


for _w, _quick, _sims in ((2, False, ("icarus",)), (3, False, ("icarus",)),
                          (16, True, ("icarus", "verilator")), (33, False, ("icarus",)),
                          (64, False, ("icarus",)), (128, False, ("icarus",))):
    rk.register(lambda ctx, w=_w: check_width(ctx, w), f"pipe_adder_w{_w}",
                quick=_quick, simulators=_sims)
for _bug in MUTANTS:
    rk.register(lambda ctx, bug=_bug: check_mutant(ctx, bug), f"pipe_adder_bug{_bug}_is_caught",
                quick=True)

if __name__ == "__main__":
    raise SystemExit(rk.main(title="pipe_adder example", build_dir=HERE.parents[1] / "build"))
