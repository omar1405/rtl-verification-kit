"""One call for the usual streaming test: source -> design -> sink.

`run_stream` writes the stimulus and the expected stream, runs a testbench built
around `axis_source` (named "src") and `axis_sink` (named "sink"), and reads back
what the sink recorded and when each beat crossed each side. It does not judge:
call `.check()` on the returned object for a design that must pass, or look at
`.result` for a design that must fail.
"""
from __future__ import annotations

import pathlib
from dataclasses import dataclass, field

from .compare import Diff, compare
from .results import Result
from .vectors import read_vectors, write_stream

__all__ = ["StreamRun", "run_stream", "STALL_MATRIX"]

# (source stall, sink stall, source burst, sink burst): a spread that covers a
# free-running link, each side being the slow one, both, and bursty traffic.
STALL_MATRIX = [
    (0, 0, 0, 0),
    (64, 0, 0, 0),
    (0, 64, 0, 0),
    (96, 96, 0, 0),
    (220, 30, 0, 0),
    (30, 220, 0, 0),
    (128, 128, 12, 12),
    (60, 160, 0, 24),
]


@dataclass
class StreamRun:
    """Everything one streaming run produced."""
    result: Result
    out_data: list = field(default_factory=list)   # tdata of every recorded beat (None = x)
    out_last: list = field(default_factory=list)
    t_in: list = field(default_factory=list)       # cycle of every transfer into the design
    t_out: list = field(default_factory=list)      # cycle of every transfer out of it
    diff: Diff | None = None                       # recorded data against the expected data
    last_diff: Diff | None = None

    def check(self) -> "StreamRun":
        """Raise AssertionError unless the run passed in the simulator and in Python."""
        self.result.expect_pass()
        for d in (self.diff, self.last_diff):
            if d is not None and not d:
                raise AssertionError("recorded output differs from the model\n" + d.text)
        return self

    def latencies(self) -> list[int]:
        """Clocks from input transfer to output transfer, item by item.

        Only meaningful for a design that outputs one item per input item, in order.
        """
        return [o - i for i, o in zip(self.t_in, self.t_out)]

    def max_occupancy(self) -> int:
        """Largest number of items inside the design at the same time."""
        events = [(t, 1) for t in self.t_in] + [(t, -1) for t in self.t_out]
        level = worst = 0
        for _, d in sorted(events, key=lambda e: (e[0], e[1])):   # outputs first within a cycle
            level += d
            worst = max(worst, level)
        return worst


def _read_times(path: pathlib.Path) -> list[int]:
    if not path.exists():
        return []
    return [int(line) for line in path.read_text().split()]


def run_stream(sim, work, tag: str, data, last, exp_data, exp_last, in_width: int,
               out_width: int, *, seed: int = 1, src_stall: int = 0, sink_stall: int = 0,
               src_burst: int = 0, sink_burst: int = 0, plusargs: dict | None = None,
               log=None, timeout: float = 300.0) -> StreamRun:
    """Run one stream through a testbench and collect the results.

    sim        a `Sim` whose testbench has an axis_source "src" and an axis_sink "sink"
    work       directory for the vector files of this run
    tag        short name that keeps the files of different runs apart
    data,last  stimulus (tdata words and tlast flags); `last=None` marks the final item
    exp_*      what the golden model says must come out
    plusargs   extra plusargs, merged over the standard ones
    """
    work = pathlib.Path(work)
    work.mkdir(parents=True, exist_ok=True)
    f_in, f_exp = work / f"{tag}.in.hex", work / f"{tag}.exp.hex"
    f_out = work / f"{tag}.out.hex"
    f_tin, f_tout = work / f"{tag}.tin.txt", work / f"{tag}.tout.txt"
    for stale in (f_out, f_tin, f_tout):
        if stale.exists():
            stale.unlink()
    write_stream(f_in, data, in_width, last)
    write_stream(f_exp, exp_data, out_width, exp_last)
    args = {"seed": seed, "src_file": f_in, "src_times": f_tin, "sink_exp": f_exp,
            "sink_out": f_out, "sink_times": f_tout, "src_stall": src_stall,
            "sink_stall": sink_stall, "src_burst": src_burst, "sink_burst": sink_burst}
    args.update(plusargs or {})
    res = sim.run(args, log=log, cwd=work, timeout=timeout)
    run = StreamRun(result=res, t_in=_read_times(f_tin), t_out=_read_times(f_tout))
    if f_out.exists():
        words = read_vectors(f_out, allow_x=True)
        m = (1 << out_width) - 1
        run.out_data = [None if w is None else w & m for w in words]
        run.out_last = [None if w is None else w >> out_width for w in words]
        exp_d = [int(v) for v in (exp_data.tolist() if hasattr(exp_data, "tolist") else exp_data)]
        if exp_last is None:
            exp_l = [0] * len(exp_d)
            if exp_l:
                exp_l[-1] = 1
        else:
            exp_l = [int(v) for v in (exp_last.tolist() if hasattr(exp_last, "tolist") else exp_last)]
        run.diff = compare(exp_d, run.out_data, width=out_width, name=f"{tag} tdata", quiet=True)
        run.last_diff = compare(exp_l, run.out_last, width=1, name=f"{tag} tlast", quiet=True)
    return run
