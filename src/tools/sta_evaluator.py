"""Dual-flow native Yosys 0.72+ STA evaluator (Nangate45 X1 cell33 specify model).

Matches the dual-flow methodology (`synth` + `generic` averaged over area and
native Yosys `sta` longest arrival time, including flip-flop area) used to
align with the course screenshot's `sta` reporting, without depending on any
external experiment directory.
"""

from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
import json
import os
from pathlib import Path
import re
from statistics import mean, median
import subprocess

from src.config import OUTPUT_DIR, YOSYS_DIR
from src.tools.synth_evaluator import Metrics
from src.tools.yosys_runner import check_top, yosys_path


STA_FLOWS = {
    "synth": "synth -flatten -top @TOP@ -noabc",
    "generic": "synth -flatten -top @TOP@",
}

_EXCLUDED_SPEC_PREFIXES = ("SDFF", "DL", "TINV", "TBUF", "CLKGATE")
_DEFAULT_STA_BIN = Path("/tmp/cdx-sta-1225/oss-cad-suite/bin/yosys")


def find_sta_yosys() -> str:
    env_bin = os.environ.get("STA_YOSYS", "").strip()
    if env_bin:
        return env_bin
    if _DEFAULT_STA_BIN.is_file():
        return str(_DEFAULT_STA_BIN)
    raise FileNotFoundError(
        "Yosys 0.72+ binary for native STA not found. Set STA_YOSYS env var."
    )


def _lib_groups(text: str, name: str):
    rx = re.compile(r"(?m)^\s*?" + name + r"\s*\(\s*(\w*)\s*\)\s*\{")
    for m in rx.finditer(text):
        depth = 1
        for c in re.finditer("[{}]", text[m.end() :]):
            depth += 1 if c[0] == "{" else -1
            if not depth:
                yield m[1], text[m.end() : m.end() + c.start()]
                break


def _lib_field(block: str, name: str) -> str:
    m = re.search(r"\b" + name + r'\s*:\s*"?([\w.]+)', block)
    return m[1] if m else ""


def _lib_tables(s: str, label: str):
    for _, table in _lib_groups(s, label):
        data = table.split("values", 1)[1]
        rows = [
            tuple(float(v) * 1000 for v in row.split(","))
            for row in re.findall(r'"([^"]+)"', data)
        ]
        if not rows:
            raise ValueError(f"Empty Liberty table for {label}")
        yield rows


def _sample_table(t, method: str) -> float:
    if method in ("mean", "median", "max", "min"):
        fn = {"mean": mean, "median": median, "max": max, "min": min}[method]
        return float(fn([a for r in t for a in r]))
    if len(t) == 3:
        return float(t[1][1])
    i, j = map(int, method)
    return float(t[i][j])


@lru_cache(maxsize=4)
def _build_specify_verilog(liberty_path: str, mtime_ns: int, method: str = "cell33") -> str:
    text = Path(liberty_path).read_text(encoding="utf-8")
    if _lib_field(text, "time_unit") != "1ns":
        raise ValueError("Expected Liberty time_unit 1ns")
    by_cell = method.startswith("cell")
    table_sel = method[4:] if by_cell else method
    chunks = []
    for name, cell in _lib_groups(text, "cell"):
        if not name.endswith("_X1") or name.startswith(_EXCLUDED_SPEC_PREFIXES):
            continue
        dirs = {}
        arcs = defaultdict(list)
        for p, pin in _lib_groups(cell, "pin"):
            dirs[p] = _lib_field(pin, "direction")
            for _, t in _lib_groups(pin, "timing"):
                src = _lib_field(t, "related_pin")
                tp = _lib_field(t, "timing_type")
                if tp not in ("", "combinational", "rising_edge", "setup_rising"):
                    continue
                kind = "setup" if tp == "setup_rising" else ("ff" if tp == "rising_edge" else "comb")
                for edge in ("rise", "fall"):
                    table_name = (edge + "_constraint") if kind == "setup" else ("cell_" + edge)
                    for table in _lib_tables(t, table_name):
                        arcs[(src, p, kind)].append(table)
        if not arcs:
            continue
        ports = ", ".join(f"{v} {k}" for k, v in dirs.items())
        lines = [f"(* blackbox *) module {name}({ports});", "specify"]
        for (src, dst, kind), ts in arcs.items():
            if by_cell and kind == "comb":
                ts = [t for (_, port, ty), tt in arcs.items() if port == dst and ty == kind for t in tt]
            d = max(0, round(max(_sample_table(t, table_sel) for t in ts)))
            if kind == "comb":
                lines.append(f"({src} => {dst}) = {d};")
            elif kind == "ff":
                lines.append(f"(posedge {src} => ({dst} : D)) = {d};")
            else:
                lines.append(f"$setup({dst}, posedge {src}, {d});")
        chunks.append("\n".join(lines + ["endspecify", "endmodule", ""]))
    return "".join(chunks)


