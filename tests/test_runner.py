"""Registry, runner, command line and JUnit output, without any simulator."""
import xml.etree.ElementTree as ET

import pytest

import rtlkit as rk
from rtlkit.junit import write_junit
from rtlkit.runner import Outcome


def make_registry(calls):
    reg = rk.Registry()

    @reg.test(quick=True)
    def passes(ctx):
        """A test that passes."""
        calls.append(("passes", ctx.seed, ctx.quick))
        ctx.log("hello from passes")
        ctx.count("simulations", 2)

    @reg.test("fails_assert", quick=True)
    def _fails(ctx):
        assert 1 + 1 == 3, "arithmetic is broken\nsecond line"

    @reg.test(quick=False)
    def crashes(ctx):
        raise RuntimeError("boom \x07 bell")

    @reg.test(quick=False)
    def skipped(ctx):
        raise rk.Skip("tool not installed")

    @reg.test(quick=False, simulators=("icarus", "verilator"))
    def both_sims(ctx):
        calls.append(("both", ctx.simulator))

    return reg


def test_registration_and_selection():
    reg = make_registry([])
    names = [t.name for t in reg.tests]
    assert names == ["passes", "fails_assert", "crashes", "skipped", "both_sims"]
    assert reg.tests[0].doc == "A test that passes."
    assert [t.name for t in reg.select(quick=True)] == ["passes", "fails_assert"]
    assert [t.name for t in reg.select(simulator="verilator")] == ["both_sims"]
    assert [t.name for t in reg.select(["ass"])] == ["passes", "fails_assert"]
    assert [t.name for t in reg.select(["*s"])] == ["passes", "crashes", "both_sims"]
    assert [t.name for t in reg.select(["skip", "crash"])] == ["crashes", "skipped"]
    with pytest.raises(ValueError, match="duplicate"):
        reg.register(lambda ctx: None, "passes")
    with pytest.raises(ValueError, match="unknown simulator"):
        reg.register(lambda ctx: None, "x", simulators=("vcs",))


def test_run_outcomes_logs_and_order(tmp_path, capsys):
    calls = []
    reg = make_registry(calls)
    outs = rk.run_tests(reg.tests, seed=9, quick=True, jobs=3, build_dir=tmp_path)
    assert [o.name for o in outs] == [t.name for t in reg.tests]     # registration order
    assert [o.status for o in outs] == ["pass", "fail", "fail", "skip", "pass"]
    assert ("passes", 9, True) in calls and ("both", "icarus") in calls
    assert outs[1].message == "arithmetic is broken" and "AssertionError" in outs[1].detail
    assert outs[2].message.startswith("boom") and "RuntimeError" in outs[2].detail
    assert outs[3].message == "tool not installed"
    assert outs[0].stats["simulations"] == 2
    log = (tmp_path / "logs" / "icarus" / "passes.log").read_text()
    assert "seed 9" in log and "hello from passes" in log and "[PASS] passes" in log
    assert "Traceback" in (tmp_path / "logs" / "icarus" / "crashes.log").read_text()
    out = capsys.readouterr().out
    assert "[PASS] passes" in out and "[FAIL] fails_assert" in out and "[SKIP] skipped" in out
    assert "tool not installed" in out and "log:" in out


def test_context_rng_depends_on_seed_and_name(tmp_path):
    a = rk.Context("t1", 1, False, "icarus", tmp_path)
    assert a.rng().integers(0, 1 << 30) == rk.Context("t1", 1, False, "icarus", tmp_path).rng().integers(0, 1 << 30)
    assert a.rng().integers(0, 1 << 30) != rk.Context("t2", 1, False, "icarus", tmp_path).rng().integers(0, 1 << 30)
    assert a.rng().integers(0, 1 << 30) != rk.Context("t1", 2, False, "icarus", tmp_path).rng().integers(0, 1 << 30)
    assert a.rng(1).integers(0, 1 << 30) != a.rng(2).integers(0, 1 << 30)
    assert a.work == tmp_path / "work" / "icarus" / "t1" and a.work.is_dir()


