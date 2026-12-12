"""Vector files: one hex word per line, most significant digit first.

This is the format `$readmemh` reads and `$fdisplay("%h")` writes, so the same
file works as stimulus for a BFM, as the expected stream of a scoreboard, and as
the recording a sink leaves behind. Words can have any width: values are plain
Python integers, and numpy arrays are accepted as input.

A stream file for `axis_source` / `axis_sink` holds `{tlast, tdata}` per line
(`write_stream`, `read_stream`). Other layouts are described by a list of
`(name, width)` pairs, most significant field first, exactly like a Verilog
concatenation (`pack_words`, `unpack_words`).
"""
from __future__ import annotations

import os
from typing import Iterable, Sequence

__all__ = [
    "hex_digits", "mask", "to_unsigned", "to_signed", "write_vectors", "read_vectors",
    "total_width", "pack_words", "unpack_words", "write_stream", "read_stream",
    "random_words",
]

Layout = Sequence[tuple[str, int]]


def hex_digits(width: int) -> int:
    """Number of hex digits in a word of `width` bits."""
    if width < 1:
        raise ValueError(f"width must be at least 1, got {width}")
    return (width + 3) // 4


def mask(width: int) -> int:
    """All-ones value of `width` bits."""
    if width < 1:
        raise ValueError(f"width must be at least 1, got {width}")
    return (1 << width) - 1


def _ints(values: Iterable) -> list[int]:
    """Plain Python ints from a list, tuple, generator or numpy array."""
    if hasattr(values, "tolist"):          # numpy array or scalar
        values = values.tolist()
        if not isinstance(values, list):
            values = [values]
    return [int(v) for v in values]


def to_unsigned(values: Iterable, width: int) -> list[int]:
    """Two's complement encoding: map signed integers to `width`-bit words."""
    lo, hi = -(1 << (width - 1)), (1 << width) - 1
    out = []
    for i, v in enumerate(_ints(values)):
        if not lo <= v <= hi:
            raise ValueError(f"item {i}: {v} does not fit in {width} bits")
        out.append(v & hi)
    return out


def to_signed(values: Iterable, width: int) -> list[int]:
    """Inverse of `to_unsigned`: read `width`-bit words as signed integers."""
    sign, full = 1 << (width - 1), 1 << width
    out = []
    for i, v in enumerate(_ints(values)):
        if not 0 <= v < full:
            raise ValueError(f"item {i}: {v} is not a {width}-bit word")
        out.append(v - full if v & sign else v)
    return out


def write_vectors(path, values: Iterable, width: int) -> int:
    """Write one `width`-bit word per line. Returns the number of words.

    Every value must already be in the range 0 .. 2**width - 1; use
    `to_unsigned` for signed data. An out-of-range value is an error, because
    silently truncating a test vector hides bugs.
    """
    digits, top = hex_digits(width), 1 << width
    vals = _ints(values)
    for i, v in enumerate(vals):
        if not 0 <= v < top:
            raise ValueError(f"item {i}: {v} does not fit in {width} unsigned bits")
    path = os.fspath(path)
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", newline="\n") as f:
        f.write("".join(f"{v:0{digits}x}\n" for v in vals))
    return len(vals)


def read_vectors(path, width: int | None = None, allow_x: bool = False) -> list:
    """Read a vector file. Returns a list of ints.

    Blank lines, `//` comments and `_` digit separators are accepted. A word with
    `x` or `z` digits (an uninitialised signal recorded by a simulator) raises
    ValueError, or becomes None when `allow_x` is set. With `width`, each word is
    checked against that width.
    """
    out = []
    with open(path) as f:
        for lineno, line in enumerate(f, 1):
            text = line.split("//", 1)[0].strip().replace("_", "")
            if not text:
                continue
            for tok in text.split():
                low = tok.lower()
                if any(c in "xz" for c in low):
                    if not allow_x:
                        raise ValueError(f"{path}:{lineno}: unknown value '{tok}'")
                    out.append(None)
                    continue
                try:
                    v = int(low, 16)
                except ValueError:
                    raise ValueError(f"{path}:{lineno}: not a hex word: '{tok}'") from None
                if width is not None and v >> width:
                    raise ValueError(f"{path}:{lineno}: '{tok}' does not fit in {width} bits")
                out.append(v)
    return out


