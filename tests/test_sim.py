"""Sim: command lines, tool discovery, and real Icarus runs of tiny testbenches."""
import pathlib
import re
import shutil

import pytest

import rtlkit as rk
from rtlkit import sim as simmod

HAVE_ICARUS = bool(shutil.which("iverilog") and shutil.which("vvp"))
needs_icarus = pytest.mark.skipif(not HAVE_ICARUS, reason="Icarus Verilog is not installed")

TB = """
`timescale 1ns/1ps
module tb;
    parameter N = 3;
    parameter WIDE = 64'd0;
    parameter NAME = "none";
    integer mode;
    initial begin
        mode = 0;
        if ($value$plusargs("mode=%d", mode)) begin end
        $display("TB_INFO: n=%0d mode=%0d name=%0s", N, mode, NAME);
        $display("TB_INFO: wide_ok=%0d", WIDE == 64'hDEADBEEF12345678);
`ifdef EXTRA
        $display("TB_INFO: extra=%0d", `EXTRA);
`endif
        if ($test$plusargs("flag")) $display("TB_INFO: flag=1");
        if (mode == 1) $display("TB_ERROR: tb: CHECK_FAILED: asked to fail");
        if (mode == 2) $finish;                 // dies without a verdict
        if (mode == 3) forever #10 mode = 3;    // hangs
        if (mode == 1) $display("TB_RESULT: FAIL checks=1 errors=1");
        else           $display("TB_RESULT: PASS checks=1 errors=0");
        $finish;
    end
endmodule
"""


@pytest.fixture(autouse=True)
def fresh_status_cache():
    simmod._status_cache.clear()
    yield
    simmod._status_cache.clear()


def test_literals():
    lit = simmod._literal
    assert lit(5) == "5" and lit(-3) == "-3" and lit(True) == "1" and lit(False) == "0"
    assert lit(0xDEADBEEF12345678) == "64'hdeadbeef12345678"
    assert lit(1 << 31) == "32'h80000000"
    assert lit("src") == '"src"'
    assert lit(pathlib.PurePosixPath("a/b.hex")) == '"a/b.hex"'
    assert lit(2.5) == "2.5"
    with pytest.raises(ValueError):
        lit('say "hi"')
    with pytest.raises(ValueError):
        lit(-(1 << 40))


def test_compile_commands(tmp_path):
    s = rk.Sim("tb", [tmp_path / "a.v", tmp_path / "tb.v"], build_dir=tmp_path / "b",
               include_dirs=[tmp_path / "inc"], params={"DW": 16, "NAME": "x"},
               defines={"BUG": 2, "FAST": None}, compile_args=["-Wall"])
    cmd = s.compile_command()
    assert cmd[:4] == ["iverilog", "-g2005", "-s", "tb"]
    assert "-Ptb.DW=16" in cmd and '-Ptb.NAME="x"' in cmd
    assert "-DBUG=2" in cmd and "-DFAST" in cmd and "-Wall" in cmd
    assert f"-I{(tmp_path / 'inc').as_posix()}" in cmd
    assert cmd[-1] == (tmp_path / "tb.v").as_posix()
    assert s.executable == tmp_path / "b" / "tb.vvp"

    v = rk.Sim("tb", [tmp_path / "tb.v"], simulator="verilator", build_dir=tmp_path / "b",
               params={"DW": 16}, defines={"BUG": 2})
    cmd = v.compile_command()
    assert {"--binary", "--timing", "--top-module", "-GDW=16", "-DBUG=2"} <= set(cmd)
    assert v.executable.parent == tmp_path / "b" / "obj_dir" and v.executable.stem == "Vtb"


def test_run_command_plusargs(tmp_path):
    s = rk.Sim("tb", [tmp_path / "tb.v"], build_dir=tmp_path / "b")
    cmd = s.run_command({"seed": 7, "flag": True, "off": False, "none": None, "name": "abc",
                         "file": tmp_path / "work" / "in.hex"}, cwd=tmp_path / "work")
    assert cmd[:2] == ["vvp", "-n"]
    assert cmd[3:] == ["+seed=7", "+flag", "+name=abc", "+file=in.hex"]
    cmd = s.run_command({"file": tmp_path / "other" / "in.hex"}, cwd=tmp_path / "work")
    assert cmd[-1] == "+file=../other/in.hex"
    with pytest.raises(ValueError, match="whitespace"):
        s.run_command({"msg": "two words"})


def test_unknown_simulator():
    with pytest.raises(ValueError):
        rk.Sim("tb", [], simulator="modelsim")
    with pytest.raises(ValueError):
        rk.simulator_status("modelsim")


