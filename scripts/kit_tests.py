"""Simulation tests of the kit's own bus-functional models.

Registered into the rtlkit test registry and run by scripts/run_tests.py:

- loopback    axis_source wired to axis_sink for many widths, seeds and stall
              settings; data, tlast and the cycle of every transfer must match
              the Python model of the BFMs
- scoreboard  planted differences between the stream and the expected file; the
              sink must report each one, with the right index and values
- protocol    a driver that breaks the handshake rules on purpose; the checker
              must report exactly the violations that were injected
- watchdog    a testbench that goes quiet must be ended with a FAIL
- memory      mem_port_bfm against a behavioural RAM, correct and broken
- vcd         a dump read back with rtlkit.vcd must show the same transfers
"""
import pathlib
import re

import rtlkit as rk

ROOT = pathlib.Path(__file__).resolve().parent.parent
TB = ROOT / "tb"

LOOPBACK = rk.bfm_sources() + [TB / "tb_loopback.v"]
SRC_SEED, SINK_SEED = 11, 22          # the SEED parameters in tb_loopback.v
BOTH = ("icarus", "verilator")


def loopback_sim(ctx, dw, **params):
    return ctx.sim("tb_loopback", LOOPBACK, include_dirs=[rk.HDL_DIR],
                   params={"DW": dw, **params})


def stream(ctx, dw, n, *salt):
    rng = ctx.rng(dw, n, *salt)
    data = rk.random_words(rng, n, dw)
    last = [int(v) for v in rng.integers(0, 2, n)]
    return data, last


def loop_args(ctx, tag, data, last, dw, exp=None, exp_last=None, **more):
    """Write the files of one loopback run and return its plusargs."""
    f_in, f_exp = ctx.work / f"{tag}.in.hex", ctx.work / f"{tag}.exp.hex"
    rk.write_stream(f_in, data, dw, last)
    rk.write_stream(f_exp, data if exp is None else exp, dw,
                    last if exp_last is None else exp_last)
    args = {"src_file": f_in, "sink_exp": f_exp, "sink_out": ctx.work / f"{tag}.out.hex",
            "sink_times": ctx.work / f"{tag}.tout.txt", "src_times": ctx.work / f"{tag}.tin.txt",
            "seed": ctx.seed}
    args.update(more)
    return args


def times(path):
    return [int(x) for x in pathlib.Path(path).read_text().split()]


# ------------------------------------------------------------------- loopback
LOOP_STALLS = [  # source stall, sink stall, source burst, sink burst
    (0, 0, 0, 0), (64, 0, 0, 0), (0, 64, 0, 0), (128, 128, 0, 0), (230, 30, 0, 0),
    (30, 230, 0, 0), (128, 128, 16, 16), (64, 200, 0, 5), (250, 250, 0, 0),
]


def check_loopback(ctx, dw):
    sim = loopback_sim(ctx, dw)
    n = 150 if ctx.quick else 400
    stalls = LOOP_STALLS[:4] if ctx.quick else LOOP_STALLS
    for s in range(1 if ctx.quick else 3):
        seed = ctx.seed + s
        for i, (ss, ks, sb, kb) in enumerate(stalls):
            count = 40 if min(ss, ks) >= 250 else n      # the slowest setting gets fewer items
            data, last = stream(ctx, dw, count, s, i)
            tag = f"seed{s}_stall{i}"
            args = loop_args(ctx, tag, data, last, dw, seed=seed, src_stall=ss, sink_stall=ks,
                             src_burst=sb, sink_burst=kb, watchdog_timeout=200000)
            res = ctx.run(sim, args).expect_pass()
            assert res.info["sent"] == count and res.info["beats"] == count, res.info
            got, got_last = rk.read_stream(args["sink_out"], dw)
            assert rk.compare(data, got, width=dw, name=f"{tag} tdata")
            assert rk.compare(last, got_last, width=1, name=f"{tag} tlast")
            # every transfer on the cycle the Python model of the BFMs predicts
            model = rk.axis_link_times(count, rk.StallGen(SRC_SEED, seed, ss, sb),
                                       rk.StallGen(SINK_SEED, seed, ks, kb))
            assert times(args["sink_times"]) == model, f"{tag}: sink transfer times differ"
            assert times(args["src_times"]) == model, f"{tag}: source transfer times differ"


