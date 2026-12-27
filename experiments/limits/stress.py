"""Extra directed and pseudo-random stimuli. No changes to the benchmark RTL/TBs."""

from config_local import GOLD

PATTERNS = {
    1: ("all shifts and operands", """{ctrl,in} = k[10:0];"""),
    2: (
        "all modes incl. X, ties, exact zero, overflow",
        """
        {effective_subtraction_i,sign_i,rnd_mode_i,round_sticky_bits_i}=k[6:0];
        case (k[9:7])
            0: abs_value_i=0;
            1: abs_value_i=24'hffffff;
            2: abs_value_i=24'hfffffe;
            3: abs_value_i=24'h1ff;
            default: abs_value_i=rnd[23:0];
        endcase""",
    ),
    3: (
        "equal magnitudes, zero wrap and sign ties",
        """
        a={k[0],rnd[30:0]};
        b[31]=k[1];
        case(k[3:2])
            0: b[30:0]=rnd[30:0];
            1: b[30:0]=-rnd[30:0];
            2: b[30:0]=rnd[30:0]-1;
            3: b[30:0]=0;
        endcase""",
    ),
    4: (
        "all divisors, equal and adjacent candidates, wrap",
        """
        B=k[7:0];
        A={B,rnd[15:8]};
        case(k[10:8])
            1: A=A+256;
            2: A=A-256;
            3: A=B;
            4: A=16'hffff;
            5: A=0;
            6: A=B+1;
            7: A=B-1;
        endcase""",
    ),
    5: (
        "full-scale sums, pauses and asynchronous reset",
        """
        rst_n=(k%53!=0);
        data_in=(k[4] ? 8'hff : rnd[15:8]);
        valid_in=rnd[23];""",
    ),
    6: (
        "overflow, underflow, stalls, reset when full",
        """
        EN=k[4:0]<18 ? 1 : rnd[25];
        Rst=(k[4:0]==0) || (k[4:0]==7) || (rnd[31:28]==0);
        RW=k[4:0]<8 ? 0 : k[4:0]<18 ? 1 : rnd[24];
        dataIn=rnd[15:12];""",
    ),
    7: (
        "carry across all chunks, bubbles and reset mid-flight",
        """
        rst_n=(k%47!=0);
        i_en=rnd[25];
        adda=k[2] ? 64'hffffffffffffffff : {rnd,~rnd};
        addb=k[3] ? 64'b1 : {~rnd,rnd};""",
    ),
    8: (
        "zero divisor, changing sign, backpressure and aborts",
        """
        rst=(k%79==0);
        dividend=rnd[23:16];
        divisor=(k[5:4]==0) ? 8'b0 : rnd[15:8];
        sign=rnd[27];
        opn_valid=rnd[25];
        res_ready=rnd[26] & rnd[28];""",
    ),
}


def stimulus(i, work):
    title, body = PATTERNS[i]
    prefix = (GOLD / f"tb/case{i}_tb.v").read_text().split("    rnd = __SEED__;")[0]
    init = "clk=0;" if i >= 5 else ""
    step = "#3; clk=1; #3; clk=0; #2;" if i >= 5 else "#8;"
    tb = work / "stress.v"
    tb.write_text(prefix + f"""    rnd = __SEED__;
    {init}
    for(k=0; k<2048; k=k+1) begin
        rnd=rnd*1664525+1013904223;
        {body}
        {step}
    end
    $finish;
  end
endmodule
""")
    return tb, title
