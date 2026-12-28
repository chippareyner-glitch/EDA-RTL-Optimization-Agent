"""Complement borrows to switch the nonpropagating carry source from B to A."""

from random import Random
from run11 import parent

CASE = 3
HYPOTHESIS = "将内部借位按同号标志翻转后，不传播时可直接取 A。比较三段边界、选择输入与传播项的负载。"
GUARD = "起始进位等于同号标志，和位用 p 异或新进位。同号时比较不可见，异号平局仍取第二个符号，保留模加为零的抑制。"
WIN = "同一个进位递推有两种编码，比较路径的负载会改变两者的代价。"
MISS = "翻转借位导致传播项同时驱动和位、比较和进位，维持原来的独立异或。"


def build(width, first, mode, mask, pol, cmp, lo, mid):
    s = parent(3)
    start = s.index("    // Addition propagates")
    end = s.index("    // The topmost")
    v = ["x ^ {M{same}}", "A ^ (B ^ {M{same}})", "B ^ (A ^ {M{same}})"][mode]
    body = f"""    // In subtraction w is one minus the borrow. When p is zero
    // the next w equals A for either operation.
    wire [M-1:0] p = {v};
    wire [M:0] w;
    assign w[0] = same;
    genvar i,j;
    for (i=0;i<M-1;i=i+1) begin : carry
        if (i+1 >= {first+width} && (i+1-{first}) % {width} == 0) begin : block
            localparam L = i+1-{width};
            wire [{width}:0] block_carry;
            assign block_carry[0] = A[L];
            for (j=0;j<{width};j=j+1) begin : inner
                assign block_carry[j+1] = p[L+j] ? block_carry[j] : A[L+j];
            end
            (* keep *) wire pass = &p[i:L];
            assign w[i+1] = pass ? w[L] : block_carry[{width}];
        end else begin : single
            assign w[i+1] = p[i] ? w[i] : A[i];
        end
    end
    wire [M-1:0] mag = p ^ w[M-1:0];
"""
    rest = s[end:]
    rest = rest.replace("55555555", f"{pol:08x}").replace("44440000", f"{mask:08x}")
    rest = rest.replace("M>23 ? M-23", f"M>{mid+lo} ? M-{mid+lo}").replace(
        "M>23 ? M-11", f"M>{mid+lo} ? M-{mid}"
    )
    if cmp:
        rest = rest.replace("|(x >>", "|(p >>").replace("((x <<", "((p <<")
    return s[:start] + body + rest


def generate():
    r = Random(1113)
    for w in range(3, 7):
        for n in range(w):
            for t in range(3):
                for m, c in [(0, 1), (0x44440000, 0), (0x7FFFFFFF, 0)]:
                    p = (w, n, t, m, 0x55555555, c, 12, 11)
                    yield p, build(*p)
    for _ in range(194):
        w = r.choice([4, 4, 4, 5, 5, 6])
        p = (
            w,
            r.randrange(w),
            r.randrange(3),
            r.choice([0, 0, 0x44440000, 0x7FFFFFFF]),
            r.choice([0, 0x55555555, 0x33333333, 0x7FFFFFFF, 0x2C8CC]),
            r.randrange(2),
            r.randrange(8, 14),
            r.randrange(8, 14),
        )
        yield p, build(*p)
