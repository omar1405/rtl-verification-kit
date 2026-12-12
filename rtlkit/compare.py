"""Compare two streams and print a diff a person can read.

    diff = compare(expected, actual, width=16, name="m_tdata")
    if not diff:
        ...            # diff.text was printed; diff.first is the first bad index

The report shows the first mismatches with a few items of context, the bits that
differ, and a hint when the actual stream looks like the expected one with an
item dropped or duplicated (the usual result of a handshake bug).
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from .vectors import hex_digits, total_width, unpack_words

__all__ = ["compare", "Diff"]


@dataclass
class Diff:
    """Result of `compare`. Truthy when the streams are identical."""
    ok: bool
    name: str
    n_expected: int
    n_actual: int
    mismatches: int                 # differing positions within the common length
    first: int | None               # index of the first difference (or of the length mismatch)
    indices: list[int] = field(default_factory=list)   # first differing positions (capped)
    hint: str = ""
    text: str = ""

    def __bool__(self) -> bool:
        return self.ok


def _fmt(v, width, layout):
    if v is None:
        return "x"
    if layout:
        f = unpack_words(layout, [v])
        return " ".join(f"{n}={f[n][0]:#x}" for n, _ in layout)
    if width:
        return f"0x{v:0{hex_digits(width)}x}"
    return f"{v:#x}"


def _bits(x: int) -> str:
    """Compact list of set bit positions: '0,3,7-9'."""
    pos = [i for i in range(x.bit_length()) if (x >> i) & 1]
    runs, start, prev = [], None, None
    for p in pos:
        if start is None:
            start = prev = p
        elif p == prev + 1:
            prev = p
        else:
            runs.append((start, prev))
            start = prev = p
    if start is not None:
        runs.append((start, prev))
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


def _shift_hint(exp, act, i):
    """Does the tail line up again if one item was dropped or inserted at i?"""
    tail = 8                       # items that must agree before we call it a shift
    if len(exp) - i > tail and act[i:i + tail] == exp[i + 1:i + 1 + tail]:
        return f"actual[{i}:] matches expected[{i + 1}:]: item {i} looks dropped"
    if len(act) - i > tail and act[i + 1:i + 1 + tail] == exp[i:i + tail]:
        return f"actual[{i + 1}:] matches expected[{i}:]: an extra item was inserted at {i}"
    return ""


def compare(expected: Iterable, actual: Iterable, *, width: int | None = None,
            name: str = "stream", fields: Sequence[tuple[str, int]] | None = None,
            context: int = 2, max_report: int = 4, quiet: bool = False,
            file=None) -> Diff:
    """Compare `actual` against `expected` item by item.

    width       word width in bits, for zero-padded hex output
    fields      optional layout [(name, width), ...] (most significant first);
                words are then printed field by field
    context     items shown before and after each reported mismatch
    max_report  number of mismatches shown in detail
    quiet       do not print; the report is still in the returned `Diff.text`

    Items may be None (an unknown value read with `allow_x`); None only equals None.
    """
    exp = [None if v is None else int(v) for v in (expected.tolist() if hasattr(expected, "tolist") else expected)]
    act = [None if v is None else int(v) for v in (actual.tolist() if hasattr(actual, "tolist") else actual)]
    if fields and width is None:
        width = total_width(fields)
    common = min(len(exp), len(act))
    bad = [i for i in range(common) if exp[i] != act[i]]
    ok = not bad and len(exp) == len(act)
    first = bad[0] if bad else (common if len(exp) != len(act) else None)
    lines = []
    hint = ""
    if ok:
        lines.append(f"{name}: OK, {len(exp)} items match")
    else:
        lines.append(f"{name}: MISMATCH, {len(bad)} of {common} compared items differ "
                     f"(expected {len(exp)} items, got {len(act)})")
        shown_upto = -1
        for i in bad[:max_report]:
            lo, hi = max(i - context, shown_upto + 1, 0), min(i + context, common - 1)
            if lo > shown_upto + 1 and shown_upto >= 0:
                lines.append("        ...")
            for j in range(lo, hi + 1):
                e, a = _fmt(exp[j], width, fields), _fmt(act[j], width, fields)
                if exp[j] != act[j]:
                    extra = ""
                    if exp[j] is not None and act[j] is not None:
                        x = exp[j] ^ act[j]
                        extra = f"   xor {x:#x} (bits {_bits(x)})"
                    lines.append(f"  >> [{j}] expected {e}   actual {a}{extra}")
                else:
                    lines.append(f"     [{j}] expected {e}   actual {a}")
            shown_upto = hi
        if len(bad) > max_report:
            lines.append(f"  ... and {len(bad) - max_report} more mismatches "
                         f"(last at index {bad[-1]})")
        if len(exp) > len(act):
            lines.append(f"  missing: {len(exp) - len(act)} items; first missing is "
                         f"[{len(act)}] {_fmt(exp[len(act)], width, fields)}")
        elif len(act) > len(exp):
            lines.append(f"  extra: {len(act) - len(exp)} items; first extra is "
                         f"[{len(exp)}] {_fmt(act[len(exp)], width, fields)}")
        if bad:
            hint = _shift_hint(exp, act, bad[0])
            if hint:
                lines.append(f"  hint: {hint}")
    text = "\n".join(lines)
    if not quiet and not ok:
        print(text, file=file or sys.stdout)
    return Diff(ok=ok, name=name, n_expected=len(exp), n_actual=len(act),
                mismatches=len(bad), first=first, indices=bad[:64], hint=hint, text=text)
