"""Compile and run a Verilog testbench with Icarus Verilog or Verilator.

    sim = Sim("tb_fifo", ["rtl/fifo.v", "tb/tb_fifo.v"], include_dirs=["hdl"],
              params={"DW": 16, "DEPTH": 5}, build_dir="build/fifo_dw16")
    res = sim.run(plusargs={"seed": 3, "src_stall": 64}, log="build/fifo.log")
    res.expect_pass()

Icarus is the default: `iverilog -g2005` then `vvp -n`. Verilator builds a binary
with `--binary --timing`; that needs a C++ compiler and `make`, and when one of
them is missing `Sim` raises `SimulatorUnavailable` with a message that says
which, so a runner can skip the test instead of failing it.
"""
from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import sys
import threading
import time

from .results import Result, parse_log

__all__ = ["Sim", "SimError", "SimulatorUnavailable", "simulator_status", "SIMULATORS"]

SIMULATORS = ("icarus", "verilator")
_locks: dict = {}
_locks_guard = threading.Lock()
_status_cache: dict = {}


class SimError(RuntimeError):
    """The simulator could not be built or started (not a test verdict)."""

    def __init__(self, message: str, log: str = ""):
        super().__init__(message + ("\n" + log if log else ""))
        self.log = log


class SimulatorUnavailable(SimError):
    """The requested simulator, or something it needs, is not installed."""


def _cxx():
    names = [os.environ.get("CXX", ""), "g++", "clang++", "c++"]
    return next((shutil.which(n) for n in names if n and shutil.which(n)), None)


def _verilator():
    """(command, extra environment) for Verilator, or (None, {}).

    On Windows the `verilator` wrapper is a Perl script that cannot be started
    directly, so the real executable `verilator_bin` is used when it is on PATH.
    """
    env = {}
    if sys.platform == "win32":
        exe = shutil.which("verilator_bin")
        if exe:
            root = pathlib.Path(exe).resolve().parent.parent / "share" / "verilator"
            if "VERILATOR_ROOT" not in os.environ and root.is_dir():
                env["VERILATOR_ROOT"] = root.as_posix()
            return exe, env
    return shutil.which("verilator"), env


def simulator_status(name: str) -> tuple[bool, str]:
    """(usable, message). The message names the missing piece when not usable."""
    if name in _status_cache:
        return _status_cache[name]
    if name == "icarus":
        missing = [t for t in ("iverilog", "vvp") if not shutil.which(t)]
        st = (not missing, "found iverilog and vvp" if not missing else
              f"Icarus Verilog not found on PATH (missing: {', '.join(missing)})")
    elif name == "verilator":
        if not _verilator()[0]:
            st = (False, "verilator not found on PATH")
        elif not _cxx():
            st = (False, "verilator found, but no C++ compiler (g++, clang++ or $CXX): "
                         "Verilator simulation skipped")
        elif not shutil.which("make"):
            st = (False, "verilator found, but no make: Verilator simulation skipped")
        else:
            st = (True, f"found verilator, {os.path.basename(_cxx())} and make")
    else:
        raise ValueError(f"unknown simulator '{name}', expected one of {SIMULATORS}")
    _status_cache[name] = st
    return st


def _literal(value) -> str:
    """Python value -> Verilog literal for a parameter or macro override."""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        if -(1 << 31) <= value < (1 << 31):
            return str(value)
        if value < 0:
            raise ValueError(f"negative parameter {value} does not fit in 32 bits")
        return f"{value.bit_length()}'h{value:x}"
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, os.PathLike):
        value = pathlib.Path(value).as_posix()
    text = str(value)
    if '"' in text or "\\" in text:
        raise ValueError(f"string parameter may not contain quotes or backslashes: {text!r}")
    return f'"{text}"'


def _posix(path) -> str:
    return pathlib.Path(path).as_posix()


