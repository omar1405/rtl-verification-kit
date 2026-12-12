#!/usr/bin/env python3
"""Tests of the skid_buffer example, written with the kit.

    python examples/skid_buffer/run_tests.py [--quick] [--seed N] [--sim verilator]

The design is checked against its model for several widths under a matrix of
stall settings. Then every planted bug of skid_buffer_bug.v is run: those tests
pass only if the checkers report the bug.
"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]

import rtlkit as rk                      # noqa: E402
import skid_buffer_model as model        # noqa: E402

SOURCES = rk.bfm_sources() + [HERE / "skid_buffer.v", HERE / "skid_buffer_bug.v",
                              HERE / "tb_skid_buffer.v"]

# planted bug -> error code the checkers must report
MUTANTS = {1: "DATA_MISMATCH", 2: "VALID_DROP", 3: "DATA_UNSTABLE", 4: "LAST_MISMATCH"}
# Every one of these bugs needs backpressure to show: with a sink that is always
# ready the broken design passes.
HIDDEN_WITHOUT_STALLS = {1, 2, 3, 4}


def build(ctx, dw, bug=None):
    return ctx.sim("tb_skid_buffer", SOURCES, include_dirs=[rk.HDL_DIR], params={"DW": dw},
                   defines={"BUG": bug} if bug else None)


def stimulus(ctx, dw, n):
    rng = ctx.rng(dw)
    data = rk.random_words(rng, n, dw)
    last = [int(v) for v in (rng.integers(0, 8, n) == 0)]
    last[-1] = 1
    return data, last


def run_mutant(ctx, bug, src_stall, sink_stall, seed, tag="mutant"):
    """One run of planted bug `bug`. Returns the StreamRun (not judged)."""
    sim = build(ctx, 8, bug)
    data, last = stimulus(ctx, 8, 400)
    exp, exp_last = model.skid_buffer(data, last)
    return ctx.run_stream(sim, tag, data, last, exp, exp_last, 8, 8, seed=seed,
                          src_stall=src_stall, sink_stall=sink_stall)


def check_width(ctx, dw):
    sim = build(ctx, dw)
    n = 300 if ctx.quick else 1000
    data, last = stimulus(ctx, dw, n)
    exp, exp_last = model.skid_buffer(data, last)
    matrix = rk.STALL_MATRIX[:4] if ctx.quick else rk.STALL_MATRIX
    for s in range(1 if ctx.quick else 2):
        for i, (ss, ks, sb, kb) in enumerate(matrix):
            run = ctx.run_stream(sim, f"seed{s}_stall{i}", data, last, exp, exp_last, dw, dw,
                                 seed=ctx.seed + s, src_stall=ss, sink_stall=ks,
                                 src_burst=sb, sink_burst=kb).check()
            lat = run.latencies()
            assert len(lat) == n and min(lat) >= model.LATENCY, (min(lat), len(lat))
            assert run.max_occupancy() <= 2
            if ks >= 64 and ss <= 96:
                assert run.max_occupancy() == 2, "the skid register was never used"
            if (ss, ks) == (0, 0):       # free-running: fixed latency, one item per clock
                assert set(lat) == {model.LATENCY}
                assert run.t_out[-1] - run.t_out[0] == n - 1


def check_mutant(ctx, bug):
    code = MUTANTS[bug]
    for s in range(1 if ctx.quick else 3):
        run = run_mutant(ctx, bug, 96, 96, ctx.seed + s, f"stalls{s}")
        run.result.expect_fail(code)
    free = run_mutant(ctx, bug, 0, 0, ctx.seed, "free")
    if bug in HIDDEN_WITHOUT_STALLS:
        free.result.expect_pass()       # documents why random backpressure is needed
    else:
        free.result.expect_fail(code)


for _dw, _quick, _sims in ((1, False, ("icarus",)), (8, True, ("icarus", "verilator")),
                           (32, False, ("icarus",)), (257, False, ("icarus",))):
    rk.register(lambda ctx, dw=_dw: check_width(ctx, dw), f"skid_buffer_dw{_dw}",
                quick=_quick, simulators=_sims)
for _bug in MUTANTS:
    rk.register(lambda ctx, bug=_bug: check_mutant(ctx, bug), f"skid_buffer_bug{_bug}_is_caught",
                quick=True, simulators=("icarus", "verilator"))

if __name__ == "__main__":
    raise SystemExit(rk.main(title="skid_buffer example", build_dir=HERE.parents[1] / "build"))
