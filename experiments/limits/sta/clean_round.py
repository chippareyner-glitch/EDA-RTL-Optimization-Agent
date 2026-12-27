"""Repeat a sweep after pruning unused mode wires, which can change the mapping."""

from mapsta import ROOT
import json, re


def generate(i):
    assert i == 2
    d = ROOT / "match/c2"
    candidates = list(map(json.loads, (d / "rows.jsonl").read_text().splitlines()))
    for r in candidates:
        tag = r["tag"]
        if not tag.startswith(("rz-", "lsb-", "rb-", "inc-")):
            continue
        if r["a"] < 0 and r["a"] + 0.1 * r["t"] < 0.2:
            continue
        s = (d / (r["hash"][:16] + ".v")).read_text()
        for item in ("even_mode", "rdn", "rup", "direct"):
            if len(re.findall(r"\b" + item + r"\b", s)) == 1:
                s = re.sub(r"^    wire " + item + r" = .*?;\n", "", s, flags=re.M)
        yield (
            "trim-" + tag,
            s.replace(
                "// Illegal rounding modes poison every result bit.",
                "// Match the all-X arithmetic result for modes 5 through 7.",
            ),
        )