class Sim:
    """One testbench build: a top module, its sources and its compile-time settings.

    top           name of the testbench module
    sources       Verilog files, in any order
    simulator     "icarus" (default) or "verilator"
    build_dir     where the compiled simulation and its files go (created)
    include_dirs  directories searched for `include files
    params        {name: value} overrides for parameters of the top module;
                  ints, strings and paths are converted to Verilog literals
    defines       {name: value or None} preprocessor macros
    compile_args  extra arguments passed to iverilog or verilator as they are
    """

    def __init__(self, top: str, sources, *, simulator: str = "icarus",
                 build_dir="build/sim", include_dirs=(), params: dict | None = None,
                 defines: dict | None = None, compile_args=()):
        if simulator not in SIMULATORS:
            raise ValueError(f"unknown simulator '{simulator}', expected one of {SIMULATORS}")
        self.top = top
        self.sources = [pathlib.Path(s).resolve() for s in sources]
        self.simulator = simulator
        self.build_dir = pathlib.Path(build_dir).resolve()
        self.include_dirs = [pathlib.Path(d).resolve() for d in include_dirs]
        self.params = dict(params or {})
        self.defines = dict(defines or {})
        self.compile_args = [str(a) for a in compile_args]
        self.compiled = False
        self.compile_log = ""
        self.runs = 0

    # ------------------------------------------------------------------ build
    @property
    def executable(self) -> pathlib.Path:
        if self.simulator == "icarus":
            return self.build_dir / f"{self.top}.vvp"
        exe = self.build_dir / "obj_dir" / f"V{self.top}"
        return exe.with_suffix(".exe") if sys.platform == "win32" else exe

    def compile_command(self) -> list[str]:
        """The exact compiler command line (also written to the build log)."""
        defs = [f"-D{k}" if v is None else f"-D{k}={_literal(v) if isinstance(v, bool) else v}"
                for k, v in self.defines.items()]
        srcs = [_posix(s) for s in self.sources]
        if self.simulator == "icarus":
            cmd = ["iverilog", "-g2005", "-s", self.top, "-o", _posix(self.executable)]
            cmd += [f"-I{_posix(d)}" for d in self.include_dirs] + defs
            cmd += [f"-P{self.top}.{k}={_literal(v)}" for k, v in self.params.items()]
            return cmd + self.compile_args + srcs
        jobs = str(min(4, os.cpu_count() or 1))
        cmd = [_verilator()[0] or "verilator", "--binary", "--timing", "-Wno-fatal", "-j", jobs,
               "--top-module", self.top, "--Mdir", _posix(self.build_dir / "obj_dir"),
               "-o", f"V{self.top}"]
        cmd += [f"-I{_posix(d)}" for d in self.include_dirs] + defs
        cmd += [f"-G{k}={_literal(v)}" for k, v in self.params.items()]
        return cmd + self.compile_args + srcs

    def compile(self, force: bool = False) -> "Sim":
        """Build the simulation once. Safe to call from several threads."""
        ok, msg = simulator_status(self.simulator)
        if not ok:
            raise SimulatorUnavailable(msg)
        with _locks_guard:
            lock = _locks.setdefault(str(self.build_dir), threading.Lock())
        with lock:
            if self.compiled and not force:
                return self
            for s in self.sources:
                if not s.is_file():
                    raise SimError(f"source file not found: {s}")
            self.build_dir.mkdir(parents=True, exist_ok=True)
            cmd = self.compile_command()
            t0 = time.time()
            try:
                env = None
                if self.simulator == "verilator" and _verilator()[1]:
                    env = {**os.environ, **_verilator()[1]}
                p = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                                   cwd=self.build_dir, env=env)
            except OSError as e:
                raise SimError(f"cannot start {cmd[0]}: {e}") from None
            self.compile_log = (f"$ {' '.join(cmd)}\n{p.stdout}{p.stderr}"
                                f"[compile {time.time() - t0:.1f} s, status {p.returncode}]\n")
            (self.build_dir / "compile.log").write_text(self.compile_log, encoding="utf-8")
            if p.returncode != 0 or not self.executable.exists():
                raise SimError(f"{self.simulator} compile of {self.top} failed "
                               f"(status {p.returncode})", self.compile_log)
            self.compiled = True
        return self

    # -------------------------------------------------------------------- run
    def run_command(self, plusargs: dict | None = None, cwd=None) -> list[str]:
        cwd = pathlib.Path(cwd).resolve() if cwd else self.build_dir
        args = []
        for k, v in (plusargs or {}).items():
            if v is None or v is False:
                continue
            if v is True:
                args.append(f"+{k}")
                continue
            if isinstance(v, os.PathLike):
                p = pathlib.Path(v).resolve()
                try:                       # relative paths keep plusargs short and space-free
                    v = pathlib.Path(os.path.relpath(p, cwd)).as_posix()
                except ValueError:         # different drive on Windows
                    v = p.as_posix()
            text = str(v)
            if any(c.isspace() for c in text):
                raise ValueError(f"plusarg {k} contains whitespace: {text!r}")
            args.append(f"+{k}={text}")
        if self.simulator == "icarus":
            return ["vvp", "-n", _posix(self.executable)] + args
        return [str(self.executable)] + args

    def run(self, plusargs: dict | None = None, *, timeout: float = 300.0, log=None,
            cwd=None) -> Result:
        """Run the simulation and parse its output.

        plusargs  {name: value}; True gives a bare `+name`, None/False is skipped,
                  path objects are passed relative to the working directory
        timeout   wall-clock limit in seconds; an overrun is a failed Result
        log       file that receives the command and the complete output (appended)
        cwd       working directory of the simulator (default: the build directory)
        """
        self.compile()
        cwd = pathlib.Path(cwd).resolve() if cwd else self.build_dir
        cmd = self.run_command(plusargs, cwd)
        t0 = time.time()
        timed_out = False
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                               cwd=cwd, timeout=timeout)
            out, code = p.stdout + p.stderr, p.returncode
        except subprocess.TimeoutExpired as e:
            timed_out, code = True, None
            raw = (e.stdout or b"") + (e.stderr or b"")
            out = raw.decode(errors="replace") if isinstance(raw, bytes) else raw
        except OSError as e:
            raise SimError(f"cannot start {cmd[0]}: {e}") from None
        res = parse_log(out, code, timed_out)
        res.elapsed = time.time() - t0
        self.runs += 1
        if log:
            log = pathlib.Path(log)
            log.parent.mkdir(parents=True, exist_ok=True)
            with open(log, "a", encoding="utf-8", newline="\n") as f:
                f.write(f"$ {' '.join(cmd)}\n{out}"
                        f"[{'PASS' if res.passed else 'FAIL'} in {res.elapsed:.2f} s"
                        f"{'' if res.passed else ': ' + res.reason}]\n\n")
            res.log_path = str(log)
        return res
