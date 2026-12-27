"""Store adjacent stack occupancy flags in selectable polarity to shorten writes."""

from random import Random
from slot6 import build as slot

CASE = 6


def build(inv, wr, hold, form, rev, up, dec, mode, read, fl):
    # Reuse the slot-zero reset logic and read-valid convention.
    s = slot(0, wr, 1, 0, hold, 0, form, 0, rev)
    a = s.index("    reg [1:0] ptr;")
    b = s.index("    reg [3:0] slot0")
    s = s[:a] + f"""    reg [2:0] state;
    wire [2:0] levels = state ^ 3'd{inv};
    assign EMPTY = ~levels[0];
    wire full_now = FULL & levels[0];
    wire [3:0] pos = {{full_now, levels}};
    wire [3:0] select_slot = {{levels[2] & ~FULL, levels[1] & ~levels[2],
                              levels[0] & ~levels[1], EMPTY}};
""" + s[b:]
    s = s.replace("(ptr == 2'd2)", "levels[2]" if read else "select_slot[3]")
    a = s.index("        if (write_en & select_slot[1])")
    upper = ["(levels[0] | ~levels[1])", "(~levels[2] | levels[0])", "(levels[0] | ~full_now)"][up]
    flag = ["(EMPTY & full_now)", "(EMPTY & levels[1])", "(EMPTY & levels[2])"][fl]
    body = ""
    defs = ""
    for i in range(1, 4):
        e = f"write_en & select_slot[{i}]"
        if dec >> (i - 1) & 1:
            e = f"(write_en & levels[{i-1}]) & ~levels[{i}]" if i < 3 else "can_write & levels[2]"
        if mode >> (i - 1) & 1:
            defs += f"    (* keep *) wire we{i} = {e};\n"
            e = f"we{i}"
        body += f"        slot{i} <= ({e}) ? dataIn : slot{i};\n"
    s = s[:a] + body + f"""        if (EN) begin
            if (Rst) begin
                state <= 3'd{inv};
                read_valid <= 1'b1;
            end else begin
                state <= (RW ? {{full_now, levels[2:1]}} : {{levels[1:0], {upper}}}) ^ 3'd{inv};
                FULL <= RW ? {flag} : levels[2];
                read_valid <= pop;
            end
        end
    end
endmodule
"""
    return s.replace("    always @(posedge clk)", defs + "    always @(posedge clk)")


def generate():
    rng = Random(658)
    for _ in range(470):
        k = tuple(
            rng.choice(opts)
            for opts in (
                range(8),
                range(4),
                [0, 1, 2, 4, 8, 8, 9, 12, 15],
                range(4),
                [0, 1],
                range(3),
                range(8),
                [0, 0, 1, 2, 3, 4, 7],
                [0, 1, 1],
                range(3),
            )
        )
        yield k, build(*k)