def test_missing_icarus_is_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(simmod.shutil, "which", lambda name: None)
    ok, msg = rk.simulator_status("icarus")
    assert not ok and "iverilog" in msg and "vvp" in msg
    with pytest.raises(rk.SimulatorUnavailable, match="Icarus Verilog not found"):
        rk.Sim("tb", [tmp_path / "tb.v"], build_dir=tmp_path).compile()


@pytest.mark.parametrize("present, expect", [
    (set(), "verilator not found"),
    ({"verilator", "verilator_bin", "make"}, "no C++ compiler"),
    ({"verilator", "verilator_bin", "g++"}, "no make"),
])
def test_missing_verilator_pieces_are_named(monkeypatch, tmp_path, present, expect):
    monkeypatch.delenv("CXX", raising=False)
    monkeypatch.setattr(simmod.shutil, "which",
                        lambda name: f"/usr/bin/{name}" if name in present else None)
    ok, msg = rk.simulator_status("verilator")
    assert not ok and expect in msg
    with pytest.raises(rk.SimulatorUnavailable, match=re.escape(expect)):
        rk.Sim("tb", [tmp_path / "tb.v"], simulator="verilator", build_dir=tmp_path).compile()


def test_verilator_found_with_compiler(monkeypatch):
    monkeypatch.setattr(simmod.shutil, "which", lambda name: f"/usr/bin/{name}")
    ok, msg = rk.simulator_status("verilator")
    assert ok and "make" in msg


@pytest.fixture
def tiny(tmp_path):
    (tmp_path / "tb.v").write_text(TB)
    return tmp_path


@needs_icarus
def test_real_run_pass_and_parameters(tiny):
    s = rk.Sim("tb", [tiny / "tb.v"], build_dir=tiny / "build",
               params={"N": 9, "WIDE": 0xDEADBEEF12345678, "NAME": "fifo"}, defines={"EXTRA": 42})
    r = s.run({"flag": True}, log=tiny / "logs" / "run.log")
    assert r.passed and r.checks == 1 and s.runs == 1
    assert r.info == {"n": 9, "mode": 0, "name": "fifo", "wide_ok": 1, "extra": 42, "flag": 1}
    log = (tiny / "logs" / "run.log").read_text()
    assert log.startswith("$ vvp -n") and "TB_RESULT: PASS" in log and "[PASS in" in log
    assert (tiny / "build" / "compile.log").read_text().startswith("$ iverilog -g2005")
    s.run(log=tiny / "logs" / "run.log")                       # the log is appended
    assert (tiny / "logs" / "run.log").read_text().count("TB_RESULT: PASS") == 2


@needs_icarus
def test_real_run_failures(tiny):
    s = rk.Sim("tb", [tiny / "tb.v"], build_dir=tiny / "build")
    r = s.run({"mode": 1})
    assert not r.passed and r.codes["CHECK_FAILED"] == 1
    r = s.run({"mode": 2})
    assert not r.passed and "no TB_RESULT line" in r.reason
    r = s.run({"mode": 3}, timeout=2)
    assert not r.passed and r.timed_out and "timeout" in r.reason


@needs_icarus
def test_compile_error_and_missing_file(tiny):
    (tiny / "bad.v").write_text("module bad; this is not verilog endmodule\n")
    with pytest.raises(rk.SimError, match="compile of bad failed") as e:
        rk.Sim("bad", [tiny / "bad.v"], build_dir=tiny / "b1").compile()
    assert "bad.v" in e.value.log
    with pytest.raises(rk.SimError, match="source file not found"):
        rk.Sim("tb", [tiny / "nope.v"], build_dir=tiny / "b2").compile()


@needs_icarus
def test_working_directory_and_relative_files(tiny):
    (tiny / "rd.v").write_text("""
module rd;
    reg [7:0] mem [0:1];
    reg [8*64-1:0] name;
    initial begin
        if ($value$plusargs("file=%s", name)) $readmemh(name, mem, 0, 1);
        $display("TB_INFO: a=%0d b=%0d", mem[0], mem[1]);
        $display("TB_RESULT: PASS checks=2 errors=0");
        $finish;
    end
endmodule
""")
    work = tiny / "work dir"                      # a space in the path must not matter
    rk.write_vectors(work / "m.hex", [17, 34], 8)
    s = rk.Sim("rd", [tiny / "rd.v"], build_dir=tiny / "build")
    r = s.run({"file": work / "m.hex"}, cwd=work)
    assert r.passed and r.info == {"a": 17, "b": 34}
