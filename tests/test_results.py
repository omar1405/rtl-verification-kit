"""Parsing of TB_RESULT / TB_ERROR / TB_INFO lines into a verdict."""
import pytest

import rtlkit as rk

PASS = "TB_INFO: cycles=120\nTB_INFO: beats=100\nTB_RESULT: PASS checks=102 errors=0\n"


def test_pass():
    r = rk.parse_log(PASS)
    assert r.passed and r.reason == "" and r.checks == 102 and r.errors == 0
    assert r.info == {"cycles": 120, "beats": 100}
    assert r.expect_pass() is r
    with pytest.raises(AssertionError, match="a failure was expected"):
        r.expect_fail()


def test_fail_with_codes():
    log = ("TB_ERROR: sink: DATA_MISMATCH: beat 3 expected 0a actual 0b (t=100)\n"
           "TB_ERROR: sink: DATA_MISMATCH: beat 4 expected 0c actual 0d (t=110)\n"
           "TB_ERROR: link: VALID_DROP: tvalid went low before the transfer (t=120)\n"
           "TB_ERROR: something without a code\n"
           "TB_RESULT: FAIL checks=10 errors=4\n")
    r = rk.parse_log(log)
    assert not r.passed and r.errors == 4 and r.checks == 10
    assert dict(r.codes) == {"DATA_MISMATCH": 2, "VALID_DROP": 1, "ERROR": 1}
    assert r.error_lines[0].startswith("sink: DATA_MISMATCH: beat 3")
    assert "4 error(s); first: sink: DATA_MISMATCH: beat 3" in r.reason
    assert r.expect_fail("DATA_MISMATCH", "VALID_DROP") is r
    with pytest.raises(AssertionError, match="LAST_MISMATCH"):
        r.expect_fail("LAST_MISMATCH")
    with pytest.raises(AssertionError, match="simulation failed"):
        r.expect_pass()


def test_summary_counts_unprinted_errors():
    log = "TB_ERROR: sink: DATA_MISMATCH: beat 0\nTB_RESULT: FAIL checks=400 errors=400\n"
    r = rk.parse_log(log)
    assert r.errors == 400 and r.codes["DATA_MISMATCH"] == 1


def test_no_result_line_is_a_failure():
    r = rk.parse_log("hello\nsome output\n")
    assert not r.passed and "no TB_RESULT line" in r.reason and r.errors == 1
    assert not rk.parse_log("").passed


def test_error_line_overrides_a_pass_summary():
    # a BFM printed an error but the testbench forgot to add its counter
    r = rk.parse_log("TB_ERROR: src: FILE_OPEN: cannot read x.hex\nTB_RESULT: PASS checks=0 errors=0\n")
    assert not r.passed and r.errors == 1 and r.codes["FILE_OPEN"] == 1


def test_any_fail_line_wins():
    r = rk.parse_log("TB_RESULT: PASS checks=5 errors=0\nTB_RESULT: FAIL checks=0 errors=1\n")
    assert not r.passed and r.checks == 5 and r.errors == 1


def test_exit_status_and_timeout():
    r = rk.parse_log(PASS, returncode=3)
    assert not r.passed and "exit status 3" in r.reason
    r = rk.parse_log(PASS, returncode=None, timed_out=True)
    assert not r.passed and r.timed_out and "timeout" in r.reason


def test_info_values():
    r = rk.parse_log("TB_INFO: a=5 b=0x10 name=fifo\nTB_INFO: sink_note=more\nTB_RESULT: PASS checks=1 errors=0")
    assert r.info == {"a": 5, "b": 16, "name": "fifo", "sink_note": "more"}


def test_lines_must_start_the_line():
    r = rk.parse_log("note: TB_ERROR: not at the start\n  TB_RESULT: PASS checks=1 errors=0  \n")
    assert r.passed and not r.error_lines           # leading spaces are fine, a prefix is not


def test_tail():
    r = rk.parse_log("\n".join(f"line {i}" for i in range(100)))
    assert r.tail(3) == "line 97\nline 98\nline 99"
