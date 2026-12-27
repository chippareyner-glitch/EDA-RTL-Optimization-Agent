module LIFObuffer (
    input [3:0] dataIn, input RW, input EN, input Rst, input clk,
    output EMPTY, output reg FULL, output [3:0] dataOut
);
    // A successful pop leaves the word at the new write position.
    // No live word ever needs clearing. FULL holds its old value during reset.
    reg [2:0] levels;
    wire [3:0] pos = {FULL & levels[0],levels};
    wire [3:0] select_slot = ({pos[2:0],1'b1} & ~pos);
    wire full_now = pos[3];
    assign EMPTY = ~pos[0];
    reg [3:0] slot0, slot1, slot2, slot3;
    reg read_valid, zero;
    wire pop = RW & ~EMPTY;
    (* keep *) wire write_en = EN && !Rst && !RW;
    wire [3:0] word = ({4{select_slot[0]}} & slot0) |
                     ({4{select_slot[1]}} & slot1) |
                     ({4{select_slot[2]}} & slot2) |
                     ({4{select_slot[3]}} & slot3);
    assign dataOut = read_valid ? (zero ? 4'b0 : word) : 4'hx;
    always @(posedge clk) begin
        if (write_en && select_slot[0]) slot0 <= dataIn;
        if (write_en && select_slot[1]) slot1 <= dataIn;
        if (write_en && select_slot[2]) slot2 <= dataIn;
        if (write_en && select_slot[3]) slot3 <= dataIn;
        if (EN) begin
            if (Rst) begin
                levels <= 0;
                zero <= 1'b1;
                read_valid <= 1'b1;
            end else begin
                levels[0] <= RW ? pos[1] : (pos[0] | ~full_now);
                levels[1] <= RW ? pos[2] : pos[0];
                levels[2] <= RW ? full_now : pos[1];
                FULL <= RW ? (EMPTY & full_now) : pos[2];
                read_valid <= pop;
                zero <= 1'b0;
            end
        end
    end
endmodule
