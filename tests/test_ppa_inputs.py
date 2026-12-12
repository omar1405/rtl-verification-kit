"""ppa/files.txt and ppa/configs.txt must be consistent with the RTL."""
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load_checker():
    spec = importlib.util.spec_from_file_location("check_ppa_configs",
                                                  ROOT / "scripts" / "check_ppa_configs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_ppa_configs_are_well_formed():
    chk = load_checker()
    configs, errors = chk.check()
    assert errors == []
    assert 4 <= len(configs) <= 5
    assert {top for _, top, _, _ in configs} == {"skid_buffer", "pipe_adder", "ram_fifo"}


def test_module_headers_are_parsed():
    chk = load_checker()
    mods = chk.modules(chk.read_list("files.txt"))
    assert mods["ram_fifo"][1] == {"DW", "DEPTH", "OUT_REG"}
    assert {"clk", "rst", "s_tdata", "m_tready", "level"} <= mods["ram_fifo"][2]
    assert mods["pipe_adder"][1] == {"W"} and mods["skid_buffer"][1] == {"DW"}
