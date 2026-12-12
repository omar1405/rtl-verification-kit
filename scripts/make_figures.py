#!/usr/bin/env python3
"""docs/img/stalls.png: a link between axis_source and axis_sink, from a real run.

    python scripts/make_figures.py

Runs tb/tb_loopback.v with a VCD dump (stall setting 77 of 256, about 30 %, on both sides), reads the
dump with rtlkit.read_vcd and draws valid, ready, the transfers and the data.
"""
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import rtlkit as rk  # noqa: E402

INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
BLUE, ORANGE, GREEN = "#257de0", "#f47230", "#00b894"
N, FIRST, SHOWN = 120, 12, 44          # items sent, first clock drawn, clocks drawn


def main():
    build = ROOT / "build" / "figures"
    build.mkdir(parents=True, exist_ok=True)
    sim = rk.Sim("tb_loopback", rk.bfm_sources() + [ROOT / "tb" / "tb_loopback.v"],
                 build_dir=build, include_dirs=[rk.HDL_DIR], params={"DW": 8})
    data = [(7 * i + 3) & 0xFF for i in range(N)]
    run = rk.run_stream(sim, build, "fig", data, None, data, None, 8, 8, seed=5,
                        src_stall=77, sink_stall=77, plusargs={"vcd": build / "fig.vcd"})
    run.check()
    sig = ["tb_loopback.clk", "tb_loopback.tvalid", "tb_loopback.tready", "tb_loopback.tdata"]
    rows = rk.sample_on_rising(rk.read_vcd(build / "fig.vcd", sig), sig[0], sig[1:])
    rows = [r for r in rows if r[sig[1]] is not None][FIRST:FIRST + SHOWN]
    valid = [int(r[sig[1]] or 0) for r in rows]
    ready = [int(r[sig[2]] or 0) for r in rows]
    tdata = [r[sig[3]] for r in rows]
    x = list(range(len(rows)))

    fig, ax = plt.subplots(figsize=(11, 3.6))
    lanes = [("tvalid (source)", valid, BLUE, 3.0), ("tready (sink)", ready, ORANGE, 1.5)]
    for name, vals, col, base in lanes:
        xs, ys = [], []
        for i, v in enumerate(vals):
            xs += [i, i + 1]
            ys += [base + 0.8 * v, base + 0.8 * v]
        ax.plot(xs, ys, color=col, lw=1.8)
        ax.text(-0.6, base + 0.4, name, ha="right", va="center", fontsize=9, color=INK)
    ax.text(-0.6, 0.4, "tdata (transfers)", ha="right", va="center", fontsize=9, color=INK)
    for i in x:
        if valid[i] and ready[i]:
            ax.axvspan(i, i + 1, ymin=0.02, ymax=0.98, color=GREEN, alpha=0.10, lw=0)
            ax.text(i + 0.5, 0.4, f"{tdata[i]:02x}", ha="center", va="center", fontsize=7, color=INK)
        elif valid[i]:
            ax.text(i + 0.5, 0.4, "·", ha="center", va="center", fontsize=9, color=INK2)
    ax.set_xlim(0, len(rows))
    ax.set_ylim(-0.2, 4.2)
    ax.set_yticks([])
    ax.set_xlabel("clock", color=INK2)
    ax.set_title("Seeded random stalls on both sides of a link (shaded: transfer, dot: source waiting)",
                 loc="left", fontsize=10, color=INK)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=INK2, labelsize=8)
    fig.tight_layout()
    out = ROOT / "docs" / "img"
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / "stalls.png", dpi=150)
    print("wrote docs/img/stalls.png")


if __name__ == "__main__":
    main()
