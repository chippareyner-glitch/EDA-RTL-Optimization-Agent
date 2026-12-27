"""Small Nangate45 Liberty timing-table reader for Yosys specify primitives."""

from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import re
import sys
from statistics import mean, median

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config_local import LIB


def groups(text, name):
    rx = re.compile(r"(?m)^\s*?" + name + r"\s*\(\s*(\w*)\s*\)\s*\{")
    for m in rx.finditer(text):
        depth = 1
        for c in re.finditer("[{}]", text[m.end() :]):
            depth += 1 if c[0] == "{" else -1
            if not depth:
                yield m[1], text[m.end() : m.end() + c.start()]
                break


def field(block, name):
    m = re.search(r"\b" + name + r'\s*:\s*"?([\w.]+)', block)
    return m[1] if m else ""


def tables(s, label):
    for _, table in groups(s, label):
        data = table.split("values", 1)[1]
        rows = [
            tuple(float(v) * 1000 for v in row.split(",")) for row in re.findall(r'"([^"]+)"', data)
        ]
        if not rows:
            raise ValueError(label)
        yield rows


@lru_cache
def parse():
    text = LIB.read_text()
    if field(text, "time_unit") != "1ns":
        raise ValueError("Expected ns")
    info = {}
    for name, cell in groups(text, "cell"):
        if not name.endswith("_X1"):
            continue
        dirs = {}
        arcs = defaultdict(list)
        for p, pin in groups(cell, "pin"):
            dirs[p] = field(pin, "direction")
            for _, t in groups(pin, "timing"):
                src = field(t, "related_pin")
                tp = field(t, "timing_type")
                if tp not in ("", "combinational", "rising_edge", "setup_rising"):
                    continue
                kind = "setup" if tp == "setup_rising" else "ff" if tp == "rising_edge" else "comb"
                for edge in ["rise", "fall"]:
                    table_name = edge + "_constraint" if kind == "setup" else "cell_" + edge
                    for table in tables(t, table_name):
                        arcs[src, p, kind].append(table)
        if arcs:
            info[name] = (dirs, arcs)
    return info


def sample(t, method):
    if method in ("mean", "median", "max", "min"):
        return dict(mean=mean, median=median, max=max, min=min)[method]([a for r in t for a in r])
    if len(t) == 3:
        return t[1][1]
    i, j = map(int, method)
    return t[i][j]


def model(method="33", rounder=round):
    by_cell = method.startswith("cell")
    if by_cell:
        method = method[4:]
    spec = {}
    for name, (pins, arcs) in parse().items():
        ports = ", ".join(v + " " + k for k, v in pins.items())
        lines = [f"(* blackbox *) module {name}({ports});", "specify"]
        for (src, dst, kind), ts in arcs.items():
            if by_cell and kind == "comb":
                ts = [t for (_, port, ty), tt in arcs.items() if port == dst and ty == kind for t in tt]
            d = max(0, rounder(max(sample(t, method) for t in ts)))
            if kind == "comb":
                lines.append(f"({src} => {dst}) = {d};")
            elif kind == "ff":
                lines.append(f"(posedge {src} => ({dst} : D)) = {d};")
            else:
                lines.append(f"$setup({dst}, posedge {src}, {d});")
        spec[name] = "\n".join(lines + ["endspecify", "endmodule", ""])
    return spec


if __name__ == "__main__":
    for method in ["33", "mean", "median", "23", "32", "34", "43"]:
        s = model(method)
        print(method, len(s), s["MUX2_X1"].splitlines()[2:5], s["DFF_X1"].splitlines()[2:5])
