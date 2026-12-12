"""compare(): verdicts, indices, hints and the text a person reads."""
import numpy as np

import rtlkit as rk


def test_equal_streams():
    d = rk.compare([1, 2, 3], [1, 2, 3], quiet=True)
    assert d and d.ok and d.first is None and d.mismatches == 0
    assert "3 items match" in d.text
    assert rk.compare([], [], quiet=True)


def test_single_mismatch_is_located(capsys):
    exp = list(range(50))
    act = list(exp)
    act[17] ^= 0x24
    d = rk.compare(exp, act, width=8, name="m_tdata")
    assert not d and d.first == 17 and d.mismatches == 1 and d.indices == [17]
    out = capsys.readouterr().out
    assert out.strip() == d.text
    assert ">> [17] expected 0x11   actual 0x35   xor 0x24 (bits 2,5)" in d.text
    assert "[15] expected 0x0f" in d.text and "[19] expected 0x13" in d.text
    assert "m_tdata: MISMATCH, 1 of 50 compared items differ" in d.text


def test_quiet_prints_nothing(capsys):
    assert not rk.compare([1], [2], quiet=True)
    assert capsys.readouterr().out == ""
    assert rk.compare([1], [1])
    assert capsys.readouterr().out == ""            # a match is not reported either


def test_length_mismatch():
    d = rk.compare([1, 2, 3, 4], [1, 2], width=4, quiet=True)
    assert not d and d.first == 2 and d.mismatches == 0
    assert "missing: 2 items; first missing is [2] 0x3" in d.text
    d = rk.compare([1, 2], [1, 2, 9], width=4, quiet=True)
    assert not d and d.first == 2
    assert "extra: 1 items; first extra is [2] 0x9" in d.text


def test_dropped_and_inserted_hints():
    exp = list(range(100, 160))
    dropped = exp[:20] + exp[21:]
    d = rk.compare(exp, dropped, quiet=True)
    assert d.first == 20 and "item 20 looks dropped" in d.hint and "hint:" in d.text
    inserted = exp[:30] + [7] + exp[30:]
    d = rk.compare(exp, inserted, quiet=True)
    assert d.first == 30 and "inserted at 30" in d.hint
    scrambled = [v ^ 1 for v in exp]
    assert rk.compare(exp, scrambled, quiet=True).hint == ""


def test_report_is_capped():
    exp = [0] * 200
    act = [1] * 200
    d = rk.compare(exp, act, max_report=3, context=0, quiet=True)
    assert d.mismatches == 200 and len(d.indices) == 64
    assert d.text.count(">>") == 3
    assert "and 197 more mismatches (last at index 199)" in d.text


def test_fields_are_decoded():
    layout = [("last", 1), ("data", 8)]
    d = rk.compare([0x1AB], [0x0AB], fields=layout, quiet=True)
    assert "expected last=0x1 data=0xab   actual last=0x0 data=0xab" in d.text
    assert "bits 8" in d.text


def test_unknown_values():
    d = rk.compare([1, 2, 3], [1, None, 3], width=8, quiet=True)
    assert not d and d.first == 1 and "actual x" in d.text
    assert rk.compare([None], [None], quiet=True)


def test_numpy_and_wide_values():
    a = np.array([1, 2, 3], dtype=np.uint8)
    assert rk.compare(a, [1, 2, 3], quiet=True)
    assert not rk.compare(a, np.array([1, 2, 4]), quiet=True)
    big = [1 << 200, (1 << 200) + 1]
    d = rk.compare(big, [big[0], big[1] ^ (1 << 199)], width=201, quiet=True)
    assert d.first == 1 and "bits 199" in d.text


def test_bit_run_formatting():
    d = rk.compare([0], [0b1110_1001], quiet=True)
    assert "(bits 0,3,5-7)" in d.text
