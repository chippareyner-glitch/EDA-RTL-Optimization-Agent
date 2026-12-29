"""Use a group prefix at selected internal bits of each skip chain."""

from itertools import product
from random import Random
from run13 import parent

CASE = 3
HYPOTHESIS = "旁路组内部已有局部进位，用低两位或低三位的传播条件在组内提前选出实际进位。"
GUARD = "仅使用与组端点同起点的前缀。选通时传入真实进位，其余情况由最高非传播位的 B 值决定。"
WIN = "先按实际迟到的和位复用局部链，再决定是否需要更多前缀。"
MISS = "共享进位值仍需额外的传播归约与选择器，短组内部保留串行进位。"


def build(m2, m3, keep):
    s = parent(3)
    k = "(* keep *) " if keep else ""
    block = f"""localparam [7:0] TAP2 = 8'h{m2:02x}, TAP3 = 8'h{m3:02x};
        localparam W = 1 + ((i+1) % 4);
        localparam J = (i / 4) % 8;
        if (i >= 3 && (W==4 || (W==3 && TAP3[J]) || (W==2 && TAP2[J])))"""
    s = s.replace("if (i >= 3 && (i+1-3) % 4 == 0)", block)
    s = (
        s.replace("i+1-4", "i+1-W")
        .replace("[4:0] chain", "[W:0] chain")
        .replace("j<4;", "j<W;")
        .replace("chain[4]", "chain[W]")
    )
    return s.replace("(* keep *) wire pass", k + "wire pass")


def generate():
    for m in range(1, 128):
        yield [0, m, 1], build(0, m, 1)
    for m in range(1, 128):
        yield [m, 0, 1], build(m, 0, 1)
    r = Random(1303)
    for _ in range(110):
        p = [r.randrange(128), r.randrange(128), r.randrange(2)]
        yield p, build(*p)
