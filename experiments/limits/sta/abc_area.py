"""Extra variants for the earlier project ABC stime flow, independent of the STA portfolios."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sweeps"))
from explore import sweep, product
from sub_groups import build
from gray_stack import make as gray
from compact_acc import build as accum
from itertools import permutations


def sub_iter():
    for w, k, form, h in product([4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14], range(7), [0, 4], [0, 1]):
        v = build(w, 40, 1, k, form)
        if not h:
            v = v.replace("(* keep *) wire next_k", "wire next_k")
        yield "_".join(map(str, (w, k, form, h))), v


def acc_iter():
    for w, kind, form, load, carry in product([3, 4, 5, 6, 7], [0, 1, 2], [0, 1, 2], [0, 1], [0, 1]):
        v = accum(w, form, 0, carry, 0)
        if kind == 1:
            v = v.replace(
                "phase <= {phase[0], go & ~phase[1]};", "if (go) phase <= {phase[0], ~phase[1]};"
            )
        if kind == 2:
            v = v.replace(
                "phase <= {phase[0], go & ~phase[1]};", "if (go | more) phase <= {phase[0], ~phase[1]};"
            )
        if load:
            v = v.replace("data_out[9] | (co & data_out[8])", "data_out[9] ^ (co & data_out[8])")
        yield "_".join(map(str, (w, kind, form, load, carry))), v


if __name__ == "__main__":
    sweep(
        6,
        "extra6",
        [
            ("".join(map(str, (*a[0], *a[1:]))), gray(*a))
            for a in product(permutations([1, 2, 3]), [1, 2, 3], [0, 1], [0, 1, 2, 3], [0, 1])
        ],
        3,
    )
    sweep(3, "extra3", list(sub_iter()), 3)
    sweep(5, "extra5", list(acc_iter()), 3)
