"""Small deterministic RTL sweeps. The quick map is for pruning only."""

from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path
import json
import os
import re
import subprocess
import tempfile

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config_local import GOLD, HERE, ROOT, WORK, TOP, LIB

# Screening scores are relative to the 0.33 baselines. bench.py always remeasures.
BASE = [
    None,
    (39.368, 169.35),
    (92.036, 810.12),
    (455.392, 1248.96),
    (806.778, 3091.72),
    (153.748, 419.16),
    (229.292, 314.15),
    (2428.048, 708.54),
    (440.762, 476.24),
]
SCRIPT = (ROOT / "yosys/synth.ys").read_text().split("read_liberty")[0] + "stat -liberty @LIB@ @TOP@\n"


def run_map(idx, rtl, *, binary="yosys", alternate=False):
    cmd = SCRIPT
    if alternate:
        cmd = cmd.replace(
            "synth -flatten -top @TOP@ -noabc", "proc\nflatten\nopt\nmemory_map\nopt\ntechmap\nopt"
        )
    script = cmd.replace("@TOP@", TOP[idx]).replace("@RTL@", "design.v").replace("@LIB@", f'"{LIB}"')
    with tempfile.TemporaryDirectory() as d:
        Path(d, "design.v").write_text(rtl)
        p = subprocess.run(
            [binary, "-Q", "-T", "-p", script], cwd=d, capture_output=True, text=True, timeout=40
        )
        if p.returncode:
            raise RuntimeError(p.stderr[-500:])
        area = float(re.findall(r"Chip area for module .*: ([\d.]+)", p.stdout)[-1])
        delay = float(re.findall(r"Delay\s*=\s*([.\d]+)\s*ps", p.stdout)[-1])
        a, d = BASE[idx]
        return round(0.5 * area / a + 0.3 * delay / d, 6), area, delay


def sweep(idx, name, items, n=10):
    folder = WORK / name
    folder.mkdir(parents=True, exist_ok=True)
    items = {v: k for k, v in items}

    def job(item):
        rtl, key = item
        path = folder / (key + ".v")
        path.write_text(rtl)
        return *run_map(idx, rtl), key

    with ThreadPoolExecutor(int(os.getenv("JOBS", "9"))) as pool, (folder / "results.jsonl").open(
        "w"
    ) as log:
        rows = []
        for row in pool.map(job, items.items()):
            rows.append(row)
            print(json.dumps(row), file=log, flush=True)
    print(name, len(rows), "variants")
    for r in sorted(rows)[:n]:
        print(*r)
    print("area", min(rows, key=lambda r: r[1]), "delay", min(rows, key=lambda r: r[2]))