def test_main_exit_status_summary_and_junit(tmp_path, capsys):
    reg = make_registry([])
    junit = tmp_path / "out" / "junit.xml"
    rc = rk.main(["--build-dir", str(tmp_path), "--junit", str(junit), "--jobs", "2",
                  "--seed", "4"], registry=reg, title="demo")
    out = capsys.readouterr().out
    assert rc == 1
    assert "demo: 4 tests" not in out and "demo: 5 tests" in out and "seed 4" in out
    assert "5 tests: 2 passed, 2 failed, 1 skipped, 2 simulations" in out
    root = ET.parse(junit).getroot()
    assert root.tag == "testsuite" and root.get("name") == "demo.icarus"
    assert (root.get("tests"), root.get("failures"), root.get("skipped")) == ("5", "2", "1")
    cases = {c.get("name"): c for c in root.findall("testcase")}
    assert len(cases) == 5 and cases["passes"].find("failure") is None
    fail = cases["fails_assert"].find("failure")
    assert fail.get("message") == "arithmetic is broken" and "AssertionError" in fail.text
    assert "boom ? bell" in cases["crashes"].find("failure").get("message")   # control char removed
    assert cases["skipped"].find("skipped").get("message") == "tool not installed"
    assert "log file" in cases["crashes"].find("system-out").text


def test_main_quick_passes_and_patterns(tmp_path, capsys):
    reg = make_registry([])
    assert rk.main(["passes", "--build-dir", str(tmp_path)], registry=reg) == 0
    assert "1 tests: 1 passed, 0 failed, 0 skipped" in capsys.readouterr().out
    assert rk.main(["--quick", "--build-dir", str(tmp_path)], registry=reg) == 1
    assert "2 tests: 1 passed, 1 failed" in capsys.readouterr().out
    assert rk.main(["no_such_test", "--build-dir", str(tmp_path)], registry=reg) == 1
    assert "no tests selected" in capsys.readouterr().out


def test_main_list(tmp_path, capsys):
    reg = make_registry([])
    assert rk.main(["--list", "--quick"], registry=reg) == 0
    out = capsys.readouterr().out
    assert "passes" in out and "A test that passes." in out and "2 tests" in out
    assert "crashes" not in out
    assert not (tmp_path / "logs").exists()


def test_only_skips_with_a_working_simulator_is_an_error(tmp_path, capsys, monkeypatch):
    from rtlkit import runner
    reg = rk.Registry()
    reg.register(lambda ctx: (_ for _ in ()).throw(rk.Skip("not today")), "s")
    monkeypatch.setattr(runner, "simulator_status", lambda name: (True, "found"))
    assert rk.main(["--build-dir", str(tmp_path)], registry=reg) == 1
    monkeypatch.setattr(runner, "simulator_status", lambda name: (False, "verilator not found"))
    assert rk.main(["--build-dir", str(tmp_path)], registry=reg) == 0
    assert "verilator not found" in capsys.readouterr().out


def test_context_sim_skips_when_the_simulator_is_missing(tmp_path, monkeypatch):
    from rtlkit import runner
    monkeypatch.setattr(runner, "simulator_status",
                        lambda name: (False, "verilator found, but no C++ compiler"))
    ctx = rk.Context("t", 1, False, "verilator", tmp_path)
    with pytest.raises(rk.Skip, match="no C\\+\\+ compiler"):
        ctx.sim("tb", [tmp_path / "tb.v"])


def test_junit_writer_directly(tmp_path):
    outs = [Outcome("a", "pass", 0.5), Outcome("b", "fail", 1.25, "bad", "trace", "x.log"),
            Outcome("c", "skip", 0.0, "why")]
    path = tmp_path / "j.xml"
    write_junit(path, outs, suite="s")
    root = ET.parse(path).getroot()
    assert root.get("time") == "1.750" and root.get("errors") == "0"
    assert [c.get("time") for c in root] == ["0.500", "1.250", "0.000"]
    write_junit(path, [], suite="empty")
    assert ET.parse(path).getroot().get("tests") == "0"
