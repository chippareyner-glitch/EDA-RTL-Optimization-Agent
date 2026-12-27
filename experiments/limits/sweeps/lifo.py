from explore import sweep, product


def lifo(encoding, output, clear, opt, mode):
    if encoding == 0:
        state = """    reg [3:0] pos;
    wire [3:0] select_slot = pos;
    wire full_now = ~|pos;
    assign EMPTY = pos[0];"""
        inc = "{pos[2:0],1'b0}"
        dec = "{full_now,pos[3:1]}"
        reset = "4'b0001"
    elif encoding == 1:
        state = """    reg [3:0] pos;
    wire [3:0] select_slot = ({pos[2:0],1'b1} & ~pos);
    wire full_now = pos[3];
    assign EMPTY = ~pos[0];"""
        inc = "{pos[2:0],1'b1}"
        dec = "{1'b0,pos[3:1]}"
        reset = "0"
    else:
        state = """    reg [2:0] pos;
    wire [3:0] select_slot = 4'b0001 << pos;
    wire full_now = pos[2];
    assign EMPTY = ~|pos;"""
        inc = "pos + 1'b1"
        dec = "pos - 1'b1"
        reset = "0"
    old = ["slot0", "slot1", "slot2", "slot3"]
    wr = ["EN && !Rst && !RW", "EN && !Rst && push"][mode]
    rd = " |\n                     ".join(
        f"({{4{{select_slot[{i}]}}}} & {s})" for i, s in enumerate(old)
    )
    if output == 1 and encoding == 2:
        rd = "pos[1] ? (pos[0] ? slot3 : slot2) : (pos[0] ? slot1 : slot0)"
    elif output == 1:
        rd = "select_slot[0] ? slot0 : select_slot[1] ? slot1 : select_slot[2] ? slot2 : slot3"
    upd = f"if (push) pos <= {inc};\n                else if (pop) pos <= {dec};"
    ff = [
        "push ? select_slot[3] : (pop ? 1'b0 : full_now)",
        "RW ? (EMPTY & full_now) : (full_now | select_slot[3])",
        "pop ? 1'b0 : (full_now | (push & select_slot[3]))",
    ][opt]
    rst = (
        "            if (Rst) begin\n                pos <= "
        + reset
        + ";\n"
        + ("                zero <= 1'b1;\n" if not clear else "")
        + "                read_valid <= 1'b1;\n            end else begin"
    )
    arr = "\n".join(
        f"        if (write_en && select_slot[{i}]) {s} <= dataIn;" for i, s in enumerate(old)
    )
    if clear:
        arr = "        if (EN && Rst) slot0 <= 0;\n        else " + arr.lstrip()
    return f"""module LIFObuffer (
    input [3:0] dataIn, input RW, input EN, input Rst, input clk,
    output EMPTY, output reg FULL, output [3:0] dataOut
);
    // A successful pop leaves the word at the new write position.
    // No live word ever needs clearing. FULL holds its old value during reset.
{state}
    reg [3:0] slot0, slot1, slot2, slot3;
    reg read_valid{'' if clear else ', zero'};
    wire push = ~RW & ~full_now;
    wire pop = RW & ~EMPTY;
    wire write_en = {wr};
    wire [3:0] word = {rd};
    assign dataOut = read_valid ? {'word' if clear else "(zero ? 4'b0 : word)"} : 4'hx;
    always @(posedge clk) begin
{arr}
        if (EN) begin
{rst}
                {upd}
                FULL <= {ff};
                read_valid <= pop;
{'' if clear else "                zero <= 1'b0;"}
            end
        end
    end
endmodule
"""


if __name__ == "__main__":
    sweep(
        6,
        "lifo",
        [
            ("".join(map(str, a)), lifo(*a))
            for a in product(range(3), range(2), range(2), range(3), range(2))
        ],
    )