def sub(w, skip, cmpw, flag, keep, expr):
    attr = "(* keep *) " if keep else ""
    expr = [
        "p[i] ? k[i] : B[i]",
        "(p[i] & k[i]) | (~p[i] & B[i])",
        "(B[i] & u[i]) | ((B[i] | u[i]) & k[i])",
        "(B[i] & u[i]) | (p[i] & k[i])",
    ][expr]
    carry = ["t", "(&p[H:L]) ? k[L] : t", "t | ((&p[H:L]) & k[L])"][skip]
    first = "1'b0" if skip == 2 else "k[L]"
    nz = ["|mag", "|(x ^ ((A | B) << 1))", "|(x ^ ((A & B) << 1) ^ (x << 1))"][flag]
    # All-zero sum iff the incoming carry equals x at every bit.
    return f"""module fixed_point_subtractor #(
    parameter Q = 15, parameter N = 32
) (input [N-1:0] a, input [N-1:0] b, output [N-1:0] c);
    localparam M = N-1;
    wire [M-1:0] A = a[M-1:0], B = b[M-1:0];
    wire sa = a[M], same = sa ~^ b[M];
    wire [M-1:0] x = A ^ B;
    wire [M-1:0] u = A ^ {{M{{same}}}};
    wire [M-1:0] p = x ^ {{M{{same}}}};
    wire [M:0] k;
    assign k[0] = 1'b0;
    genvar i,j;
    for (i=0; i<M-1; i=i+1) begin : carry
        if ((i+1) % {w} == 0) begin : block
            localparam L = i+1-{w}, H = i;
            wire [{w}:0] chain;
            assign chain[0] = {first};
            for (j=0; j<{w}; j=j+1) begin : chain_bit
                assign chain[j+1] = p[L+j] ? chain[j] : B[L+j];
            end
            wire t = chain[{w}];
            {attr}wire next_k = {carry};
            assign k[i+1] = next_k;
        end else begin : bit_carry
            assign k[i+1] = {expr};
        end
    end
    wire [M-1:0] mag = x ^ k[M-1:0];
    wire [M:0] gt;
    assign gt[0] = 0;
    for (i=0; i<M; i=i+1) begin : compare
        if ((i+1) % {cmpw} == 0) begin : block
            localparam L = i+1-{cmpw};
            wire local_gt = A[i:L] > B[i:L];
            assign gt[i+1] = (|x[i:L]) ? local_gt : gt[L];
        end else begin : bit_gt
            assign gt[i+1] = x[i] ? A[i] : gt[i];
        end
    end
    wire nonzero = {nz};
    assign c = {{same ? sa : ((sa ~^ gt[M]) & nonzero), mag}};
endmodule
"""


def accu(gray, form, alg, control):
    update = ["count + 1'b1", "{count[0], ~count[1]}"][gray]
    last = ["&count", "count == 2'b10"][gray]
    gate = ["if (go)", "if (go | more)", "if (more | go)"][control]
    body = [
        "if (more) data_out <= total; else if (go) data_out <= data_in;",
        "if (go) data_out <= more ? total : data_in;",
        "data_out <= total;",
        "data_out <= (total & {10{more}}) | ({10{load}} & {2'b0,data_in}) | ({10{~go}} & data_out);",
        "data_out <= more ? total : go ? data_in : data_out;",
        "data_out <= total;",
    ][form]
    operands = ["data_out", "{10{~load}} & data_out", "{10{more}} & data_out"][
        1 if form == 2 else 2 if form == 5 else 0
    ]
    rhs = "{8{go}} & data_in" if form == 2 else "data_in"
    if form == 5:
        body = "if (go) data_out <= total;"
    if alg == 0:
        add = "    wire [9:0] total = a + b;"
    else:
        w = alg
        add = f"""    wire [{w}:0] lo = a[{w-1}:0] + b[{w-1}:0];
    wire [{9-w}:0] hi = a[9:{w}] + b[7:{w}] + lo[{w}];
    wire [9:0] total = {{hi,lo[{w-1}:0]}};"""
    return f"""module verified_accu(
    input clk, input rst_n, input [7:0] data_in, input valid_in,
    output reg valid_out, output reg [9:0] data_out
);
    reg [1:0] count;
    wire go = ~valid_out | valid_in;
    wire more = |count;
    wire load = go & ~more;
    wire [9:0] a = {operands};
    wire [7:0] b = {rhs};
{add}
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            count <= 0;
            data_out <= 0;
            valid_out <= 0;
        end else begin
            {gate} count <= {update};
            valid_out <= {last};
            {body}
        end
    end
endmodule
"""


if __name__ == "__main__":
    import sys

    if "sub" in sys.argv:
        sweep(
            3,
            "sub",
            [
                ("_".join(map(str, a)), sub(*a))
                for a in product([4, 6, 8, 10, 13], [1, 2], [5, 8, 40], [0, 1], [0, 1], [0, 2, 3])
            ],
        )
    if "accu" in sys.argv:
        sweep(
            5,
            "accu",
            [
                ("_".join(map(str, a)), accu(*a))
                for a in product(range(2), range(6), [0, 3, 4, 5, 6], [0, 1])
            ],
        )
