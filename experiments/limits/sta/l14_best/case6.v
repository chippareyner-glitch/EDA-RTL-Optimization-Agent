module LIFObuffer (
    input [3:0] dataIn, input RW, input EN, input Rst, input clk,
    output EMPTY, output reg FULL, output [3:0] dataOut
);
    // A successful pop leaves the word at the new write position.
    // No live word ever needs clearing. FULL holds its old value during reset.
    reg [2:0] state;
    wire [2:0] levels = state ^ 3'd0;
    assign EMPTY = ~levels[0];
    wire full_now = FULL & levels[2];
    wire [3:0] pos = {full_now, levels};
    reg [3:0] inverted, inv1, inv2, inv3;
    wire [3:0] slot1 = ~inv1;
    wire [3:0] slot2 = ~inv2;
    wire [3:0] slot3 = ~inv3;
    wire [3:0] slot0 = ~inverted;
    reg read_valid;
    wire pop = RW & ~EMPTY;
    (* keep *) wire rd1 = ~(levels[0] & ~levels[1]);
    (* keep *) wire rd2 = ~(levels[1] & ~levels[2]);
    // Decode the two outer slots and the two middle slots separately.
    // Both middle enables are active low.
    wire [3:0] part0 = ~(({4{EMPTY}} & slot0) | ({4{levels[2]}} & slot3));
    wire [3:0] part1 = ~(~({4{~(~rd1)}} | ~slot1) | ~({4{~(~rd2)}} | ~slot2));
    wire [3:0] word = ~part0 | ~part1;
    assign dataOut = read_valid ? word : 4'hx;
    // On an enabled cycle the old read port is discarded. Slots at
    // or above the old depth are free. A pop reads the slot just below it.
    wire w1 = EN & ~levels[1];
    wire w2 = EN & ~levels[2];
    wire w3 = EN & ~FULL;
    wire keep0 = ~(EN & (Rst | EMPTY));
    wire lo = levels[1] | (~RW & ~levels[2]);
    wire middle = (levels[0] & (~RW | levels[2]));
    wire hi = levels[1] & (~RW | FULL);
    wire next_full = (~RW & levels[2]) | (EMPTY & full_now);
    always @(posedge clk) begin
        inverted <= ~(({4{EN & ~Rst & EMPTY}} & dataIn) | ({4{keep0}} & slot0));
        inv1 <= w1 ? ~dataIn : inv1;
        inv2 <= ({4{w2}} & ~dataIn) | ({4{~w2}} & inv2);
        inv3 <= w3 ? ~dataIn : inv3;
        if (EN) state <= ({3{~Rst}} & {hi,middle,lo}) ^ 3'd0;
        if (EN && !Rst) FULL <= next_full;
        if (EN) read_valid <= Rst | pop;
    end
endmodule
