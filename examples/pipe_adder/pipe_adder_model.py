"""Golden model of pipe_adder: m_tdata = a + b, with s_tdata = {b, a}."""


def pack_operands(a, b, w):
    """s_tdata words for operand lists a and b (W bits each)."""
    return [(int(y) << w) | int(x) for x, y in zip(a, b)]


def pipe_adder(data, last, w):
    """Returns (data, last) of the expected output stream: (W+1)-bit sums."""
    m = (1 << w) - 1
    return [(int(d) & m) + (int(d) >> w) for d in data], list(last)


LATENCY = 2      # clocks from an input transfer to the earliest output transfer
