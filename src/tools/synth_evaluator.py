"""Nangate45 area, longest combinational depth, and critical-path extraction."""

from collections import defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache
import json
import os
from pathlib import Path
import re

from src.config import YOSYS_DIR, yosys_config
from src.tools.yosys_runner import check_top, run_yosys, yosys_path


@dataclass(frozen=True)
class Metrics:
    area: float
    depth: int
    delay_ps: float | None = None


def parse_abc_stime(log_text):
    """Extract real Liberty timing (ps) and critical-path endpoints from ABC `stime -p`."""
    info = {
        "delay_ps": None,
        "abc_area": None,
        "abc_gates": None,
        "wire_load": None,
        "start_point": None,
        "end_point": None,
        "path_stages": [],
    }
    matches = list(re.finditer(
        r'WireLoad\s*=\s*"([^"]*)"\s+Gates\s*=\s*(\d+).*?Area\s*=\s*([0-9.]+).*?Delay\s*=\s*([0-9.]+)\s*ps',
        log_text,
    ))
    if matches:
        m = matches[-1]
        info["wire_load"] = m.group(1)
        info["abc_gates"] = int(m.group(2))
        info["abc_area"] = float(m.group(3))
        info["delay_ps"] = float(m.group(4))
        tail = log_text[m.end() :]
        sp = re.search(r"Start-point\s*=\s*([^\r\n.]+)", tail)
        ep = re.search(r"End-point\s*=\s*([^\r\n.]+)", tail)
        if sp:
            info["start_point"] = sp.group(1).strip()
        if ep:
            info["end_point"] = ep.group(1).strip()
        stages = re.findall(r"ABC:\s+Path\s+\d+\s+--\s+\d+\s*:\s*\d+\s+\d+\s+(\S+)\s+A\s*=\s*[0-9.]+\s+Df\s*=\s*([0-9.]+)", tail)
        info["path_stages"] = [f"{cell}({df}ps)" for cell, df in stages[:32]]
    return info


@lru_cache(maxsize=8)
def library_cells(path, mtime):
    # Sequential boundaries come from Liberty semantics, including latches.
    cells = {}
    current = None
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        match = re.match(r'\s*cell\s*\(\s*"?([\w.$-]+)"?\s*\)', line)
        if match:
            current = match[1]
            cells[current] = False
        elif current and re.match(r"\s*(?:ff|latch)(?:_bank)?\s*\(", line):
            cells[current] = True
    return cells


def _trace_combinational_graph(module, library):
    """Build DAG of mapped combinational cells and track longest-path predecessors."""
    comb = {}
    drivers = {}
    cell_types = {}
    cell_out_bits = {}
    seq_count = 0
    for name, cell in module["cells"].items():
        kind = cell["type"]
        if kind == "$scopeinfo":
            continue
        if kind not in library:
            raise RuntimeError(f"Cell {kind!r} did not map to the Liberty library.")
        if library[kind]:
            seq_count += 1
            continue
        cell_types[name] = kind
        inputs = set()
        outs = []
        for port, bits in cell["connections"].items():
            direction = cell["port_directions"][port]
            if direction == "output":
                for bit in bits:
                    if isinstance(bit, int):
                        drivers[bit] = name
                        outs.append(bit)
            elif direction == "input":
                inputs.update(bit for bit in bits if isinstance(bit, int))
            else:
                raise RuntimeError(f"Unsupported mapped bidirectional pin {kind}.{port}")
        comb[name] = inputs
        cell_out_bits[name] = outs

    users = defaultdict(list)
    incoming = {}
    for name, inputs in comb.items():
        sources = {drivers[bit] for bit in inputs if bit in drivers}
        incoming[name] = len(sources)
        for source in sources:
            users[source].append(name)
    queue = deque(name for name in comb if incoming[name] == 0)
    levels = dict.fromkeys(comb, 1)
    parent = dict.fromkeys(comb, None)
    visited = 0
    while queue:
        name = queue.popleft()
        visited += 1
        for consumer in users[name]:
            if levels[name] + 1 > levels[consumer]:
                levels[consumer] = levels[name] + 1
                parent[consumer] = name
            incoming[consumer] -= 1
            if incoming[consumer] == 0:
                queue.append(consumer)
    if visited != len(comb):
        raise RuntimeError("Mapped circuit contains a combinational loop.")
    return comb, levels, parent, cell_types, cell_out_bits, seq_count