def check_stall_statistics(ctx):
    """The stall setting is a probability in 1/256 units; burst mode keeps the mean."""
    dw, n = 8, 3000
    sim = loopback_sim(ctx, dw)
    data, last = stream(ctx, dw, n)
    runs = {}
    for side in ("src", "sink"):
        for p in (0, 32, 128, 224):
            for burst in (0, 16):
                tag = f"{side}_p{p}_b{burst}"
                args = loop_args(ctx, tag, data, last, dw, watchdog_timeout=200000,
                                 **{f"{side}_stall": p, f"{side}_burst": burst})
                res = ctx.run(sim, args).expect_pass()
                low = res.info["valid_low" if side == "src" else "ready_low"]
                frac = low / res.info["active"]
                runs[tag] = times(args["sink_times"])
                tol = 0.03 if burst == 0 else 0.08
                assert abs(frac - p / 256) < tol, f"{tag}: stalled {frac:.3f}, expected {p / 256:.3f}"
    for side in ("src", "sink"):
        def longest_gap(tag):
            t = runs[tag]
            return max(b - a for a, b in zip(t, t[1:]))
        plain, burst = longest_gap(f"{side}_p128_b0"), longest_gap(f"{side}_p128_b16")
        assert burst > 2 * plain, f"{side}: burst mode gaps {burst} vs {plain}"
    # same seed, same run; another seed, another run
    args = loop_args(ctx, "det", data, last, dw, src_stall=100, sink_stall=100, seed=5)
    ctx.run(sim, args).expect_pass()
    first = times(args["sink_times"])
    ctx.run(sim, args).expect_pass()
    assert times(args["sink_times"]) == first, "same seed gave a different run"
    args["seed"] = 6
    ctx.run(sim, args).expect_pass()
    assert times(args["sink_times"]) != first, "the seed has no effect"
    args.update(seed=5, src_seed=77)
    ctx.run(sim, args).expect_pass()
    assert times(args["sink_times"]) != first, "+src_seed has no effect"


def check_idle_junk(ctx):
    """While tvalid is low the source drives changing junk, not the last item."""
    dw, n = 16, 200
    sim = loopback_sim(ctx, dw)
    data, last = stream(ctx, dw, n)
    vcd = ctx.work / "junk.vcd"
    args = loop_args(ctx, "junk", data, last, dw, src_stall=128, vcd=vcd)
    ctx.run(sim, args).expect_pass()
    names = ["tb_loopback.clk", "tb_loopback.rst", "tb_loopback.tvalid", "tb_loopback.tdata"]
    rows = rk.sample_on_rising(rk.read_vcd(vcd, names), names[0], names[1:])
    idle = [r[names[3]] for r in rows if r[names[1]] == 0 and r[names[2]] == 0]
    assert len(idle) > 50
    assert len(set(idle)) > len(idle) // 2, "idle tdata is not changing"


