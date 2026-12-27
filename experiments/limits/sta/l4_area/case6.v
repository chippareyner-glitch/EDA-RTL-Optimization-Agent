module LIFObuffer (
    input [3:0] dataIn, input RW, input EN, input Rst, input clk,
    output EMPTY, output FULL, output [3:0] dataOut
);
    // A successful pop leaves the word at the new write position.
    // No live word ever needs clearing. FULL holds its old value during reset.
    reg [1:0] ptr;
    reg full_n;
    assign FULL = ~full_n;
    wire [3:0] select_slot = {((ptr == 2'd2) & ~FULL), (ptr == 2'd3), (ptr == 2'd1), (ptr == 2'd0)};
    assign EMPTY = ~|ptr;
    wire full_now = FULL & ~EMPTY;
    wire [3:0] pos = {full_now, full_now | select_slot[3],
                      full_now | (|select_slot[3:2]), ~EMPTY};
    reg [3:0] slot0, slot1, slot2, slot3;
    reg read_valid;
    wire pop = RW & ~EMPTY;
    (* keep *) wire active = EN & ~Rst;
    wire write_en = active & ~RW;
    wire can_write = write_en & ~FULL;
    wire [3:0] word = ({4{select_slot[0]}} & slot0) |
                     ({4{select_slot[1]}} & slot1) |
                     ({4{select_slot[2]}} & slot2) |
                     ({4{(ptr == 2'd2)}} & slot3);
    assign dataOut = read_valid ? word : 4'hx;
    always @(posedge clk) begin
        if ((EN & Rst) | (write_en & EMPTY)) slot0 <= {4{~Rst}} & dataIn;
        if (write_en & select_slot[1]) slot1 <= dataIn;
        if (write_en & select_slot[2]) slot2 <= dataIn;
        if (can_write & (ptr == 2'd2)) slot3 <= dataIn;
        if (EN) begin
            if (Rst) begin
                ptr <= 0;
                read_valid <= 1'b1;
            end else begin
                ptr[0] <= RW ? ((ptr[1] & ~FULL)) : ((~ptr[1]));
                ptr[1] <= RW ? ((~ptr[0] & ptr[1])) : ((ptr[1]) | (ptr[0]));
                full_n <= ~(RW ? (EMPTY & full_now) : ((~ptr[0] & ptr[1])));
                read_valid <= pop;

            end
        end
    end
endmodule
