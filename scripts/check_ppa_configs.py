#!/usr/bin/env python3
"""Check ppa/files.txt and ppa/configs.txt before they go to the FPGA tools.

    python scripts/check_ppa_configs.py            # format and names only
    python scripts/check_ppa_configs.py --yosys    # also synthesize each one with Yosys

Every configuration line must have four columns (NAME TOP CLK_NS PARAMS), its
top module must be in one of the listed files and have a port named clk, and
every parameter must exist on that module. With --yosys each configuration is
run through `synth_xilinx -family xcup` as a sanity check and the cell counts
are printed (not a published result: the numbers in the README come from the
vendor tools).
"""
import argparse
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read_list(name):
    lines = (ROOT / "ppa" / name).read_text().splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#")]


def modules(files):
    """{module name: (file, parameter names, port names)} from the RTL headers."""
    out = {}
    for f in files:
        text = re.sub(r"//.*", "", (ROOT / f).read_text())
        for m in re.finditer(r"\bmodule\s+(\w+)\s*(#\s*\((.*?)\))?\s*\((.*?)\)\s*;", text, re.S):
            params = re.findall(r"\bparameter\b[^=,)]*?(\w+)\s*=", m.group(3) or "")
            ports = re.findall(r"(\w+)\s*(?:,|$)", re.sub(r"\[[^\]]*\]", "", m.group(4)))
            out[m.group(1)] = (f, set(params), set(ports))
    return out


def check():
    """Returns (configs, errors). configs = [(name, top, clk_ns, {param: value})]."""
    files = read_list("files.txt")
    errors = [f"files.txt: {f} does not exist" for f in files if not (ROOT / f).is_file()]
    if errors:
        return [], errors
    mods = modules(files)
    configs, names = [], set()
    for line in read_list("configs.txt"):
        cols = line.split()
        if len(cols) != 4:
            errors.append(f"configs.txt: expected 4 columns, got {len(cols)}: {line}")
            continue
        name, top, clk, params = cols
        if name in names:
            errors.append(f"{name}: duplicate configuration name")
        names.add(name)
        try:
            period = float(clk)
        except ValueError:
            errors.append(f"{name}: CLK_NS '{clk}' is not a number")
            continue
        if not 2.0 <= period <= 2.5:
            errors.append(f"{name}: CLK_NS {clk} is outside 2.0 .. 2.5")
        if top not in mods:
            errors.append(f"{name}: top module {top} is not in ppa/files.txt")
            continue
        _, pnames, ports = mods[top]
        if "clk" not in ports:
            errors.append(f"{name}: {top} has no port named clk")
        values = {}
        if params != "-":
            for kv in params.split(","):
                k, _, v = kv.partition("=")
                if not re.fullmatch(r"\d+", v):
                    errors.append(f"{name}: parameter value '{kv}' is not a decimal number")
                elif k not in pnames:
                    errors.append(f"{name}: {top} has no parameter {k}")
                else:
                    values[k] = int(v)
        configs.append((name, top, period, values))
    if not 4 <= len(configs) <= 10:
        errors.append(f"{len(configs)} configurations; expected 4 to 10")
    return configs, errors


def yosys(configs):
    files = " ".join(read_list("files.txt"))
    ok = True
    for name, top, _, values in configs:
        chparam = "".join(f" -set {k} {v}" for k, v in values.items())
        script = (f"read_verilog {files}; " + (f"chparam{chparam} {top}; " if chparam else "")
                  + f"synth_xilinx -family xcup -top {top}; stat")
        p = subprocess.run(["yosys", "-p", script], cwd=ROOT, capture_output=True, text=True)
        if p.returncode != 0:
            ok = False
            print(f"{name}: yosys FAILED\n{p.stdout[-1500:]}{p.stderr[-1500:]}")
            continue
        stat = p.stdout[p.stdout.rindex("Printing statistics"):]
        cells = dict((k, int(v)) for v, k in re.findall(r"^\s+(\d+)\s+([A-Z][A-Z0-9_]+)\s*$", stat, re.M))
        lut = sum(v for k, v in cells.items() if re.fullmatch(r"LUT\d", k))
        ff = sum(v for k, v in cells.items() if k.startswith("FD"))
        bram = sum(v for k, v in cells.items() if k.startswith("RAMB"))
        lutram = sum(v for k, v in cells.items() if re.match(r"RAM\d+[MX]|RAM\d+X\d+", k))
        dsp = sum(v for k, v in cells.items() if k.startswith("DSP"))
        print(f"{name:18} {top:12} LUT {lut:4}  FF {ff:4}  block RAM {bram}  LUT RAM cells {lutram:3}"
              f"  DSP {dsp}  carry {cells.get('CARRY4', 0) + cells.get('CARRY8', 0)}")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yosys", action="store_true", help="also synthesize each configuration")
    a = ap.parse_args()
    configs, errors = check()
    for e in errors:
        print("ERROR:", e)
    if errors:
        return 1
    print(f"{len(configs)} PPA configurations are well formed")
    if a.yosys:
        if not shutil.which("yosys"):
            print("yosys not found on PATH")
            return 1
        return 0 if yosys(configs) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
