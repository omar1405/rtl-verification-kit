"""Golden model of skid_buffer: the output stream is the input stream."""


def skid_buffer(data, last):
    """Returns (data, last) of the expected output stream."""
    return list(data), list(last)


LATENCY = 1      # clocks from an input transfer to the earliest output transfer
