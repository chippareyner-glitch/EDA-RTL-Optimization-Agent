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
        if ((i+1) % 4 == 0) begin : block
            localparam L = i+1-4, H = i;
            wire [4:0] chain;
            assign chain[0] = 1'b0;
            for (j=0; j<4; j=j+1) begin : chain_bit
                assign chain[j+1] = p[L+j] ? chain[j] : B[L+j];
            end
            wire t = chain[4];
            (* keep *) wire next_k = t | ((&p[H:L]) & k[L]);
            assign k[i+1] = next_k;
        end else begin : bit_carry
            assign k[i+1] = p[i] ? k[i] : B[i];
        end
    end
    wire [M-1:0] mag = x ^ k[M-1:0];
    wire [M:0] gt;
    assign gt[0] = 0;
    for (i=0; i<M; i=i+1) begin : compare
        if ((i+1) % 8 == 0) begin : block
            localparam L = i+1-8;
            wire local_gt = A[i:L] > B[i:L];
            assign gt[i+1] = (|x[i:L]) ? local_gt : gt[L];
        end else begin : bit_gt
            assign gt[i+1] = x[i] ? A[i] : gt[i];
        end
    end
    wire nonzero = |mag;
    assign c = {same ? sa : ((sa ~^ gt[M]) & nonzero), mag};
endmodule
