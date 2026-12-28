"""Exploit the common zero phase in the idle and terminal states."""

from random import Random
from itertools import product
from cycle8 import build as cycle

CASE = 8
HYPOTHESIS = "采用忙标志后，移位码为零就意味着空闲或末拍。重写写回使能、末拍保持与握手逻辑。"
GUARD = "移动相位一定忙。零码空闲可装载，末拍仅更新余数及最后商位，复位优先且握手期间输出须保持。"
WIN = "重编码计数后再简化旁路控制，避免重复译码两个对应零码的状态。"
MISS = "缩短控制译码没有再缩短余数路径，保留原版的独立保持逻辑。"


def build(seq, mode, tag, enable, valid, keep, hold):
    s = cycle(seq, 1, 2, 0, 1, 0)

    def sub(name, e):
        nonlocal s
        i = s.index(name + " = ") + len(name) + 3
        s = s[:i] + e + s[s.index(";", i) :]

    sub(
        "wire stay",
        [
            "hold | finish",
            "~rst & ~(moving | load)",
            "~rst & ~moving & (tag | res_valid | ~opn_valid)",
            "~(rst | advance | initiate)",
            "~(rst | moving | initiate)",
        ][mode],
    )
    sub(
        "wire hold",
        [
            "~rst & ~start_cnt & (res_valid | ~opn_valid)",
            "~(rst | tag | initiate)",
            "~(rst | tag | load)",
        ][hold],
    )
    s = s.replace("wire hold_q = hold | finish;", "").replace("hold_q", "stay")
    s = s.replace(
        "tag <= initiate | advance;",
        "tag <= "
        + [
            "initiate | advance",
            "~rst & (moving | load)",
            "advance | (~rst & ~tag & opn_valid & ~res_valid)",
        ][tag]
        + ";",
    )
    if not enable:
        s = s.replace("phase[1:0] & {2{advance}}", "phase[1:0] & {2{~rst}}")
    if valid:
        val = [
            "",
            "finish | (~rst & res_valid & ~res_ready)",
            "~rst & (last | (res_valid & ~res_ready))",
            "finish | (hold & res_valid & ~res_ready)",
        ][valid]
        s = s.replace("rst ? 1'b0 : last ? 1'b1 : res_valid & ~res_ready", val)
    for k, sig in enumerate(("initiate", "advance", "hold", "stay")):
        if keep >> k & 1:
            s = s.replace("(* keep *) wire " + sig + " =", "wire " + sig + " =")
    return s.replace("    \n    wire [7:0] r =", "    wire [7:0] r =")


def generate():
    for mode, valid, hold, enable in product(range(5), range(4), range(3), range(2)):
        p = [1, mode, 0, enable, valid, 0, hold]
        yield p, build(*p)
    r = Random(1288)
    for _ in range(106):
        p = [r.randrange(n) for n in [2, 5, 3, 2, 4, 16, 3]]
        yield p, build(*p)
