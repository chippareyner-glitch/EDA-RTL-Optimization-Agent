"""Paths relative to this worktree. No credentials or model client are needed."""

from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GOLD = ROOT / "opti_demo_repo/opti_demo-main/case"
WORK = ROOT / "output/limits"
LIB = ROOT / "yosys/NangateOpenCellLibrary_typical.lib"
TOP = [
    None,
    "barrel_shifter",
    "fp_rounding",
    "fixed_point_subtractor",
    "div_16bit",
    "verified_accu",
    "LIFObuffer",
    "verified_adder_64bit",
    "verified_radix2_div",
]
