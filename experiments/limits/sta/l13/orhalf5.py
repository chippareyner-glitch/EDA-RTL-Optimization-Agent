"""Use the no-generate condition on an arbitrary subset of half sums."""

from run13 import parent

CASE = 5
HYPOTHESIS = "累加器的生成项为真就意味着门控后或传播为真，逐位尝试用已有的反向生成项替代半和异或。"
GUARD = "传播项必须用门控后的操作数，进位旁路中未经门控的传播信号不能用于求和。"
WIN = "先验证生成蕴含传播，再按各位扇出选择半和门型。"
MISS = "改用反向生成项虽能减小面积，但增加的时延抵消了收益。"


def build(mask):
    new = f"""    // A generated carry implies p. In that case the half sum is zero.
    localparam [7:0] USE_NG = 8'h{mask:02x};
    wire [7:0] half_sum;
    genvar j;
    for (j=0; j<8; j=j+1) begin : sum_bit
        assign half_sum[j] = USE_NG[j] ? (p[j] & ng[j]) : (p[j] ^ g[j]);
    end"""
    return parent(5).replace("    wire [7:0] half_sum = p ^ g;", new)


def generate():
    for m in range(1, 256):
        yield [m], build(m)
