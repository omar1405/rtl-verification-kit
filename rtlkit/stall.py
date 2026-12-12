"""Bit-exact Python model of `hdl/stall_gen.v` and of a source-to-sink link.

The BFMs draw their stalls from a seeded xorshift32 generator. Because the
sequence is reproducible, the cycle on which every beat of a direct
`axis_source` -> `axis_sink` connection is transferred can be predicted here,
and the kit's own regression checks the simulators against it.
"""
from __future__ import annotations

__all__ = ["StallGen", "axis_link_times"]

_M = 0xFFFFFFFF


def _xorshift32(x: int) -> int:
    x ^= (x << 13) & _M
    x ^= x >> 17
    x ^= (x << 5) & _M
    return x


class StallGen:
    """Model of one `stall_gen` instance.

    seed         the SEED parameter (or +<NAME>_seed)
    global_seed  the +seed plusarg (0 when absent)
    stall        0..255, stall probability in units of 1/256
    burst        0/1: a new decision every cycle; N > 1: held for 1..N cycles
    """

    def __init__(self, seed: int = 1, global_seed: int = 0, stall: int = 0, burst: int = 0):
        if not 0 <= stall <= 255:
            raise ValueError(f"stall probability {stall} is outside 0..255")
        x = (seed ^ (global_seed * 0x9E3779B1) ^ 0x5DEECE66) & _M
        if x == 0:
            x = 1
        for _ in range(8):
            x = _xorshift32(x)
        self.rng = x
        self.p_stall = stall
        self.p_burst = burst
        self.run = 0
        self.stall = 0          # value of the `stall` output right now

    def step(self) -> int:
        """Advance one clock edge. Returns `stall` as it is after the edge."""
        r = self.rng
        self.rng = _xorshift32(r)
        if self.run == 0:
            self.stall = int(((r >> 8) & 0xFF) < self.p_stall)
            self.run = ((r >> 16) % self.p_burst) if self.p_burst > 1 else 0
        else:
            self.run -= 1
        return self.stall


def axis_link_times(n_items: int, source: StallGen, sink: StallGen,
                    rst_cycles: int = 8, max_cycles: int = 10_000_000) -> list[int]:
    """Cycle number of every transfer when `axis_source` drives `axis_sink` directly.

    Cycle 0 is the first clock edge at which the BFMs see reset low; this is the
    number the BFMs write to their time files. `rst_cycles` is the RST_CYCLES
    parameter of `clk_rst_gen`.
    """
    times = []
    valid = ready = 0
    idx = 0
    edge = 0
    while len(times) < n_items:
        edge += 1
        if edge > max_cycles:
            raise RuntimeError(f"no end after {max_cycles} cycles")
        src_stall, sink_stall = source.stall, sink.stall      # values before the edge
        source.step()
        sink.step()
        if edge <= rst_cycles:                                # the BFMs still see reset
            valid = ready = 0
            idx = 0
            continue
        if valid and ready:
            times.append(edge - rst_cycles - 1)
        if not valid or ready:
            if idx < n_items and not src_stall:
                valid = 1
                idx += 1
            else:
                valid = 0
        ready = 0 if sink_stall else 1
    return times