def total_width(layout: Layout) -> int:
    """Sum of the field widths of a layout."""
    for name, w in layout:
        if w < 1:
            raise ValueError(f"field '{name}' has width {w}")
    return sum(w for _, w in layout)


def pack_words(layout: Layout, **columns) -> list[int]:
    """Concatenate fields into words. `layout` is most significant field first.

        pack_words([("we", 1), ("addr", 8), ("data", 16)], we=we, addr=addr, data=data)

    A column can be a sequence or a single int (used for every word).
    """
    names = [n for n, _ in layout]
    if set(columns) != set(names):
        raise ValueError(f"expected columns {names}, got {sorted(columns)}")
    seqs = {n: (None if isinstance(v, int) else _ints(v)) for n, v in columns.items()}
    lengths = {len(s) for s in seqs.values() if s is not None}
    if len(lengths) > 1:
        raise ValueError(f"columns have different lengths: {sorted(lengths)}")
    count = lengths.pop() if lengths else 1
    words = [0] * count
    for name, w in layout:
        col = seqs[name] if seqs[name] is not None else [int(columns[name])] * count
        top = 1 << w
        for i, v in enumerate(col):
            if not 0 <= v < top:
                raise ValueError(f"field '{name}', item {i}: {v} does not fit in {w} bits")
            words[i] = (words[i] << w) | v
    return words


def unpack_words(layout: Layout, words: Iterable) -> dict[str, list[int]]:
    """Split words into fields. Inverse of `pack_words`."""
    vals = _ints(words)
    width = total_width(layout)
    out = {}
    shift = width
    for name, w in layout:
        shift -= w
        m = (1 << w) - 1
        out[name] = [(v >> shift) & m for v in vals]
    for i, v in enumerate(vals):
        if v < 0 or v >> width:
            raise ValueError(f"item {i}: {v} does not fit in {width} bits")
    return out


def write_stream(path, data: Iterable, width: int, last: Iterable | None = None) -> int:
    """Write an AXI4-Stream vector file: `{tlast, tdata}` per line.

    `last` defaults to all zeros with a one on the final item.
    """
    vals = _ints(data)
    if last is None:
        lasts = [0] * len(vals)
        if lasts:
            lasts[-1] = 1
    else:
        lasts = _ints(last)
    if len(lasts) != len(vals):
        raise ValueError(f"{len(vals)} data items but {len(lasts)} tlast flags")
    words = pack_words([("last", 1), ("data", width)], last=lasts, data=vals) if vals else []
    return write_vectors(path, words, width + 1)


def read_stream(path, width: int) -> tuple[list[int], list[int]]:
    """Read a `{tlast, tdata}` file. Returns `(data, last)`."""
    f = unpack_words([("last", 1), ("data", width)], read_vectors(path, width + 1))
    return f["data"], f["last"]


def random_words(rng, count: int, width: int, corners: bool = True) -> list[int]:
    """`count` random `width`-bit words from a seeded generator.

    `rng` is a `numpy.random.Generator` or a `random.Random`. With `corners`,
    the classic troublemakers come first (all zeros, all ones, one, the top bit,
    the two alternating patterns, all ones but one), as far as `count` allows.
    """
    m = mask(width)
    if hasattr(rng, "getrandbits"):
        words = [rng.getrandbits(width) for _ in range(count)]
    else:
        nbytes = (width + 7) // 8
        raw = rng.bytes(nbytes * count)
        words = [int.from_bytes(raw[i * nbytes:(i + 1) * nbytes], "little") & m
                 for i in range(count)]
    if corners:
        alt = int("55" * ((width + 7) // 8), 16) & m
        fixed = [0, m, 1, 1 << (width - 1), alt, m ^ alt, m - 1, m >> 1]
        for i, v in enumerate(fixed[:count]):
            words[i] = v & m
    return words
