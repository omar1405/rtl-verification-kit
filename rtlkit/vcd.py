"""A minimal VCD reader, enough to plot or check a few signals of a testbench.

    waves = read_vcd("build/run.vcd", ["tb.clk", "tb.s_tvalid", "tb.s_tdata"])
    rows = sample_on_rising(waves, "tb.clk", ["tb.s_tvalid", "tb.s_tdata"])

Only scalar and vector `reg`/`wire` variables are handled, which is what Icarus
Verilog writes for `$dumpvars`. Values are ints, or None when any bit is x or z.
"""
from __future__ import annotations

__all__ = ["read_vcd", "sample_on_rising", "value_at"]


def _to_int(bits: str):
    low = bits.lower()
    if "x" in low or "z" in low:
        return None
    return int(low, 2)


def read_vcd(path, signals=None) -> dict:
    """Return {hierarchical name: [(time, value), ...]} in file order.

    `signals` limits the result to the given names (e.g. "tb.u_src.m_tvalid");
    a name that is not in the file raises KeyError. Times are in VCD time units.
    """
    scope: list[str] = []
    by_id: dict = {}             # VCD identifier code -> list of names
    names: set = set()
    with open(path) as f:
        tokens_iter = iter(f.read().split())
    for tok in tokens_iter:
        if tok == "$scope":
            next(tokens_iter)
            scope.append(next(tokens_iter))
        elif tok == "$upscope":
            scope.pop()
        elif tok == "$var":
            next(tokens_iter)                      # type
            next(tokens_iter)                      # width
            code = next(tokens_iter)
            name = ".".join(scope + [next(tokens_iter)])
            by_id.setdefault(code, []).append(name)
            names.add(name)
        elif tok == "$enddefinitions":
            break
    if signals is not None:
        missing = [s for s in signals if s not in names]
        if missing:
            raise KeyError(f"not in {path}: {missing}")
        wanted = set(signals)
    else:
        wanted = names
    waves = {n: [] for n in wanted}
    now = 0
    for tok in tokens_iter:
        c = tok[0]
        if c == "#":
            now = int(tok[1:])
        elif c in "01xXzZ":
            for n in by_id.get(tok[1:], ()):
                if n in waves:
                    waves[n].append((now, _to_int(c)))
        elif c in "bB":
            code = next(tokens_iter)
            for n in by_id.get(code, ()):
                if n in waves:
                    waves[n].append((now, _to_int(tok[1:])))
        elif c in "rR":
            next(tokens_iter)                      # real value: skipped
    return waves


def value_at(changes, time):
    """Value of one signal at `time`, given its (time, value) change list."""
    lo, hi = 0, len(changes)
    while lo < hi:                                 # last change with t <= time
        mid = (lo + hi) // 2
        if changes[mid][0] <= time:
            lo = mid + 1
        else:
            hi = mid
    return changes[lo - 1][1] if lo else None


def sample_on_rising(waves: dict, clock: str, signals) -> list[dict]:
    """Sample `signals` just before every rising edge of `clock`.

    This is what a flip-flop clocked by `clock` sees. Returns one dict per
    edge: {"time": t, name: value, ...}.
    """
    rows = []
    prev = None
    for t, v in waves[clock]:
        if v == 1 and prev == 0:
            row = {"time": t}
            for s in signals:
                row[s] = value_at(waves[s], t - 1)
            rows.append(row)
        prev = v
    return rows
