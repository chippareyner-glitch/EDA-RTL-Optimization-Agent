"""SAT miter for replacing an idle flag and a ninth divisor bit."""

from config_local import WORK, GOLD, HERE
from prove_stack import run_yosys


def expose(path, name, source):
    rtl = path.read_text()
    assert rtl.count("endmodule") == 1
    ports = """, output [3:0] count_o, output active, output [15:0] state_o,
    output [8:0] neg_o, output [1:0] signs_o
);"""
    signs = "{dividend_save[7],dividend_save[7]^divisor_save[7]}" if source else "{neg_r,neg_q}"
    nd = "NEG_DIVISOR" if source else "{|NEG_DIVISOR,NEG_DIVISOR}"
    obs = f"""
    assign count_o=cnt;
    assign active=start_cnt;
    assign state_o=SR;
    assign signs_o={signs};
    assign neg_o={nd};
endmodule
"""
    return (
        rtl.replace("module verified_radix2_div", "module " + name, 1)
        .replace(");", ports, 1)
        .replace("endmodule", obs)
    )


def prove(path, work):
    work.mkdir(parents=True, exist_ok=True)
    ref = expose(GOLD / "case8/rtl.v", "ref_div", True)
    cand = expose(path, "new_div", False)
    miter = """
module div_miter(input clk,rst,input [7:0] x,y,input sign,valid,ready,output bad);
    wire [16:0] a,b;
    wire [3:0] ca,cb;
    wire live_a, live_b;
    wire [15:0] sa,sb;
    wire [8:0] na,nb;
    wire [1:0] ga,gb;
    ref_div r(clk,rst,x,y,sign,valid,a[16],ready,a[15:0],ca,live_a,sa,na,ga);
    new_div u(clk,rst,x,y,sign,valid,b[16],ready,b[15:0],cb,live_b,sb,nb,gb);
    wire cold = (ca === 4'bxxxx);
    wire known_count = ((ca <= 8) === 1'b1);
    wire cold_ok = ({a,sa,ga,na} === 44'bx);
    wire warm_ok = ((^({a[16],sa,ga}) !== 1'bx) &&
                   ((live_a === 1'b0) || ((^na) !== 1'bx)));
    // Strengthen the induction conclusion, with no additional assumptions.
    // A live remainder is shifted once, a stalled one is already reduced.
    // The source does not initialize the divisor on reset, but clears SR.
    wire [7:0] rem = sa[15:8];
    wire [8:0] magnitude = 9'd0 - na;
    wire [8:0] limit = live_a ? {magnitude[7:0],1'b0} : magnitude;
    wire range_ok = (rem === 8'd0) ||
                    (((^na) !== 1'bx) && ((na == 0) ||
                     ((na > 9'd256) && ({1'b0,rem} < limit))));
    assign bad = (a !== b) || (ca !== cb) || (sa !== sb) ||
                 (live_a !== live_b) || (live_a !== (|ca)) ||
                 (ga !== gb) || (na !== nb) ||
                 !(cold ? cold_ok : (known_count && warm_ok && range_ok));
endmodule
"""
    (work / "div.v").write_text(ref + "\n" + cand + "\n" + miter)
    script = """read_verilog -sv div.v
hierarchy -check -top div_miter
proc
flatten
memory_map
opt_dff -keepdc
opt_expr -keepdc
opt_merge
opt_clean
check -assert
tee -o induction.txt sat -verify -tempinduct -set-def-inputs -set-init-undef -prove bad 0 -maxsteps 3 -show-ports -show-public
clk2fflogic
opt_clean
tee -o clock.txt sat -verify -seq 5 -set-def-inputs -set-init-undef -prove bad 0 -show-ports
"""
    run_yosys(script, work, name="div", timeout=60)
    assert "Induction step proven: SUCCESS!" in (work / "induction.txt").read_text()
    assert "SUCCESS!" in (work / "clock.txt").read_text()
    return True, "Radix state relation, remainder bounds and all outputs proved by SAT induction + 5-step clock BMC."


if __name__ == "__main__":
    print(prove(HERE / "cases/case8.v", WORK / "radix_inv"))
