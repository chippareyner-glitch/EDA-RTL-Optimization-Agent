"""Directed differential tests for output holding, asynchronous reset and backpressure."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess

from run14 import STA
from config_local import GOLD, TOP

ROUND = """
module tb;
    reg [23:0] x;
    reg sign, cancel;
    reg [2:0] mode;
    reg [1:0] bits;
    wire [25:0] gold, trial;
    reference r(x,sign,bits,mode,cancel,gold[25:2],gold[1],gold[0]);
    candidate u(x,sign,bits,mode,cancel,trial[25:2],trial[1],trial[0]);
    integer i,j,k;
    initial begin
        for (i=0;i<=24;i=i+1)
            for (j=0;j<2;j=j+1)
                for (k=0;k<128;k=k+1) begin
                    x=(24'd1 << i)-1;
                    if (j) x=~x;
                    {sign,cancel,mode,bits}=k[6:0];
                    #1;
                    if (gold !== trial) $fatal(1,"rounding x=%h ctrl=%d",x,k);
                end
        $display("PASS");
    end
endmodule
"""
ACCU = """
module tb;
    reg clk,rst_n,valid;
    reg [7:0] data;
    wire [10:0] gold, trial;
    integer n;
    reference r(clk,rst_n,data,valid,gold[10],gold[9:0]);
    candidate u(clk,rst_n,data,valid,trial[10],trial[9:0]);
    task check;
        begin
            if (gold !== trial) $fatal(1,"accumulation n=%0d ref=%h got=%h",n,gold,trial);
        end
    endtask
    task tick;
        begin
            #1; clk=1; #1; check; clk=0; #1;
        end
    endtask
    initial begin
        clk=0; rst_n=0; data=0; valid=0; tick;
        rst_n=1;
        for(n=0;n<65536;n=n+1) begin
            valid=1; data=n[15:8]; tick;
            valid=n[0]; data=n[7:0]; tick;
            valid=0; data=255; tick; tick;
            if(!trial[10]) $fatal(1,"missing pulse");
            if(n[1]) begin data=17; tick; end
            // Reset between edges while the high feedback bits are live.
            rst_n=0; #1; check;
            if(trial!==11'b0) $fatal(1,"asynchronous clear");
            rst_n=1;
        end
        $display("PASS");
    end
endmodule
"""
ADDER = """
module tb;
    reg clk, rst_n, en;
    reg [63:0] a, b;
    wire [64:0] gold, trial;
    wire g_valid, t_valid;
    integer n;
    reference r(clk,rst_n,en,a,b,gold,g_valid);
    candidate u(clk,rst_n,en,a,b,trial,t_valid);
    task check;
        begin
            if ({gold,g_valid} !== {trial,t_valid}) $fatal(1,"mismatch %0t",$time);
        end
    endtask
    task tick;
        begin
            #3; clk=1; #2; check; clk=0; #1;
        end
    endtask
    initial begin
        clk=0; en=0; rst_n=0; a=0; b=0; tick;
        rst_n=1; en=1; a=~64'd0; b=1; tick;
        en=0; repeat (3) tick;
        if ({t_valid,trial} !== {1'b1,1'b1,64'd0}) $fatal(1,"missing carry");
        for (n=0;n<128;n=n+1) begin
            a=a+3; b=b-5; tick;
            if ({t_valid,trial} !== {1'b0,1'b1,64'd0}) $fatal(1,"hold");
        end
        en=1; repeat (2) tick;
        // An active-low reset pulse entirely between rising edges.
        #1; rst_n=0; #1; check;
        if ({trial,t_valid} !== 66'd0) $fatal(1,"async reset");
        #1; rst_n=1; en=0; repeat(5) tick;
        if ({trial,t_valid} !== 66'd0) $fatal(1,"flushed input reappeared");
        en=1; a=32; b=10; repeat(4) tick;
        if ({t_valid,trial} !== {1'b1,65'd42}) $fatal(1,"restart");
        $display("PASS");
    end
endmodule
"""
RADIX = """
module tb;
    reg clk, rst, sign, valid, ready;
    reg [7:0] x,y;
    wire [15:0] gold, trial;
    wire g_valid,t_valid;
    integer n,k;
    reference r(clk,rst,x,y,sign,valid,g_valid,ready,gold);
    candidate u(clk,rst,x,y,sign,valid,t_valid,ready,trial);
    task tick;
        begin
            #2; clk=1; #2; clk=0; #1;
            if ({gold,g_valid} !== {trial,t_valid})
                $fatal(1,"op=%0d k=%0d reference=%h candidate=%h",n,k,gold,trial);
        end
    endtask
    initial begin
        clk=0; valid=0; ready=0; rst=1; sign=0; x=0; y=0;
        tick; rst=0; tick;
        for(n=0;n<131072;n=n+1) begin
            {sign,x,y}=n[16:0]; valid=1; ready=0; tick;
            valid=0;
            for(k=1;k<=8;k=k+1) begin
                tick;
                if (t_valid !== (k==8)) $fatal(1,"iteration count");
            end
            // Offer another operation while stalled. Sign is a live input.
            valid=1; x=~x; y=~y; sign=~sign; tick;
            if (t_valid !== 1'b1) $fatal(1,"backpressure");
            valid=0; ready=1; sign=~sign; tick;
            if (t_valid !== 1'b0) $fatal(1,"handshake");
        end
        $display("PASS");
    end
endmodule
"""


def run(case, rtl, tb):
    top = TOP[case]
    original = (GOLD / f"case{case}/rtl.v").read_text()
    trial = rtl.read_text()

    def rename(s, name):
        key = f"module {top}"
        if s.count(key) != 1:
            raise ValueError(top)
        return s.replace(key, f"module {name}", 1)

    with TemporaryDirectory() as tmp:
        src = Path(tmp) / "test.sv"
        src.write_text(rename(original, "reference") + "\n" + rename(trial, "candidate") + "\n" + tb)
        subprocess.run(
            ["iverilog", "-g2012", "-s", "tb", "-o", "sim", src], cwd=tmp, check=True, timeout=30
        )
        out = subprocess.run(["vvp", "sim"], cwd=tmp, capture_output=True, text=True, timeout=240)
        if out.returncode or out.stdout.strip() != "PASS":
            raise RuntimeError(out.stdout + out.stderr)
    return evidence(case, original, trial, tb)


def evidence(case, original, trial, tb):
    digest = lambda s: sha256(s.encode()).hexdigest()
    return dict(
        case=case, original=digest(original), candidate=digest(trial), stimulus=digest(tb), passed=True
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--save", type=Path)
    args = p.parse_args()
    rows = []
    for i, tb in [(2, ROUND), (5, ACCU), (7, ADDER), (8, RADIX)]:
        rows.append(run(i, STA / "l14_best" / f"case{i}.v", tb))
        print(i, "PASS", flush=True)
    if args.save:
        args.save.write_text(json.dumps(rows, indent=2) + "\n")
