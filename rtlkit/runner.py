"""A small test registry and command-line runner.

    from rtlkit import test, main

    @test(quick=True)
    def fifo_random(ctx):
        sim = ctx.sim("tb_fifo", ["rtl/fifo.v", "tb/tb_fifo.v"], params={"DW": 8})
        ctx.run(sim, {"seed": ctx.seed, "src_stall": 64}).expect_pass()

    if __name__ == "__main__":
        raise SystemExit(main())

A test is a function that takes a `Context` and raises on failure (AssertionError,
or anything else). `Skip` marks a test as skipped. The runner gives each test its
own log file, runs tests in parallel threads (the work is in simulator processes),
prints one line per test and writes JUnit XML for CI when asked.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import fnmatch
import hashlib
import os
import pathlib
import sys
import threading
import time
import traceback
import zlib
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable

from .junit import write_junit
from .results import Result
from .sim import SIMULATORS, Sim, SimulatorUnavailable, simulator_status
from .stream import run_stream

__all__ = ["test", "register", "main", "Context", "Skip", "Registry", "TestCase", "Outcome",
           "run_tests", "REGISTRY"]


class Skip(Exception):
    """Raise inside a test to mark it as skipped, with a reason."""


@dataclass
class TestCase:
    name: str
    func: Callable
    quick: bool = True              # part of the --quick subset
    simulators: tuple = ("icarus",)  # simulators this test is run under
    doc: str = ""


@dataclass
class Outcome:
    name: str
    status: str                     # "pass", "fail" or "skip"
    seconds: float = 0.0
    message: str = ""               # one line: failure reason or skip reason
    detail: str = ""                # traceback and log tail for failures
    log_path: str = ""
    stats: Counter = field(default_factory=Counter)


class Registry:
    """An ordered collection of tests."""

    def __init__(self):
        self.tests: list[TestCase] = []

    def register(self, func: Callable, name: str | None = None, *, quick: bool = True,
                 simulators=("icarus",)) -> Callable:
        name = name or func.__name__
        if any(t.name == name for t in self.tests):
            raise ValueError(f"duplicate test name '{name}'")
        bad = [s for s in simulators if s not in SIMULATORS]
        if bad:
            raise ValueError(f"test '{name}': unknown simulator(s) {bad}")
        doc = (func.__doc__ or "").strip().splitlines()
        self.tests.append(TestCase(name, func, quick, tuple(simulators), doc[0] if doc else ""))
        return func

    def test(self, name: str | None = None, *, quick: bool = True, simulators=("icarus",)):
        """Decorator form of `register`."""
        def deco(func):
            return self.register(func, name, quick=quick, simulators=simulators)
        return deco

    def select(self, patterns=(), quick: bool = False, simulator: str = "icarus"):
        """Tests matching any pattern (substring or glob), in registration order."""
        out = []
        for t in self.tests:
            if quick and not t.quick:
                continue
            if simulator not in t.simulators:
                continue
            if patterns and not any(p in t.name or fnmatch.fnmatch(t.name, p) for p in patterns):
                continue
            out.append(t)
        return out


REGISTRY = Registry()
test = REGISTRY.test
register = REGISTRY.register


class Context:
    """What a test gets: seed, directories, a simulator factory and a log."""

    _sims: dict = {}
    _sims_lock = threading.Lock()

    def __init__(self, name: str, seed: int, quick: bool, simulator: str,
                 build_dir: pathlib.Path):
        self.name = name
        self.seed = seed                      # base seed from --seed
        self.quick = quick                    # True under --quick
        self.simulator = simulator
        self.build_dir = pathlib.Path(build_dir)
        self.work = self.build_dir / "work" / simulator / name   # vector files of this test
        self.log_path = self.build_dir / "logs" / simulator / f"{name}.log"
        self.stats: Counter = Counter()
        self.work.mkdir(parents=True, exist_ok=True)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_path.write_text(f"test {name}  seed {seed}  simulator {simulator}\n\n",
                                 encoding="utf-8")

    def rng(self, *salt):
        """A numpy random generator that depends on --seed, the test name and `salt`."""
        import numpy as np
        return np.random.default_rng([self.seed, zlib.crc32(self.name.encode()), *salt])

    def log(self, *text) -> None:
        """Append a line to this test's log file."""
        with open(self.log_path, "a", encoding="utf-8", newline="\n") as f:
            f.write(" ".join(str(t) for t in text) + "\n")

    def sim(self, top: str, sources, **kwargs) -> Sim:
        """A `Sim` for the selected simulator. Builds are shared between tests.

        Accepts the keyword arguments of `Sim` except `simulator` and `build_dir`.
        Raises `Skip` when the simulator is not installed.
        """
        ok, msg = simulator_status(self.simulator)
        if not ok:
            raise Skip(msg)
        key_src = repr((top, [str(s) for s in sources], sorted(kwargs.items(), key=repr)))
        key = hashlib.sha1(key_src.encode()).hexdigest()[:10]
        build = self.build_dir / "sim" / self.simulator / f"{top}_{key}"
        with Context._sims_lock:
            sim = Context._sims.get(str(build))
            if sim is None:
                sim = Sim(top, sources, simulator=self.simulator, build_dir=build, **kwargs)
                Context._sims[str(build)] = sim
        try:
            sim.compile()
        except SimulatorUnavailable as e:
            raise Skip(str(e)) from None
        return sim

    def run(self, sim: Sim, plusargs: dict | None = None, **kwargs) -> Result:
        """`sim.run` with the output appended to this test's log and counted."""
        res = sim.run(plusargs, log=self.log_path, cwd=self.work, **kwargs)
        self.stats["simulations"] += 1
        self.stats["checks"] += res.checks
        return res

    def run_stream(self, sim: Sim, tag: str, data, last, exp_data, exp_last, in_width: int,
                   out_width: int, **kwargs):
        """`rtlkit.run_stream` with this test's work directory, log and counters."""
        kwargs.setdefault("seed", self.seed)
        run = run_stream(sim, self.work, tag, data, last, exp_data, exp_last, in_width,
                         out_width, log=self.log_path, **kwargs)
        self.stats["simulations"] += 1
        self.stats["checks"] += run.result.checks
        return run

    def count(self, key: str, n: int = 1) -> None:
        """Add to a named counter shown in the run summary."""
        self.stats[key] += n