def ensure_specify_file(liberty: Path, method: str = "cell33") -> Path:
    cache_dir = OUTPUT_DIR / ".sta_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    lib_resolved = liberty.resolve()
    dest = cache_dir / f"{lib_resolved.stem}_{method}.v"
    if not dest.is_file():
        content = _build_specify_verilog(str(lib_resolved), lib_resolved.stat().st_mtime_ns, method)
        dest.write_text(content, encoding="utf-8")
    return dest


def _extract_sta_path(log_text: str) -> list[str]:
    """Pull up to 16 gate/pin entries from Yosys `sta` verbose path printout."""
    stages = []
    for m in re.finditer(r"^\s*\d+\s+(\S+)\s+arrival\s+(\d+)", log_text, re.M):
        stages.append(f"{m.group(1)}({m.group(2)}ps)")
    return stages[:16]


class NativeStaEvaluator:
    """Evaluate RTL across (`synth`, `generic`) flows with native Yosys 0.72+ `sta`."""

    def __init__(
        self,
        liberty: Path | str | None = None,
        yosys_bin: str | None = None,
        timeout: float = 60.0,
        flows: tuple[str, ...] = ("synth", "generic"),
        method: str = "cell33",
    ):
        self.liberty = Path(
            liberty or os.environ.get("LIB_FILE") or YOSYS_DIR / "NangateOpenCellLibrary_typical.lib"
        ).resolve()
        self.yosys_bin = yosys_bin or find_sta_yosys()
        self.timeout = timeout
        self.flows = tuple(flows)
        self.method = method
        self.spec_file = ensure_specify_file(self.liberty, method=method)

    def _run_one_flow(self, rtl_path: Path, top: str, flow: str, work: Path) -> tuple[float, int, list[str]]:
        work.mkdir(parents=True, exist_ok=True)
        flow_cmd = STA_FLOWS[flow].replace("@TOP@", top)
        script = (
            f"read_verilog -sv {yosys_path(rtl_path)}; "
            f"hierarchy -check -top {top}; "
            f"{flow_cmd}; "
            f"dfflibmap -liberty {yosys_path(self.liberty)}; "
            f"abc -liberty {yosys_path(self.liberty)}; "
            "clean; delete t:$scopeinfo; "
            f"stat -liberty {yosys_path(self.liberty)} {top}; "
            f"read_verilog -specify {yosys_path(self.spec_file)}; "
            f"check -assert {top}; "
            f"sta {top}"
        )
        proc = subprocess.run(
            [self.yosys_bin, "-QT", "-p", script],
            cwd=work,
            capture_output=True,
            text=True,
            timeout=self.timeout,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Yosys 0.72 STA ({flow}) failed: {(proc.stdout[-300:] + proc.stderr[-500:]).strip()}"
            )
        log = proc.stdout
        if re.search(
            r"has no timing arcs|not recognised|not a black|unknown area|No timing paths", log, re.I
        ):
            warns = [ln for ln in log.splitlines() if "arning" in ln][:6]
            raise ValueError(f"STA timing warning/error ({flow}): {warns}")
        areas = re.findall(r"Chip area for module .*: ([\d.]+)", log)
        arrivals = re.findall(r"Latest arrival time in .*? is (\d+)", log)
        if not areas or not arrivals:
            raise RuntimeError(f"Missing area/STA arrival in {flow} log")
        return float(areas[-1]), int(arrivals[-1]), _extract_sta_path(log)

    def evaluate(self, rtl_path: Path | str, top_module: str, work_dir: Path | str) -> Metrics:
        top = check_top(top_module)
        rtl = Path(rtl_path).resolve()
        work = Path(work_dir)
        work.mkdir(parents=True, exist_ok=True)
        flow_metrics = {}
        areas = []
        delays = []
        path_stages = []
        for flow in self.flows:
            a, t, stages = self._run_one_flow(rtl, top, flow, work / f"sta_{flow}")
            flow_metrics[flow] = [a, t]
            areas.append(a)
            delays.append(t)
            if not path_stages and stages:
                path_stages = stages
        avg_area = sum(areas) / len(areas)
        avg_delay = sum(delays) / len(delays)
        # Keep `depth` as a monotonic proxy (0 when unavailable) for interface compatibility.
        summary = {
            "timing_source": f"yosys_sta_{self.method}",
            "flows": flow_metrics,
            "area": avg_area,
            "delay_ps": avg_delay,
            "depth": max(delays) if delays else 0,
            "start_point": None,
            "end_point": None,
            "path_stages": path_stages,
        }
        (work / "timing_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        return Metrics(area=avg_area, depth=max(delays) if delays else 0, delay_ps=avg_delay)