def check_edge_cases(ctx):
    dw = 8
    sim = loopback_sim(ctx, dw)
    small = loopback_sim(ctx, dw, MAX_ITEMS=16)
    data, last = stream(ctx, dw, 40)
    # an empty stream is a legal test: nothing sent, nothing expected
    res = ctx.run(sim, loop_args(ctx, "empty", [], [], dw)).expect_pass()
    assert res.info["beats"] == 0
    # a single item
    res = ctx.run(sim, loop_args(ctx, "one", [0xA5], [1], dw, src_stall=200, sink_stall=200))
    assert res.expect_pass().info["beats"] == 1
    # exactly MAX_ITEMS items fit
    res = ctx.run(small, loop_args(ctx, "fit", data[:16], last[:16], dw)).expect_pass()
    assert res.info["beats"] == 16
    # one more does not, on either side
    args = loop_args(ctx, "long", data[:17], last[:17], dw, watchdog_timeout=300)
    res = ctx.run(small, args).expect_fail("FILE_TOO_LONG")
    assert res.codes["FILE_TOO_LONG"] == 2
    # missing files and missing arguments are errors, not silent passes
    args = loop_args(ctx, "nofile", data, last, dw, watchdog_timeout=300)
    args["src_file"] = ctx.work / "does_not_exist.hex"
    ctx.run(sim, args).expect_fail("FILE_OPEN")
    args = loop_args(ctx, "noexp", data, last, dw, watchdog_timeout=300)
    args["sink_exp"] = ctx.work / "does_not_exist.hex"
    ctx.run(sim, args).expect_fail("FILE_OPEN")
    args = loop_args(ctx, "noarg", data, last, dw, watchdog_timeout=300)
    del args["src_file"]
    ctx.run(sim, args).expect_fail("NO_FILE")
    # a stall setting outside 0..255 is reported
    ctx.run(sim, loop_args(ctx, "badp", data, last, dw, src_stall=300,
                           watchdog_timeout=200000)).expect_fail("BAD_PARAM")


# ----------------------------------------------------------------- scoreboard
_MISMATCH = re.compile(r"sink: DATA_MISMATCH: beat (\d+) expected ([0-9a-f]+) actual ([0-9a-f]+)")
_LAST = re.compile(r"sink: LAST_MISMATCH: beat (\d+) expected tlast=([01]) actual tlast=([01])")