def _run_one(case: TestCase, seed: int, quick: bool, simulator: str, build_dir) -> Outcome:
    t0 = time.time()
    ctx = Context(case.name, seed, quick, simulator, build_dir)
    out = Outcome(case.name, "pass", log_path=str(ctx.log_path))
    try:
        case.func(ctx)
    except Skip as e:
        out.status, out.message = "skip", str(e)
    except Exception as e:                    # a failing test must never stop the run
        out.status = "fail"
        out.message = (str(e).strip().splitlines() or [type(e).__name__])[0]
        out.detail = traceback.format_exc()
    out.seconds = time.time() - t0
    out.stats = ctx.stats
    ctx.log(f"[{out.status.upper()}] {case.name} in {out.seconds:.2f} s {out.message}")
    if out.detail:
        ctx.log(out.detail)
    return out


def run_tests(cases, *, seed: int = 1, quick: bool = False, simulator: str = "icarus",
              jobs: int = 1, build_dir="build", verbose: bool = False, stream=None):
    """Run test cases and return their outcomes in the given order."""
    stream = stream or sys.stdout
    outcomes: dict = {}
    lock = threading.Lock()

    def report(o: Outcome):
        with lock:
            line = f"[{o.status.upper():4}] {o.name}  ({o.seconds:.1f} s)"
            if o.status != "pass":
                line += f"  {o.message}"
            print(line, file=stream, flush=True)
            if o.status == "fail":
                detail = o.detail.rstrip().splitlines()
                for d in (detail if verbose else detail[-12:]):
                    print("       " + d, file=stream)
                print(f"       log: {o.log_path}", file=stream, flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futs = {pool.submit(_run_one, c, seed, quick, simulator, build_dir): c for c in cases}
        for fut in concurrent.futures.as_completed(futs):
            o = fut.result()
            outcomes[o.name] = o
            report(o)
    return [outcomes[c.name] for c in cases]


def main(argv=None, registry: Registry | None = None, *, title: str = "tests",
         build_dir=None) -> int:
    """Command-line entry point. Returns the process exit status (0 = all passed)."""
    registry = registry or REGISTRY
    ap = argparse.ArgumentParser(description=f"Run {title}.")
    ap.add_argument("patterns", nargs="*", help="run only tests whose name contains or "
                    "matches one of these (substring or glob)")
    ap.add_argument("--quick", action="store_true", help="run the short subset")
    ap.add_argument("--seed", type=int, default=1, help="base seed for random data and "
                    "stalls (default 1)")
    ap.add_argument("--jobs", "-j", type=int, default=min(4, os.cpu_count() or 1),
                    help="tests run in parallel (default: up to 4)")
    ap.add_argument("--sim", choices=SIMULATORS, default="icarus", help="simulator "
                    "(default icarus)")
    ap.add_argument("--junit", metavar="FILE", help="write a JUnit XML report")
    ap.add_argument("--build-dir", default=str(build_dir or "build"),
                    help="directory for builds, vectors and logs (default build)")
    ap.add_argument("--list", action="store_true", help="list the selected tests and exit")
    ap.add_argument("--verbose", "-v", action="store_true",
                    help="print the full traceback of failing tests")
    a = ap.parse_args(argv)

    cases = registry.select(a.patterns, a.quick, a.sim)
    if a.list:
        for c in cases:
            print(f"{c.name:40} {c.doc}")
        print(f"{len(cases)} tests")
        return 0
    if not cases:
        print("no tests selected")
        return 1
    ok, msg = simulator_status(a.sim)
    print(f"{title}: {len(cases)} tests, simulator {a.sim} ({msg}), seed {a.seed}, "
          f"{a.jobs} jobs", flush=True)
    t0 = time.time()
    outcomes = run_tests(cases, seed=a.seed, quick=a.quick, simulator=a.sim, jobs=a.jobs,
                         build_dir=pathlib.Path(a.build_dir).resolve(), verbose=a.verbose)
    wall = time.time() - t0
    n = Counter(o.status for o in outcomes)
    stats = Counter()
    for o in outcomes:
        stats.update(o.stats)
    extra = "".join(f", {v} {k}" for k, v in sorted(stats.items(), reverse=True))
    print(f"{len(outcomes)} tests: {n['pass']} passed, {n['fail']} failed, "
          f"{n['skip']} skipped{extra} in {wall:.1f} s")
    if a.junit:
        write_junit(a.junit, outcomes, suite=f"{title}.{a.sim}", seconds=wall)
        print(f"JUnit report: {a.junit}")
    if n["fail"]:
        return 1
    if n["pass"] == 0:
        print("nothing ran: every selected test was skipped")
        return 1 if ok else 0
    return 0
