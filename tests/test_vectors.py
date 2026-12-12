"""Vector files: round trips at every width, error handling, field packing."""
import random

import numpy as np
import pytest

import rtlkit as rk


def test_hex_digits():
    assert [rk.hex_digits(w) for w in (1, 4, 5, 8, 9, 64, 65)] == [1, 1, 2, 2, 3, 16, 17]
    with pytest.raises(ValueError):
        rk.hex_digits(0)


@pytest.mark.parametrize("width", list(range(1, 70)) + [127, 128, 129, 255, 256, 257, 1000])
def test_round_trip_every_width(tmp_path, width):
    rng = random.Random(width)
    values = rk.random_words(rng, 40, width)
    assert max(values) == rk.mask(width) and min(values) == 0
    path = tmp_path / "v.hex"
    assert rk.write_vectors(path, values, width) == 40
    lines = path.read_text().splitlines()
    assert len(lines) == 40 and all(len(line) == rk.hex_digits(width) for line in lines)
    assert rk.read_vectors(path, width) == values
    assert rk.read_vectors(path) == values


def test_numpy_input(tmp_path):
    arr = np.arange(0, 300, 7, dtype=np.uint16)
    rk.write_vectors(tmp_path / "a.hex", arr, 9)
    assert rk.read_vectors(tmp_path / "a.hex", 9) == arr.tolist()
    wide = np.array([1 << 100, (1 << 127) + 5], dtype=object)
    rk.write_vectors(tmp_path / "b.hex", wide, 128)
    assert rk.read_vectors(tmp_path / "b.hex", 128) == [int(v) for v in wide]
    rk.write_vectors(tmp_path / "c.hex", np.int64(5), 4)          # a numpy scalar
    assert rk.read_vectors(tmp_path / "c.hex") == [5]


def test_empty_file(tmp_path):
    assert rk.write_vectors(tmp_path / "e.hex", [], 8) == 0
    assert rk.read_vectors(tmp_path / "e.hex") == []
    assert rk.write_stream(tmp_path / "s.hex", [], 8) == 0
    assert rk.read_stream(tmp_path / "s.hex", 8) == ([], [])


def test_write_creates_directories(tmp_path):
    rk.write_vectors(tmp_path / "a" / "b" / "v.hex", [1], 8)
    assert (tmp_path / "a" / "b" / "v.hex").read_text() == "01\n"


@pytest.mark.parametrize("bad", [256, -1, 1 << 40])
def test_out_of_range_is_an_error(tmp_path, bad):
    with pytest.raises(ValueError, match="item 1"):
        rk.write_vectors(tmp_path / "v.hex", [0, bad], 8)


def test_signed_conversion():
    assert rk.to_unsigned([-1, -128, 127, 0], 8) == [255, 128, 127, 0]
    assert rk.to_signed([255, 128, 127, 0], 8) == [-1, -128, 127, 0]
    rng = random.Random(3)
    for width in (1, 2, 7, 33, 64, 200):
        vals = [rng.randrange(-(1 << (width - 1)), 1 << (width - 1)) for _ in range(50)]
        assert rk.to_signed(rk.to_unsigned(vals, width), width) == vals
    with pytest.raises(ValueError):
        rk.to_unsigned([-129], 8)
    with pytest.raises(ValueError):
        rk.to_signed([256], 8)


def test_read_accepts_comments_and_separators(tmp_path):
    p = tmp_path / "v.hex"
    p.write_text("// header\n\n0a\nFF // trailing\n  1_2  \n3 4\n")
    assert rk.read_vectors(p) == [0x0A, 0xFF, 0x12, 3, 4]


def test_read_unknown_values(tmp_path):
    p = tmp_path / "v.hex"
    p.write_text("0a\nxx\n1z\n0b\n")
    with pytest.raises(ValueError, match=":2:"):
        rk.read_vectors(p)
    assert rk.read_vectors(p, allow_x=True) == [0x0A, None, None, 0x0B]


def test_read_rejects_garbage_and_wide_words(tmp_path):
    p = tmp_path / "v.hex"
    p.write_text("0a\nhello\n")
    with pytest.raises(ValueError, match="not a hex word"):
        rk.read_vectors(p)
    p.write_text("0a\n1ff\n")
    with pytest.raises(ValueError, match="does not fit in 8 bits"):
        rk.read_vectors(p, 8)
    assert rk.read_vectors(p, 9) == [0x0A, 0x1FF]


def test_pack_and_unpack_fields():
    layout = [("we", 1), ("addr", 6), ("data", 9)]
    assert rk.total_width(layout) == 16
    words = rk.pack_words(layout, we=[1, 0], addr=[0x3F, 1], data=[0x1FF, 2])
    assert words == [0xFFFF, (1 << 9) | 2]
    assert rk.unpack_words(layout, words) == {"we": [1, 0], "addr": [0x3F, 1], "data": [0x1FF, 2]}
    assert rk.pack_words(layout, we=1, addr=[1, 2, 3], data=0) == [0x8200, 0x8400, 0x8600]
    rng = random.Random(1)
    wide = [("a", 70), ("b", 1), ("c", 33)]
    cols = {n: rk.random_words(rng, 25, w) for n, w in wide}
    assert rk.unpack_words(wide, rk.pack_words(wide, **cols)) == cols


def test_pack_errors():
    layout = [("a", 4), ("b", 4)]
    with pytest.raises(ValueError, match="expected columns"):
        rk.pack_words(layout, a=[1])
    with pytest.raises(ValueError, match="different lengths"):
        rk.pack_words(layout, a=[1, 2], b=[1])
    with pytest.raises(ValueError, match="field 'b', item 1"):
        rk.pack_words(layout, a=[1, 2], b=[1, 16])
    with pytest.raises(ValueError):
        rk.unpack_words(layout, [256])
    with pytest.raises(ValueError):
        rk.total_width([("a", 0)])


def test_stream_files(tmp_path):
    p = tmp_path / "s.hex"
    rk.write_stream(p, [1, 2, 3], 8)
    assert p.read_text() == "001\n002\n103\n"          # tlast defaults to the final item
    assert rk.read_stream(p, 8) == ([1, 2, 3], [0, 0, 1])
    rk.write_stream(p, [0xFFFF, 0], 16, [1, 0])
    assert p.read_text() == "1ffff\n00000\n"
    assert rk.read_stream(p, 16) == ([0xFFFF, 0], [1, 0])
    with pytest.raises(ValueError, match="tlast"):
        rk.write_stream(p, [1, 2], 8, [1])
    for width in (1, 3, 4, 63, 64, 130):
        data = rk.random_words(random.Random(width), 30, width)
        last = [i % 3 == 0 for i in range(30)]
        rk.write_stream(p, data, width, last)
        assert rk.read_stream(p, width) == (data, [int(v) for v in last])


def test_random_words():
    a = rk.random_words(random.Random(5), 100, 37)
    assert a == rk.random_words(random.Random(5), 100, 37)
    assert a != rk.random_words(random.Random(6), 100, 37)
    assert all(0 <= v < (1 << 37) for v in a)
    assert a[:4] == [0, (1 << 37) - 1, 1, 1 << 36]
    b = rk.random_words(np.random.default_rng(5), 100, 37)
    assert b == rk.random_words(np.random.default_rng(5), 100, 37)
    assert all(0 <= v < (1 << 37) for v in b) and len(set(b)) > 90
    assert rk.random_words(random.Random(1), 3, 1) == [0, 1, 1]
    plain = rk.random_words(random.Random(5), 50, 8, corners=False)
    assert plain == [random.Random(5).getrandbits(8)] + plain[1:]
