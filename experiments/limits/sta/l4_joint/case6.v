module LIFObuffer (
    input [3:0] dataIn, input RW, input EN, input Rst, input clk,
    output EMPTY, output reg FULL, output [3:0] dataOut
);
    // A successful pop leaves the word at the new write position.
    // No live word ever needs clearing. FULL holds its old value during reset.
    reg [1:0] addr;
    wire [1:0] ptr = addr ^ 2'd3;
    wire [3:0] select_slot = {((ptr == 2'd2) & ~FULL), (ptr == 2'd3), (ptr == 2'd1), (ptr == 2'd0)};
    assign EMPTY = ~|ptr;
    wire full_now = FULL & ~EMPTY;
    wire [3:0] pos = {full_now, full_now | select_slot[3],
                      full_now | (|select_slot[3:2]), ~EMPTY};
    reg [3:0] slot0, slot1, slot2, slot3;
    reg read_valid;
    wire pop = RW & ~EMPTY;
    wire active = EN & ~Rst;
    wire write_en = active & ~RW;
    wire can_write = write_en & ~FULL;
    wire [3:0] word = ({4{select_slot[0]}} & slot0) |
                     ({4{select_slot[1]}} & slot1) |
                     ({4{select_slot[2]}} & slot2) |
                     ({4{(ptr == 2'd2)}} & slot3);
    assign dataOut = read_valid ? word : 4'hx;
    wire write0 = write_en & EMPTY;
    wire keep0 = ~EN | (~Rst & ~(~RW & EMPTY));
    always @(posedge clk) begin
        slot0 <= ({4{write0}} & dataIn) | ({4{keep0}} & slot0);
        slot1 <= ({4{write_en & select_slot[1]}} & dataIn) | ({4{~(write_en & select_slot[1])}} & slot1);
        slot2 <= ({4{write_en & select_slot[2]}} & dataIn) | ({4{~(write_en & select_slot[2])}} & slot2);
        slot3 <= ({4{can_write & (ptr == 2'd2)}} & dataIn) | ({4{~(can_write & (ptr == 2'd2))}} & slot3);
        if (EN) begin
            if (Rst) begin
                addr <= 2'd3;
                read_valid <= 1'b1;
            end else begin
                addr[0] <= ~(RW ? ((ptr[1] & ~FULL)) : ((~ptr[1])));
                addr[1] <= ~(RW ? ((~ptr[0] & ptr[1])) : ((ptr[1]) | (ptr[0])));
                FULL <= RW ? (EMPTY & full_now) : ((~ptr[0] & ptr[1]));
                read_valid <= pop;

            end
        end
    end
endmodule
