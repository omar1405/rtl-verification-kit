"""Python model of the stall generator and of a source-to-sink link."""
import pytest

import rtlkit as rk


def bits(gen, n):
    return [gen.step() for _ in range(n)]


def test_reproducible_and_seed_dependent():
    a = bits(rk.StallGen(1, 0, 128), 500)
    assert a == bits(rk.StallGen(1, 0, 128), 500)
    assert a != bits(rk.StallGen(2, 0, 128), 500)
    assert a != bits(rk.StallGen(1, 1, 128), 500)


def test_known_sequence():
    # frozen values: hdl/stall_gen.v must change together with this model
    g = rk.StallGen(seed=11, global_seed=5, stall=128)
    assert g.rng == 0x98647C3A
    assert bits(g, 16) == [1, 0, 1, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0, 1, 1]


@pytest.mark.parametrize("p", [0, 16, 64, 128, 200, 255])
def test_probability(p):
    n = 40000
    frac = sum(bits(rk.StallGen(7, 3, p), n)) / n
    assert abs(frac - p / 256) < 0.01
    if p == 0:
        assert frac == 0


def test_zero_seed_is_legal():
    g = rk.StallGen(seed=0x5DEECE66, global_seed=0, stall=128)   # mixes to zero, forced to 1
    assert g.rng != 0 and 0 < sum(bits(g, 1000)) < 1000


def test_burst_holds_decisions():
    plain = bits(rk.StallGen(3, 0, 128, 0), 20000)
    burst = bits(rk.StallGen(3, 0, 128, 16), 20000)

    def mean_run(seq):
        runs, n = [], 1
        for a, b in zip(seq, seq[1:]):
            if a == b:
                n += 1
            else:
                runs.append(n)
                n = 1
        return sum(runs) / len(runs)

    assert 1.8 < mean_run(plain) < 2.2
    assert mean_run(burst) > 4 * mean_run(plain)
    assert abs(sum(burst) / len(burst) - 0.5) < 0.05
    assert bits(rk.StallGen(3, 0, 128, 1), 500) == plain[:500]     # burst 1 = no burst


def test_bad_probability():
    with pytest.raises(ValueError):
        rk.StallGen(stall=256)
    with pytest.raises(ValueError):
        rk.StallGen(stall=-1)


def test_link_without_stalls_moves_one_item_per_cycle():
    t = rk.axis_link_times(50, rk.StallGen(1), rk.StallGen(2))
    assert t == list(range(1, 51))
    assert rk.axis_link_times(0, rk.StallGen(1), rk.StallGen(2)) == []


def test_link_with_stalls():
    n = 2000
    t = rk.axis_link_times(n, rk.StallGen(11, 4, 64), rk.StallGen(22, 4, 128))
    assert len(t) == n and all(b > a for a, b in zip(t, t[1:]))
    # the sink is ready half of the time, so about two cycles per item at best
    assert 2.0 < t[-1] / n < 3.0
    assert t == rk.axis_link_times(n, rk.StallGen(11, 4, 64), rk.StallGen(22, 4, 128))
    assert t != rk.axis_link_times(n, rk.StallGen(11, 5, 64), rk.StallGen(22, 5, 128))


def test_link_gives_up():
    with pytest.raises(RuntimeError):
        rk.axis_link_times(10, rk.StallGen(1), rk.StallGen(2), max_cycles=5)
