"""VCD reader, memory operation files, stream-run bookkeeping and kit paths."""
import pytest

import rtlkit as rk

VCD = """$date today $end
$timescale 1ps $end
$scope module tb $end
$var wire 1 ! clk $end
$var wire 8 " data [7:0] $end
$var reg 1 # valid $end
$scope module u_dut $end
$var wire 1 # valid $end
$var real 1 $ temperature $end
$upscope $end
$upscope $end
$enddefinitions $end
#0
$dumpvars
0!
bxxxxxxxx "
x#
r1.5 $
$end
#5
1!
#10
0!
b1010 "
1#
#15
1!
#20
0!
b11111111 "
0#
#25
1!
"""


def test_vcd_reader(tmp_path):
    p = tmp_path / "t.vcd"
    p.write_text(VCD)
    w = rk.read_vcd(p)
    assert set(w) == {"tb.clk", "tb.data", "tb.valid", "tb.u_dut.valid", "tb.u_dut.temperature"}
    assert w["tb.clk"] == [(0, 0), (5, 1), (10, 0), (15, 1), (20, 0), (25, 1)]
    assert w["tb.data"] == [(0, None), (10, 10), (20, 255)]
    assert w["tb.valid"] == w["tb.u_dut.valid"] == [(0, None), (10, 1), (20, 0)]
    assert w["tb.u_dut.temperature"] == []
    only = rk.read_vcd(p, ["tb.data"])
    assert list(only) == ["tb.data"]
    with pytest.raises(KeyError):
        rk.read_vcd(p, ["tb.nothing"])
    rows = rk.sample_on_rising(w, "tb.clk", ["tb.valid", "tb.data"])
    assert rows == [{"time": 5, "tb.valid": None, "tb.data": None},
                    {"time": 15, "tb.valid": 1, "tb.data": 10},
                    {"time": 25, "tb.valid": 0, "tb.data": 255}]
    assert rk.value_at(w["tb.data"], 9) is None and rk.value_at(w["tb.data"], 10) == 10
    assert rk.value_at(w["tb.data"], 1000) == 255 and rk.value_at([], 5) is None


def test_mem_ops():
    ops = [("r", 3), ("w", 3, 0x55), ("r", 3), ("w", 3, 0x0F), ("r", 3), ("r", 7)]
    words, reads = rk.mem_ops(ops, aw=4, dw=8)
    assert reads == [None, 0x55, 0x0F, None]
    f = rk.unpack_words(rk.mem_layout(4, 8), words)
    assert f["we"] == [0, 1, 0, 1, 0, 0] and f["check"] == [0, 0, 1, 0, 1, 0]
    assert f["addr"] == [3, 3, 3, 3, 3, 7] and f["data"] == [0, 0x55, 0x55, 0x0F, 0x0F, 0]
    assert rk.mem_width(4, 8) == 14 == rk.total_width(rk.mem_layout(4, 8))
    words, reads = rk.mem_ops([("r", 1)], 4, 8, init={1: 9})
    assert reads == [9] and rk.unpack_words(rk.mem_layout(4, 8), words)["check"] == [1]
    assert rk.mem_ops([], 4, 8) == ([], [])
    for bad in ([("w", 16, 0)], [("w", 0, 256)], [("x", 0)], [("r", -1)]):
        with pytest.raises(ValueError):
            rk.mem_ops(bad, 4, 8)


class FakeSim:
    """Stands in for Sim: 'simulates' a design that corrupts one item."""

    def __init__(self, corrupt=None, verdict="TB_RESULT: PASS checks=4 errors=0"):
        self.corrupt, self.verdict, self.args = corrupt, verdict, None

    def run(self, plusargs, log=None, cwd=None, timeout=None):
        self.args = plusargs
        data, last = rk.read_stream(plusargs["sink_exp"], 12)
        if self.corrupt is not None:
            data[self.corrupt] ^= 0x800
        rk.write_stream(plusargs["sink_out"], data, 12, last)
        plusargs["src_times"].write_text("0\n1\n2\n5\n")
        plusargs["sink_times"].write_text("2\n3\n9\n10\n")
        return rk.parse_log(self.verdict)


def test_run_stream_bookkeeping(tmp_path):
    fake = FakeSim()
    run = rk.run_stream(fake, tmp_path / "w", "t0", [1, 2, 3, 4], None, [10, 20, 30, 40], None,
                        8, 12, seed=5, src_stall=7, sink_stall=9, plusargs={"extra": 1})
    assert fake.args["seed"] == 5 and fake.args["src_stall"] == 7 and fake.args["extra"] == 1
    assert rk.read_stream(tmp_path / "w" / "t0.in.hex", 8) == ([1, 2, 3, 4], [0, 0, 0, 1])
    assert run.out_data == [10, 20, 30, 40] and run.out_last == [0, 0, 0, 1]
    assert run.diff and run.last_diff and run.check() is run
    assert run.latencies() == [2, 2, 7, 5]
    assert run.max_occupancy() == 2


def test_run_stream_python_side_catches_a_mismatch(tmp_path):
    run = rk.run_stream(FakeSim(corrupt=2), tmp_path, "t1", [1, 2, 3, 4], None,
                        [10, 20, 30, 40], None, 8, 12)
    assert run.result.passed and not run.diff and run.diff.first == 2
    with pytest.raises(AssertionError, match="differs from the model"):
        run.check()
    failing = rk.run_stream(FakeSim(verdict="TB_RESULT: FAIL checks=0 errors=1"), tmp_path, "t2",
                            [1], None, [1], None, 8, 12)
    with pytest.raises(AssertionError, match="simulation failed"):
        failing.check()


def test_occupancy_counts_leave_before_enter():
    run = rk.StreamRun(result=rk.parse_log(""), t_in=[0, 1, 2, 3], t_out=[1, 2, 3, 4])
    assert run.max_occupancy() == 1            # a one-stage pipeline never holds two items
    run = rk.StreamRun(result=rk.parse_log(""), t_in=[0, 1, 2, 3], t_out=[10, 11, 12, 13])
    assert run.max_occupancy() == 4


def test_kit_paths():
    assert rk.HDL_DIR.is_dir() and (rk.HDL_DIR / "tb_report.vh").is_file()
    names = [p.name for p in rk.bfm_sources()]
    assert {"axis_source.v", "axis_sink.v", "axis_protocol_checker.v", "mem_port_bfm.v",
            "clk_rst_gen.v", "watchdog.v", "stall_gen.v"} == set(names)
    assert all(p.is_file() for p in rk.bfm_sources())
    assert len(rk.STALL_MATRIX) == 8 and rk.STALL_MATRIX[0] == (0, 0, 0, 0)
