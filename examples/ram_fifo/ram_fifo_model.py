"""Golden model of ram_fifo: a FIFO delivers its input stream unchanged."""


def ram_fifo(data, last):
    """Returns (data, last) of the expected output stream."""
    return list(data), list(last)


def latency(out_reg=0):
    """Clocks from an input transfer to the earliest output transfer."""
    return 2 + (1 if out_reg else 0)


def capacity(depth, out_reg=0):
    """Items the FIFO can hold with the output stalled: RAM plus output stages."""
    return depth + 1 + (1 if out_reg else 0)
