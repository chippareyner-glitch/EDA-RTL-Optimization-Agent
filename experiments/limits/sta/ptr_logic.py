"""Minimize pointer updates over the reachable LIFO states, including stale FULL on reset."""

from functools import lru_cache
from itertools import product, combinations
from gray_stack import make


@lru_cache(None)
def logic(codes, values, negate):
    # 0b100 is another empty code because FULL holds on reset.
    states = (*codes[:4], codes[4] + 4, 4)
    truth = dict(zip(states, (*values, values[0])))
    ones = {k for k, v in truth.items() if v != negate}
    zeros = set(states) - ones
    implicants = []
    for bits in product([-1, 0, 1], repeat=3):
        terms = [
            ("" if bit else "~") + name
            for name, bit in zip(["ptr[0]", "ptr[1]", "FULL"], bits)
            if bit != -1
        ]
        covered = {k for k in states if all(b == -1 or (k >> j) & 1 == b for j, b in enumerate(bits))}
        if not covered or zeros & covered:
            continue
        implicants.append((covered, terms))

    def cost(solution):
        return sum(len(t) + 1 for k, t in solution)

    solution = min(
        (
            c
            for n in [1, 2, 3]
            for c in combinations(implicants, n)
            if set.union(*(x for x, y in c)) == ones
        ),
        key=cost,
    )
    expr = " | ".join("(" + " & ".join(t) + ")" for _, t in solution)
    return ("~" if negate else "") + "(" + expr + ")"


def build(order, alias, inv, form, keep, reset):
    v = make(order, alias, 0, keep, 0)
    codes = (0, *order, alias)
    start = v.index("                ptr[0] <=")
    end = v.index("                read_valid <= pop")
    change = ""
    for j in range(2):
        push = logic(codes, tuple(k >> j & 1 for k in (*codes[1:], alias)), inv & 1)
        pop = logic(codes, tuple(k >> j & 1 for k in (0, *codes[:4])), inv >> 1)
        change += f"                ptr[{j}] <= RW ? {pop} : {push};\n"
    full = logic(codes, (0, 0, 0, 1, 1), 0)
    next_full = [
        f"RW ? (EMPTY & full_now) : {full}",
        f"(~RW | EMPTY) & {full}",
        f"(~RW | select_slot[1]) & {full}",
    ][form]
    change += f"                FULL <= {next_full};\n"
    v = v[:start] + change + v[end:]
    if reset:
        v = v.replace(
            "if (EN && (Rst || (~RW && EMPTY))) slot0 <= dataIn & {4{~Rst}};",
            "if (EN && Rst) slot0 <= 0;\n        else if (write_en && EMPTY) slot0 <= dataIn;",
        )
    return v


def generate(i):
    assert i == 6
    for a in product([(1, 2, 3), (1, 3, 2), (3, 1, 2)], (1, 2, 3), range(4), range(3), [0, 2], [0, 1]):
        yield "ptr-" + "".join(map(str, (*a[0], *a[1:]))), build(*a)