def check_scoreboard(ctx, dw):
    sim = loopback_sim(ctx, dw)
    n = 200
    data, last = stream(ctx, dw, n)
    stalls = dict(src_stall=90, sink_stall=90)
    # one wrong data word: reported once, with its index and both values
    for k in (0, 1, n // 2, n - 1):
        exp = list(data)
        exp[k] ^= 1 << ((k * 7) % dw)
        res = ctx.run(sim, loop_args(ctx, f"data{k}", data, last, dw, exp=exp, **stalls))
        res.expect_fail("DATA_MISMATCH")
        assert dict(res.codes) == {"DATA_MISMATCH": 1} and res.errors == 1, res.codes
        m = _MISMATCH.search(res.error_lines[0])
        assert m, res.error_lines[0]
        assert (int(m.group(1)), int(m.group(2), 16), int(m.group(3), 16)) == (k, exp[k], data[k])
    # tlast in the wrong place
    for k in (0, n // 3, n - 1):
        exp_last = list(last)
        exp_last[k] ^= 1
        res = ctx.run(sim, loop_args(ctx, f"last{k}", data, last, dw, exp_last=exp_last, **stalls))
        res.expect_fail("LAST_MISMATCH")
        assert dict(res.codes) == {"LAST_MISMATCH": 1}, res.codes
        m = _LAST.search(res.error_lines[0])
        assert (int(m.group(1)), int(m.group(2)), int(m.group(3))) == (k, exp_last[k], last[k])
    # the design sends more than expected: every extra beat is an error
    res = ctx.run(sim, loop_args(ctx, "extra", data, last, dw, exp=data[:-3], exp_last=last[:-3],
                                 **stalls))
    res.expect_fail("EXTRA_BEAT")
    assert dict(res.codes) == {"EXTRA_BEAT": 3}, res.codes
    # the design sends less than expected: the watchdog ends the run
    res = ctx.run(sim, loop_args(ctx, "missing", data, last, dw, exp=data + [1, 2],
                                 exp_last=last + [0, 1], watchdog_timeout=300, **stalls))
    res.expect_fail("TIMEOUT", "CHECK_FAILED")
    assert res.info["beats"] == n and "DATA_MISMATCH" not in res.codes
    # an item dropped in the middle: everything after it is wrong, the first error names it
    k = 50
    res = ctx.run(sim, loop_args(ctx, "shift", data[:k] + data[k + 1:], last[:k] + last[k + 1:],
                                 dw, exp=data, exp_last=last, watchdog_timeout=300, **stalls))
    res.expect_fail("DATA_MISMATCH", "TIMEOUT")
    first = next(line for line in res.error_lines if "DATA_MISMATCH" in line)
    assert int(_MISMATCH.search(first).group(1)) == (k if data[k] != data[k + 1] else k + 1)
    got, _ = rk.read_stream(ctx.work / "shift.out.hex", dw)
    diff = rk.compare(data, got, width=dw, name="shift", quiet=True)
    assert not diff and "looks dropped" in diff.hint, diff.text
    # many errors: all are counted, only MAX_REPORT are printed
    wrong = [v ^ 1 for v in data]
    res = ctx.run(sim, loop_args(ctx, "all", data, last, dw, exp=wrong, **stalls))
    res.expect_fail("DATA_MISMATCH")
    assert res.errors == n and res.codes["DATA_MISMATCH"] == 8, (res.errors, res.codes)


def check_record_only(ctx):
    """No expected file: the sink records, +sink_count says when it is done."""
    dw, n = 24, 300
    sim = loopback_sim(ctx, dw)
    data, last = stream(ctx, dw, n)
    args = loop_args(ctx, "rec", data, last, dw, src_stall=60, sink_stall=120, sink_count=n)
    del args["sink_exp"]
    res = ctx.run(sim, args).expect_pass()
    assert res.info["beats"] == n
    got, got_last = rk.read_stream(args["sink_out"], dw)
    assert rk.compare(data, got, width=dw) and rk.compare(last, got_last, width=1)


# ------------------------------------------------------------------- protocol
PROTOCOL = rk.bfm_sources() + [TB / "bad_axis_driver.v", TB / "tb_protocol_checker.v"]
BAD_MODES = {1: "VALID_DROP", 2: "DATA_UNSTABLE", 3: "LAST_UNSTABLE", 4: "X_CONTROL", 5: "X_DATA"}


def check_protocol(ctx, mode):
    sim = ctx.sim("tb_protocol_checker", PROTOCOL, include_dirs=[rk.HDL_DIR])
    for s in range(1 if ctx.quick else 3):
        res = ctx.run(sim, {"bad_mode": mode, "seed": ctx.seed + s})
        assert res.info["sent"] == 200, res.info
        if mode == 0:
            res.expect_pass()
            assert res.info["injected"] == 0 and res.info["detected"] == 0
            continue
        code = BAD_MODES[mode]
        res.expect_fail(code)
        injected = res.info["injected"]
        assert injected >= 10, f"only {injected} violations injected"
        assert res.info["detected"] == injected, res.info
        assert dict(res.codes) == {code: injected}, (dict(res.codes), injected)


# ------------------------------------------------------------------- watchdog
WATCHDOG = rk.bfm_sources() + [TB / "tb_watchdog.v"]
_WD = re.compile(r"wd: TIMEOUT: nothing is happening \((\d+) cycles without activity, (\d+) in total")


def check_watchdog(ctx):
    for fatal in (1, 0):
        sim = ctx.sim("tb_watchdog", WATCHDOG, include_dirs=[rk.HDL_DIR],
                      params={"TIMEOUT": 100, "FATAL": fatal})
        for until in (0, 1, 398, 1000):
            res = ctx.run(sim, {"kick_until": until})
            res.expect_fail("TIMEOUT")
            assert dict(res.codes) == {"TIMEOUT": 1}
            idle, total = (int(g) for g in _WD.search(res.error_lines[0]).groups())
            assert idle == 100, idle
            last_kick = ((until - 1) // 4) * 4 if until else None    # last cycle with kick high
            if fatal == 0:               # the testbench saw `timeout` and reported the cycle
                expect = 102 + (last_kick if last_kick is not None else -1)
                assert res.info["timeout_cycle"] == expect, (res.info, expect)
        # +wd_timeout overrides the parameter
        res = ctx.run(sim, {"kick_until": 0, "wd_timeout": 37})
        assert int(_WD.search(res.expect_fail("TIMEOUT").error_lines[0]).group(1)) == 37
        # a testbench that keeps kicking is left alone
        res = ctx.run(sim, {"kick_until": 100000}).expect_pass()
        assert res.info["gave_up"] == 5000
    # MAX_CYCLES ends a run that never goes quiet
    sim = ctx.sim("tb_watchdog", WATCHDOG, include_dirs=[rk.HDL_DIR],
                  params={"TIMEOUT": 100, "MAX_CYCLES": 700, "FATAL": 1})
    res = ctx.run(sim, {"kick_until": 100000}).expect_fail("TIMEOUT")
    idle, total = (int(g) for g in _WD.search(res.error_lines[0]).groups())
    assert total == 700 and idle < 100, (idle, total)


# --------------------------------------------------------------------- memory
MEMORY = rk.bfm_sources() + [TB / "ref_ram.v", TB / "tb_mem_port_bfm.v"]
_READ = re.compile(r"mem: READ_MISMATCH: op (\d+) addr ([0-9a-f]+) expected ([0-9a-f]+) actual ([0-9a-f]+)")


def mem_ops(ctx, aw, dw, n, *salt):
    """Random operations: 40 % writes; most reads go to addresses written before."""
    rng = ctx.rng(aw, dw, n, *salt)
    ops, written = [], []
    for _ in range(n):
        if rng.random() < 0.4 or not written:
            addr = int(rng.integers(0, 1 << aw))
            ops.append(("w", addr, rk.random_words(rng, 1, dw, corners=False)[0]))
            written.append(addr)
        elif rng.random() < 0.85:
            ops.append(("r", written[int(rng.integers(0, len(written)))]))
        else:
            ops.append(("r", int(rng.integers(0, 1 << aw))))
    return ops


def check_memory(ctx, aw, dw, latency):
    sim = ctx.sim("tb_mem_port_bfm", MEMORY, include_dirs=[rk.HDL_DIR],
                  params={"AW": aw, "DW": dw, "RD_LATENCY": latency})
    n = 300 if ctx.quick else 1200
    for i, (stall, burst) in enumerate(((0, 0), (80, 0), (200, 0), (128, 9))):
        ops = mem_ops(ctx, aw, dw, n, i)
        words, reads = rk.mem_ops(ops, aw, dw)
        f_ops, f_out = ctx.work / f"ops{i}.hex", ctx.work / f"rdata{i}.hex"
        rk.write_vectors(f_ops, words, rk.mem_width(aw, dw))
        res = ctx.run(sim, {"mem_file": f_ops, "mem_out": f_out, "mem_stall": stall,
                            "mem_burst": burst, "seed": ctx.seed}).expect_pass()
        known = [r for r in reads if r is not None]
        assert res.info["ops"] == n and res.info["reads_checked"] == len(known), res.info
        assert len(known) > n // 4
        got = rk.read_vectors(f_out, dw, allow_x=True)      # every read, in order
        assert len(got) == len(reads)
        mism = [j for j, (g, r) in enumerate(zip(got, reads)) if r is not None and g != r]
        assert not mism, f"recorded rdata differs from the model at reads {mism[:5]}"


def check_memory_bugs(ctx):
    """A broken RAM must be reported; for the stuck bit the first report is predicted."""
    aw, dw, n = 6, 8, 800
    ops = mem_ops(ctx, aw, dw, n)
    words, reads = rk.mem_ops(ops, aw, dw)
    f_ops = ctx.work / "ops.hex"
    rk.write_vectors(f_ops, words, rk.mem_width(aw, dw))
    for bug in (1, 2, 3):
        for latency in (1, 2):
            sim = ctx.sim("tb_mem_port_bfm", MEMORY, include_dirs=[rk.HDL_DIR],
                          params={"AW": aw, "DW": dw, "RD_LATENCY": latency, "RAM_BUG": bug})
            res = ctx.run(sim, {"mem_file": f_ops, "mem_stall": 60, "seed": ctx.seed})
            res.expect_fail("READ_MISMATCH")
            assert set(res.codes) == {"READ_MISMATCH"}
            if bug == 1:
                # model of the defect: bit 0 is lost on writes to addresses 5, 13, 21, ...
                ram, bad = {}, None
                for k, op in enumerate(ops):
                    if op[0] == "w":
                        ram[op[1]] = (op[2], op[2] & ~1 if op[1] % 8 == 5 else op[2])
                    elif op[1] in ram and ram[op[1]][0] != ram[op[1]][1]:
                        bad = (k, op[1], ram[op[1]][0], ram[op[1]][1])
                        break
                assert bad is not None
                m = _READ.search(res.error_lines[0])
                got = (int(m.group(1)), int(m.group(2), 16), int(m.group(3), 16), int(m.group(4), 16))
                assert got == bad, (got, bad)


# ------------------------------------------------------------------------ vcd
def check_vcd(ctx):
    """A VCD dump (+vcd=) read with rtlkit.vcd shows the transfers the sink recorded."""
    dw, n = 12, 120
    sim = loopback_sim(ctx, dw)
    data, last = stream(ctx, dw, n)
    vcd = ctx.work / "loop.vcd"
    args = loop_args(ctx, "vcd", data, last, dw, src_stall=100, sink_stall=100, vcd=vcd)
    ctx.run(sim, args).expect_pass()
    t = "tb_loopback."
    names = [t + s for s in ("clk", "rst", "tvalid", "tready", "tdata", "tlast")]
    rows = rk.sample_on_rising(rk.read_vcd(vcd, names), names[0], names[1:])
    live = [r for r in rows if r[t + "rst"] == 0]
    beats = [(i, r) for i, r in enumerate(live) if r[t + "tvalid"] == 1 and r[t + "tready"] == 1]
    assert [r[t + "tdata"] for _, r in beats] == data
    assert [r[t + "tlast"] for _, r in beats] == last
    assert [i for i, _ in beats] == times(args["sink_times"])


# --------------------------------------------------------------- registration
for _dw, _quick, _sims in ((1, False, ("icarus",)), (8, True, BOTH), (13, False, ("icarus",)),
                           (64, False, ("icarus",)), (65, True, BOTH), (200, False, ("icarus",))):
    rk.register(lambda ctx, dw=_dw: check_loopback(ctx, dw), f"loopback_dw{_dw}",
                quick=_quick, simulators=_sims)
rk.register(check_stall_statistics, "stall_statistics", quick=False)
rk.register(check_idle_junk, "source_idle_junk", quick=True)
rk.register(check_edge_cases, "bfm_edge_cases", quick=True, simulators=BOTH)
for _dw, _quick, _sims in ((8, True, BOTH), (65, False, ("icarus",))):
    rk.register(lambda ctx, dw=_dw: check_scoreboard(ctx, dw), f"scoreboard_dw{_dw}",
                quick=_quick, simulators=_sims)
rk.register(check_record_only, "sink_record_only", quick=True)
rk.register(lambda ctx: check_protocol(ctx, 0), "protocol_legal_stream", quick=True, simulators=BOTH)
for _mode, _code in BAD_MODES.items():
    rk.register(lambda ctx, mode=_mode: check_protocol(ctx, mode),
                f"protocol_{_code.lower()}_is_caught", quick=True,
                simulators=BOTH if _mode <= 3 else ("icarus",))    # x needs 4-state
rk.register(check_watchdog, "watchdog", quick=True, simulators=BOTH)
for _aw, _dw, _lat, _quick, _sims in ((6, 8, 1, True, BOTH), (6, 8, 2, True, ("icarus",)),
                                      (1, 1, 1, False, ("icarus",)), (10, 72, 2, False, ("icarus",)),
                                      (4, 33, 3, False, ("icarus",))):
    rk.register(lambda ctx, a=_aw, d=_dw, lat=_lat: check_memory(ctx, a, d, lat),
                f"mem_port_bfm_aw{_aw}_dw{_dw}_lat{_lat}", quick=_quick, simulators=_sims)
rk.register(check_memory_bugs, "mem_port_bfm_catches_ram_bugs", quick=True)
rk.register(check_vcd, "vcd_readback", quick=True)
