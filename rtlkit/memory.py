"""Operation files for `hdl/mem_port_bfm.v`, with a dictionary as the RAM model.

    ops = [("w", 3, 0x55), ("r", 3), ("r", 9)]
    words, reads = mem_ops(ops, aw=6, dw=8)
    write_vectors("ops.hex", words, mem_width(6, 8))

Each word is {we, check, addr, data}. A read of an address that was written
before gets check=1 and the stored value as expected data; a read of an address
that was never written gets check=0, because a real RAM returns anything there.
"""
from __future__ import annotations

from .vectors import pack_words

__all__ = ["mem_layout", "mem_width", "mem_ops"]


def mem_layout(aw: int, dw: int):
    """Field layout of one operation word, most significant field first."""
    return [("we", 1), ("check", 1), ("addr", aw), ("data", dw)]


def mem_width(aw: int, dw: int) -> int:
    """Width in bits of one operation word."""
    return 2 + aw + dw


def mem_ops(ops, aw: int, dw: int, init: dict | None = None):
    """Translate ("w", addr, data) / ("r", addr) tuples into operation words.

    Returns `(words, reads)`: the words for the BFM, and for every read, in
    order, the value a correct RAM returns (None where it is undefined).
    `init` gives known initial contents as {addr: data}.
    """
    ram = dict(init or {})
    we, check, addr, data, reads = [], [], [], [], []
    for n, op in enumerate(ops):
        kind, a = op[0], int(op[1])
        if not 0 <= a < (1 << aw):
            raise ValueError(f"operation {n}: address {a} does not fit in {aw} bits")
        if kind == "w":
            d = int(op[2])
            if not 0 <= d < (1 << dw):
                raise ValueError(f"operation {n}: data {d} does not fit in {dw} bits")
            ram[a] = d
            we.append(1)
            check.append(0)
            data.append(d)
        elif kind == "r":
            known = a in ram
            we.append(0)
            check.append(int(known))
            data.append(ram[a] if known else 0)
            reads.append(ram.get(a))
        else:
            raise ValueError(f"operation {n}: kind must be 'w' or 'r', got {kind!r}")
        addr.append(a)
    words = pack_words(mem_layout(aw, dw), we=we, check=check, addr=addr, data=data) if ops else []
    return words, reads
