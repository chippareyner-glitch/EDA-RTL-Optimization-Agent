module fixed_point_subtractor #(
    parameter Q = 15, parameter N = 32
) (input [N-1:0] a, input [N-1:0] b, output [N-1:0] c);
    localparam M = N-1;
    wire [M-1:0] A = a[M-1:0], B = b[M-1:0];
    wire sa = a[M], same = sa ~^ b[M];
    wire [M-1:0] x = A ^ B;
    // Addition propagates when A and B differ, subtraction when equal.
    // Otherwise B is both the carry-out and the borrow-out.
    wire [M-1:0] p = x ^ {M{same}};
    wire [M:0] k;
    assign k[0] = 1'b0;
    genvar i,j;
    for (i=0; i<M-1; i=i+1) begin : carry
        if (i >= 3 && (i+1-3) % 4 == 0) begin : block
            localparam L = i+1-4, H = i;
            wire [4:0] chain;
            assign chain[0] = B[L];
            for (j=0; j<4; j=j+1) begin : chain_bit
                assign chain[j+1] = p[L+j] ? chain[j] : B[L+j];
            end
            (* keep *) wire pass = &p[H:L];
            wire t = chain[4];
            wire next_k = pass ? k[L] : t;
            assign k[i+1] = next_k;
        end else begin : bit_carry
            assign k[i+1] = p[i] ? k[i] : B[i];
        end
    end
    wire [M-1:0] mag = x ^ k[M-1:0];
    // A high group can bypass the low group if any of its bit pairs differ.
    localparam CUT = M>14 ? M-14 : 1;
    wire [M:0] gt;
    assign gt[0] = 0;
    for (i=0; i<M; i=i+1) begin : compare
        // Only opposite signs use the comparison, in which case p == x.
        // At differing bits A == ~B. The high group is ignored on a tie.
        localparam integer PICK = (i < CUT) ? 12 : 0;
        localparam integer MASK = (i < CUT) ? 0 : 4;
        wire decision = ((PICK >> (i%4)) & 1) ? A[i] : ~B[i];
        wire differ = ((MASK >> (i%4)) & 1) ? x[i] : p[i];
        if (i==CUT) assign gt[i+1] = decision;
        else assign gt[i+1] = differ ? decision : gt[i];
    end
    wire greater = (|(p >> CUT)) ? gt[M] : gt[CUT];
    // With equal signs either operand gives sa. A magnitude tie chooses b.
    (* keep *) wire sign_bit = (greater & sa) | (~greater & b[M]);
    wire keep_sign = |{same,mag};
    assign c = {sign_bit & keep_sign, mag};
endmodule
