"""Strengthen the LIFO miter with a proved relation between the two encodings."""

from pathlib import Path
import sys
from config_local import ROOT, WORK, GOLD, HERE

sys.path.insert(0, str(ROOT))
from src.tools.yosys_runner import run_yosys


def expose(path, name, decl, body):
    # Add observation ports only. The original processes and assignments are unmodified.
    rtl = path.read_text()
    assert rtl.count("endmodule") == 1
    return (
        rtl.replace("module LIFObuffer", "module " + name, 1)
        .replace(");", ",\n    " + decl + "\n);", 1)
        .replace("endmodule", body + "\nendmodule")
    )


def prove(path, work):
    work.mkdir(parents=True, exist_ok=True)
    gold = expose(
        GOLD / "case6/rtl.v",
        "ref_stack",
        "output [2:0] ptr, output [15:0] words",
        "assign ptr = SP;\nassign words = {stack_mem[0], stack_mem[1], stack_mem[2], stack_mem[3]};",
    )
    gate = expose(
        path,
        "opt_stack",
        "output [3:0] used, output [15:0] words",
        "assign used = pos;\nassign words = {slot3,slot2,slot1,slot0};",
    )
    miter = """
module stack_miter(input [3:0] din, input rw, en, rst, clk, output bad);
    wire [5:0] a, b;
    wire [2:0] sp;
    wire [3:0] used;
    wire [15:0] ra, rb;
    ref_stack r(din,rw,en,rst,clk,a[5],a[4],a[3:0],sp,ra);
    opt_stack u(din,rw,en,rst,clk,b[5],b[4],b[3:0],used,rb);
    // Either fully uninitialised or one of the five legal depths.
    wire cold = sp === 3'bxxx;
    wire legal = ((sp <= 4) === 1'b1);
    wire [3:0] expected = 4'hf >> sp;
    wire [3:0] mismatch;
    genvar i;
    for (i=0; i<4; i=i+1) begin : inv
        assign mismatch[i] = (expected[i] === 1'b1) &&
            (ra[4*i+:4] !== rb[4*i+:4]);
    end
    assign bad = (a !== b) || !(cold || legal) ||
                 (used !== expected) || (|mismatch);
endmodule
"""
    (work / "stack.v").write_text(gold + "\n" + gate + "\n" + miter)
    script = """read_verilog -sv stack.v
hierarchy -check -top stack_miter
proc
flatten
memory_map
opt_dff -keepdc
opt_expr -keepdc
opt_merge
opt_clean
check -assert
tee -o induction.txt sat -verify -tempinduct -set-def-inputs -set-init-undef -prove bad 0 -maxsteps 4 -show-ports -show sp -show used -show a -show b
clk2fflogic
opt_clean
tee -o clock.txt sat -verify -seq 5 -set-def-inputs -set-init-undef -prove bad 0 -show-ports
"""
    run_yosys(script, work, name="stack", timeout=45)
    assert "Induction step proven: SUCCESS!" in (work / "induction.txt").read_text()
    assert "SUCCESS!" in (work / "clock.txt").read_text()
    return True, "Stack pointer, live words and all outputs proved by SAT induction + 5-step clock BMC."


if __name__ == "__main__":
    print(prove(HERE / "cases/case6.v", WORK / "invariant"))