def mapped_depth(module, library):
    """Count combinational cells along any path between inputs, FFs or outputs."""
    _, levels, _, _, _, _ = _trace_combinational_graph(module, library)
    return max(levels.values(), default=0)


def extract_critical_path_info(module, library):
    """Extract a compact Dr.RTL-style critical-path summary from mapped JSON."""
    comb, levels, parent, cell_types, cell_out_bits, seq_count = _trace_combinational_graph(module, library)
    if not levels:
        return {"depth": 0, "comb_cells": 0, "seq_cells": seq_count,
                "startpoint": None, "endpoint": None, "gates": []}

    bit_names = {}
    for net_name, info in module.get("netnames", {}).items():
        if net_name.startswith("$"):
            continue
        bits = info.get("bits", [])
        for idx, bit in enumerate(bits):
            if isinstance(bit, int) and bit not in bit_names:
                bit_names[bit] = f"{net_name}[{idx}]" if len(bits) > 1 else net_name
    for port_name, info in module.get("ports", {}).items():
        bits = info.get("bits", [])
        for idx, bit in enumerate(bits):
            if isinstance(bit, int):
                bit_names[bit] = f"{port_name}[{idx}]" if len(bits) > 1 else port_name

    # Map FF Q-bits and D-bits to friendly register names when available.
    ff_q_names = {}
    ff_d_names = {}
    for cname, cell in module["cells"].items():
        kind = cell["type"]
        if kind == "$scopeinfo" or not library.get(kind):
            continue
        conns = cell.get("connections", {})
        q_label = None
        for q_port in ("Q", "QN"):
            for bit in conns.get(q_port, []):
                if isinstance(bit, int) and bit in bit_names:
                    q_label = bit_names[bit]
                    break
            if q_label:
                break
        label = q_label or cname
        for q_port in ("Q", "QN"):
            for bit in conns.get(q_port, []):
                if isinstance(bit, int):
                    ff_q_names[bit] = f"reg:{label}"
        for d_port in ("D", "RN", "SN", "EN"):
            for bit in conns.get(d_port, []):
                if isinstance(bit, int):
                    ff_d_names[bit] = f"reg:{label}.{d_port}"

    sink = max(levels, key=levels.__getitem__)
    chain = []
    cur = sink
    while cur is not None:
        chain.append(cur)
        cur = parent[cur]
    chain.reverse()

    first_inputs = comb[chain[0]]
    startpoint = next((ff_q_names.get(b) or bit_names.get(b) for b in sorted(first_inputs)
                       if b in ff_q_names or b in bit_names), "input")
    sink_outs = cell_out_bits[sink]
    endpoint = next((ff_d_names.get(b) or bit_names.get(b) for b in sink_outs
                     if b in ff_d_names or b in bit_names), "output")
    gate_seq = [cell_types[c] for c in chain]
    if len(gate_seq) > 8:
        compact_gates = gate_seq[:3] + [f"...({len(gate_seq) - 6} gates)..."] + gate_seq[-3:]
    else:
        compact_gates = gate_seq
    return {
        "depth": levels[sink],
        "comb_cells": len(comb),
        "seq_cells": seq_count,
        "startpoint": startpoint,
        "endpoint": endpoint,
        "gates": compact_gates,
    }


# Course demo flow (opti_demo/run_demo.sh gen_ys), with two deterministic fixes:
# `flatten` so hierarchical RTL is not read as an empty top shell, and `ltp -noff`
# because plain `ltp` walks through FF feedback loops and its length is order-dependent.
# FFs stay generic `$_DFF*` cells, so this area counts combinational cells only.
DEMO_SCRIPT = (
    "read_verilog -sv @RTL@\nread_liberty -lib @LIB@\nhierarchy -check -top @TOP@\n"
    "proc\nflatten\nopt\ntechmap\nopt\nabc -liberty @LIB@\nopt_clean\n"
    "stat -liberty @LIB@ @TOP@\nltp -noff @TOP@\n"
)


