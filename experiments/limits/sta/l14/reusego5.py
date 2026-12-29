"""Pair each generate selection with the shared go condition and compare like for like."""

from lighttap5 import build as split, generate as controls, GUARD

CASE = 5
OBSERVED = "逐份恢复共享 go 的表达式，最优恢复到 17.1112 分，未超过此前最佳。"
HYPOTHESIS = "上一组替换算术模板时也换回了独立的活动位方程。对相同参数配对复测，固定复用 go 的新方程。"
WIN = "同时记录模板拼接处的布尔式，共享使能与独立使能要作同参数对照。"
MISS = "保留新活动位时，扩大生成项掩码搜索也没有实质增益。"


def build(*params):
    s = split(*params)
    key = "{~tail | (~more & valid_in), more & ~tail, pair_done}"
    assert s.count(key) == 1
    return s.replace(key, "{next_more, more & ~tail, pair_done}")


def generate():
    for params, _ in controls():
        yield params, build(*params)
