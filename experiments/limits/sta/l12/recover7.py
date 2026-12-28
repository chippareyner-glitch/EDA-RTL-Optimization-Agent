"""Choose which carries to reconstruct from registered sums."""

from overlap7 import build as prefix

CASE = 7
HYPOTHESIS = "局部进位换用 OR 后，逐块决定第二拍从低八位重建全传播条件或保留寄存器。"
GUARD = "两八位数之和至多 510，低八位全一只可能是 255，此时且仅此时两数逐位互补。"
WIN = "局部进位改变后重新评估组标志的存储位置，允许关键块保留触发器。"
MISS = "全传播的重建会转移关键路径，沿用寄存与重建的原有分布。"


def build(flags, keep, mask):
    s = prefix(4, 64, 110, mask, 3, 0)
    for j in range(1, 7):
        a = s.index("            reg [7:0] r2, r3;", s.index(f"begin : chunk{j}"))
        a = s.index("\n", a) + 1
        b = s.index(
            "            (* keep *) wire block_g =" if j in (4, 6) else "            wire cout =", a
        )
        attr = "(* keep *) " if keep else ""
        decl = (
            """            reg propagate;
            always @(posedge clk) propagate <= &p;
"""
            if flags >> (j - 1) & 1
            else f"            {attr}wire propagate = &r1[7:0];\n"
        )
        s = s[:a] + decl + s[b:]
    return s


def generate():
    for mask in [32, 0]:
        for flags in range(64):
            for keep in ([0, 1] if mask and flags < 32 else [1]):
                if flags == 15 and keep:
                    continue
                p = [flags, keep, mask]
                yield p, build(*p)
