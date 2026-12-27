"""Search per-recipe constraints directly. Aggregate (area,delay) pruning alone is insufficient."""

from portfolio import natives, REFERENCE
from shortlist import gains


def solve(rows, goal="area", threshold=18.5, minimum=18.55):
    # Each coordinate is a gain. For the area target, maximize timing and vice versa.
    if goal not in ("area", "delay"):
        raise ValueError(goal)
    options = [[] for _ in range(8)]
    objective = "t" if goal == "area" else "a"
    coordinates = [0] if goal == "area" else [1, 2]
    targets = [minimum] + [threshold] * (2 * len(coordinates))
    for r in [*natives(), *rows]:
        i = r["case"] - 1
        baseline = REFERENCE["rows"][i]["original"]["flows"]
        m = r["metrics"]
        if any(a >= b for x, y in zip(m, baseline) for a, b in zip(x, y)):
            continue
        a, t, pin = gains(m, baseline)
        gain = dict(a=a, t=t, pin=pin)
        score = tuple(
            [gain[objective], a if goal == "area" else t]
            + [100 * (1 - x[j] / y[j]) for x, y in zip(m, baseline) for j in coordinates]
        )
        options[i].append((score, dict(r, **gain)))

    def dominates(a, b):
        return all(l >= r for l, r in zip(a, b))

    def reduce(items):
        best = []
        for score, r in sorted(items, key=lambda item: item[0], reverse=True):
            if not any(dominates(q, score) for q, _ in best):
                best.append((score, r))
        return best

    # A feasible suffix cannot exceed the component-wise sum of the remaining maxima.
    options = list(map(reduce, options))
    order = sorted(range(8), key=lambda i: len(options[i]))
    zero = (0,) * (1 + len(targets))
    upper = [zero] * 9

    def plus(x, y):
        return tuple(a + b for a, b in zip(x, y))

    for i in reversed(range(8)):
        choices = options[order[i]]
        upper[i] = plus(upper[i + 1], tuple(map(max, zip(*(s for s, r in choices)))))
    # At a feasible leaf the aggregate gain is at least its minimum. Adding
    # a nonnegative multiple of the surplus also bounds the objective from above.
    weights = (1, 2, 4, 8, 16) if goal == "area" else (0.0625, 0.125, 0.25, 0.5, 1)
    weighted = [[0.0] * 9 for _ in weights]
    for j, lam in enumerate(weights):
        for i in reversed(range(8)):
            weighted[j][i] = weighted[j][i + 1] + max(
                s[0] + lam * (s[1] - minimum) for s, _ in options[order[i]]
            )
    best = float("-inf")
    winner = None

    def search(i, total, chosen):
        nonlocal best, winner
        limit = plus(total, upper[i])
        if limit[0] <= best or any(x < 8 * t for x, t in zip(limit[1:], targets)):
            return
        if any(
            total[0] + lam * (total[1] - i * minimum) + weighted[j][i] < best - 1e-9
            for j, lam in enumerate(weights)
        ):
            return
        if i == 8:
            best = total[0]
            winner = [chosen[j] for j in range(8)]
            return
        j = order[i]
        for score, r in options[j]:
            if total[0] + score[0] + upper[i + 1][0] <= best:
                break
            chosen[j] = r
            search(i + 1, plus(total, score), chosen)

    search(0, zero, {})
    if winner is None:
        raise ValueError("No portfolio clears all thresholds")
    return dict(p=winner, **{k: sum(r[k] for r in winner) / 8 for k in ("a", "t", "pin")})


if __name__ == "__main__":
    import json
    from final3 import ARCHIVE

    rows = list(map(json.loads, ARCHIVE.read_text().splitlines()))
    for args in [("area", 18.5, 18.55), ("area", 18.5, 18.65), ("delay", 20, 20.1)]:
        c = solve(rows, *args)
        print(args, c["a"], c["t"], c["pin"], [(r["family"], r["params"]) for r in c["p"]], flush=True)
