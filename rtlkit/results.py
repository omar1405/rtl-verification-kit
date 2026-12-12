"""Parse the lines a testbench prints through `hdl/tb_report.vh` and the BFMs.

    TB_ERROR: <who>: <CODE>: <text>      one per detected error
    TB_INFO: <key>=<value>               numbers the test wants back
    TB_RESULT: PASS checks=<n> errors=0  exactly one summary line per run
    TB_RESULT: FAIL checks=<n> errors=<n>

A run passes only if the simulator exits with status 0, a PASS summary line is
present, there is no FAIL summary line and there is no TB_ERROR line. A
simulation that dies, hangs or forgets to report therefore counts as a failure.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

__all__ = ["Result", "parse_log"]

_ERROR = re.compile(r"^TB_ERROR:\s*(.*)$")
_ERROR_PARTS = re.compile(r"^(?P<who>[^:\s]+):\s*(?P<code>[A-Z][A-Z0-9_]*):?\s*(?P<text>.*)$")
_INFO = re.compile(r"^TB_INFO:\s*(.*)$")
_RESULT = re.compile(r"^TB_RESULT:\s*(PASS|FAIL)\b(.*)$")
_KV = re.compile(r"([A-Za-z_][A-Za-z0-9_.]*)=(\S+)")


def _value(text: str):
    try:
        return int(text, 0)
    except ValueError:
        return text


@dataclass
class Result:
    """Outcome of one simulation run."""
    passed: bool
    reason: str = ""                       # why it failed, in a few words
    checks: int = 0                        # value of checks= on the summary line
    errors: int = 0                        # larger of errors= and the TB_ERROR line count
    error_lines: list = field(default_factory=list)
    codes: Counter = field(default_factory=Counter)   # error code -> number of TB_ERROR lines
    info: dict = field(default_factory=dict)          # TB_INFO key -> int (or str)
    returncode: int | None = 0
    timed_out: bool = False
    log: str = ""                          # full simulator output
    log_path: str | None = None
    elapsed: float = 0.0

    def tail(self, lines: int = 25) -> str:
        """Last lines of the simulator output, for error messages."""
        return "\n".join(self.log.splitlines()[-lines:])

    def expect_pass(self) -> "Result":
        """Raise AssertionError unless the run passed."""
        if not self.passed:
            raise AssertionError(f"simulation failed: {self.reason}\n{self.tail()}")
        return self

    def expect_fail(self, *codes: str) -> "Result":
        """Raise AssertionError unless the run failed with every given error code.

        Used for tests that feed a broken design or a broken stimulus to the
        checkers: the run must fail, and for the stated reason.
        """
        if self.passed:
            raise AssertionError("simulation passed but a failure was expected\n" + self.tail())
        missing = [c for c in codes if self.codes.get(c, 0) == 0]
        if missing:
            raise AssertionError(f"simulation failed, but without the expected error code(s) "
                                 f"{missing}; got {dict(self.codes)}: {self.reason}\n{self.tail()}")
        return self


def parse_log(text: str, returncode: int | None = 0, timed_out: bool = False) -> Result:
    """Build a `Result` from simulator output."""
    res = Result(passed=False, returncode=returncode, timed_out=timed_out, log=text)
    verdicts = []
    summary_errors = 0
    for raw in text.splitlines():
        line = raw.strip()
        m = _ERROR.match(line)
        if m:
            res.error_lines.append(m.group(1))
            p = _ERROR_PARTS.match(m.group(1))
            res.codes[p.group("code") if p else "ERROR"] += 1
            continue
        m = _INFO.match(line)
        if m:
            for k, v in _KV.findall(m.group(1)):
                res.info[k] = _value(v)
            continue
        m = _RESULT.match(line)
        if m:
            verdicts.append(m.group(1))
            kv = {k: _value(v) for k, v in _KV.findall(m.group(2))}
            if isinstance(kv.get("checks"), int):
                res.checks += kv["checks"]
            if isinstance(kv.get("errors"), int):
                summary_errors += kv["errors"]
    res.errors = max(summary_errors, len(res.error_lines))
    if timed_out:
        res.reason = "simulator killed: wall-clock timeout"
    elif returncode not in (0, None):
        res.reason = f"simulator exit status {returncode}"
    elif not verdicts:
        res.reason = "no TB_RESULT line (the simulation died or never reported)"
    elif "FAIL" in verdicts or res.errors:
        first = res.error_lines[0] if res.error_lines else "FAIL reported without a TB_ERROR line"
        res.reason = f"{res.errors} error(s); first: {first}"
    else:
        res.passed = True
    if not res.passed and res.errors == 0:
        res.errors = 1
    return res
