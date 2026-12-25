"""A small action space for a single model decision after two deterministic probes."""
import json


def first_pair(info):
    # A balanced gate pass often helps compare/subtract chains; otherwise try sharing.
    first = next(iter(info["source"]), "sklansky-level-opt")
    post = "xsafe-gates-bal" if "cmp_sub_chain" in info["hints"] else "xsafe-simple-gates"
    return [["gold", first], ["prev", post]]


def options(info, history):
    seed = history[0].get("id", "gold")
    arithmetic_parent = seed if history[0]["recipe"] in info["source"] else "gold"
    tried = {(row["parent"], row["recipe"]) for row in history}
    pairs = []
    if any(info["cells"].get(op) for op in ("$add", "$sub")):
        for tree, post in [("sklansky-arith", "xsafe-simple-bal"),
                           ("brent-kung-arith", "xsafe-aig-rw-rf-bal"),
                           ("kogge-stone-arith", "xsafe-simple-bal")]:
            pairs.append([[arithmetic_parent, tree], ["prev", post]])
    for a, b in [("xsafe-deepsyn", "xsafe-level-aig"),
                 ("xsafe-aig-rw-rf-bal", "xsafe-dc2-bal-rw"),
                 ("xsafe-simple-bal", "xsafe-share")]:
        pairs.append([[seed, a], [seed, b]])
    return [p for p in pairs if all(tuple(step) not in tried for step in p)]


def menu_prompt(info, history, choices):
    feedback = [[r.get("id"), r["recipe"], r.get("metrics")] for r in history]
    return ("Choose a hardware synthesis experiment to reduce area and delay_ps vs gold. "
            "Minimize .5*area_ratio+.3*delay_ratio. Depth is diagnostic. "
            "prev chains the two operations; otherwise both use the named parent. "
            "Sklansky targets long carry chains, Brent-Kung limits fanout and area, "
            "Kogge-Stone targets speed at area cost. Balance may repair slow paths. "
            "Deep synthesis explores area. Return ONLY a single zero-based index. "
            + json.dumps([info["cells"], info["hints"], info["gold"], feedback,
                          dict(enumerate(choices))], separators=(",", ":")))


def select_pair(answer, choices):
    index = int(answer.strip())
    if not 0 <= index < len(choices):
        raise ValueError("Menu selection out of bounds")
    return choices[index]


def prior_pair(info, batch, history):
    """Non-LLM control informed by Phase 25 traces. Reads no case names."""
    cells = info["cells"]
    if set(cells) == {"$mux"} and info["source"]:
        if batch == 0:
            return [["gold", info["source"][0]], ["prev", "xsafe-share"]]
        return [[history[1].get("id", "gold"), "xsafe-deepsyn"], ["prev", "xsafe-gates-bal"]]
    if batch == 0:
        return first_pair(info)
    pairs = options(info, history)
    # Prefer compact fanout for isolated adders, shallow trees on reset-heavy paths.
    if cells.get("$add") == 1:
        target = "brent-kung-arith"
    elif cells.get("$adff") and cells.get("$mux", 0) > cells.get("$adff", 0):
        target = "kogge-stone-arith"
    elif cells.get("$sub") and not cells.get("$add"):
        target = "xsafe-simple-bal"
    else:
        target = "sklansky-arith"
    return next((pair for pair in pairs if pair[0][1] == target), pairs[-1])