class DemoEvaluator:
    """Secondary PPA reading that mirrors the course demo scoring script."""

    def __init__(self, liberty=None, yosys_bin=None, timeout=None):
        self.liberty = Path(liberty or os.environ.get("LIB_FILE") or
                            YOSYS_DIR / "NangateOpenCellLibrary_typical.lib").resolve()
        self.yosys_bin = yosys_bin
        self.timeout = timeout or yosys_config.timeout_synth

    def evaluate(self, rtl_path, top_module, work_dir):
        script = DEMO_SCRIPT.replace("@TOP@", check_top(top_module)).replace(
            "@RTL@", yosys_path(rtl_path)).replace("@LIB@", yosys_path(self.liberty))
        log = run_yosys(script, Path(work_dir), name="demo", timeout=self.timeout,
                        yosys_bin=self.yosys_bin)
        area = re.findall(r"Chip area for (?:top )?module '[^']*': ([0-9.]+)", log)
        depth = re.findall(r"\(length=([0-9]+)\)", log)
        if not depth:
            raise RuntimeError(f"Demo flow produced no ltp length (log: {work_dir})")
        return Metrics(float(area[-1]) if area else 0.0, int(depth[-1]))


class SynthEvaluator:
    def __init__(self, liberty=None, yosys_bin=None, timeout=None):
        self.liberty = Path(liberty or os.environ.get("LIB_FILE") or
                            YOSYS_DIR / "NangateOpenCellLibrary_typical.lib").resolve()
        self.yosys_bin = yosys_bin
        self.timeout = timeout or yosys_config.timeout_synth

    def evaluate(self, rtl_path, top_module, work_dir):
        work = Path(work_dir)
        script = (YOSYS_DIR / "synth.ys").read_text(encoding="utf-8")
        script = script.replace("@TOP@", check_top(top_module)).replace(
            "@RTL@", yosys_path(rtl_path)).replace("@LIB@", yosys_path(self.liberty))
        synth_log = run_yosys(script, work, name="synth", timeout=self.timeout, yosys_bin=self.yosys_bin)
        mapped = json.loads((work / "mapped.json").read_text(encoding="utf-8"))
        module = mapped["modules"][top_module]
        if not any(p["direction"] in {"output", "inout"} for p in module["ports"].values()):
            raise RuntimeError("Top module has no observable outputs.")
        cells = library_cells(self.liberty, self.liberty.stat().st_mtime_ns)
        cp_info = extract_critical_path_info(module, cells)
        stime = parse_abc_stime(synth_log)
        delay_ps = stime["delay_ps"]
        if delay_ps is None and cp_info["comb_cells"] == 0:
            delay_ps = 0.0
        cp_info["delay_ps"] = delay_ps
        cp_info["timing_source"] = "abc_stime" if stime["delay_ps"] is not None else "comb_empty"
        cp_info["start_point"] = stime["start_point"]
        cp_info["end_point"] = stime["end_point"]
        cp_info["abc_gates"] = stime["abc_gates"]
        cp_info["abc_area"] = stime["abc_area"]
        if stime["path_stages"]:
            cp_info["sta_path"] = stime["path_stages"]
        depth = cp_info["depth"]
        (work / "timing_summary.json").write_text(json.dumps(cp_info, indent=2), encoding="utf-8")
        stats = json.loads((work / "area.json").read_text(encoding="utf-8"))
        area = stats["modules"]["\\" + top_module].get("area")
        if area is not None:
            return Metrics(float(area), depth, delay_ps=delay_ps)
        if all(c["type"] == "$scopeinfo" for c in module["cells"].values()):
            return Metrics(0.0, 0, delay_ps=0.0)
        raise RuntimeError(f"Mapped area missing from {work / 'synth.log'}")
