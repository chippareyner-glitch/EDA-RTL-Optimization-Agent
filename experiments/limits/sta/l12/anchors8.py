"""Re-test the group-carry boundaries after changing the terminal update."""

from feedback8 import build as feedback

CASE = 8
HYPOTHESIS = "更新商位写回后，检查哪些组进位和控制中间量确有必要在映射前保留。"
GUARD = "只改变已存在的综合保留属性，未强制实例化特定工艺单元。对最终版本重新执行两条映射和完整验证。"
WIN = "控制重写后可删去不再需要的保留属性，结合实际扇出复测。"
MISS = "进位和控制网络的原有保留点已足够，增加保留组合不会带来净收益。"


def build(mask):
    s = feedback(1, 2, 0, 3, 0, 2)
    for i, name in enumerate(
        ("initiate", "advance", "next_busy", "stay", "gen_mid", "pass_mid", "gl", "gh", "ph")
    ):
        tag = f"(* keep *) wire {name} ="
        assert s.count(tag) == 1
        if mask >> i & 1:
            s = s.replace(tag, f"wire {name} =")
    return s


def generate():
    for mask in range(1, 512):
        if mask.bit_count() <= 4:
            yield [mask], build(mask)
