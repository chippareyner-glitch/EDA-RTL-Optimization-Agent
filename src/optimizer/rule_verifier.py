"""Formal multi-width Yosys SAT verifier, Nangate45 PPA screener, and RuleStore.

Replaces Z3 in ASPEN with our existing Yosys/ABC toolchain:
1. Mathematical soundness: formal combinational miter + SAT proof across multiple
   bit widths and signed/unsigned modes (rejects unsound rules with exact witness).
2. Hardware PPA gain: Nangate45 area/depth evaluation separating soundness from gain.
3. Persistent SQLite RuleStore + readable Markdown catalog.
"""

from contextlib import closing
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import tempfile

from src.config import OUTPUT_DIR
from src.optimizer.rule_dsl import RuleSpec, expr_to_verilog, validate_rule_spec
from src.tools.synth_evaluator import SynthEvaluator
from src.tools.yosys_runner import run_yosys


def _emit_module(module_name, vars_sorted, expr_node, width, signed=False):
    sign_kw = "signed " if signed else ""
    ports = ", ".join(f"input {sign_kw}[{width-1}:0] {v}" for v in vars_sorted)
    ports += f", output {sign_kw}[{width-1}:0] y"
    body = expr_to_verilog(expr_node, width=width)
    return f"module {module_name} ({ports});\n  assign y = {body};\nendmodule\n"


def _parse_rule_witness(log_text):
    hits = []
    for line in log_text.splitlines():
        m = re.match(r"^\s*\\(\w+)\s+([0-9a-fA-FxXzZ'bdh]+)\s+(-?\d+)", line)
        if m:
            hits.append(f"{m.group(1)}={m.group(3)}")
    return ", ".join(hits[:8]) if hits else "SAT counterexample found"


def _count_op(node, target_op):
    if not isinstance(node, dict) or "op" not in node:
        return 0
    return int(node["op"] == target_op) + sum(_count_op(a, target_op) for a in node["args"])


def verify_rule_formal(rule: RuleSpec, *, widths=(4, 8, 16), work_dir=None, timeout=25):
    """Formally prove rule LHS == RHS across widths and signed_modes via Yosys SAT + FRAIG."""
    vars_sorted, ops = validate_rule_spec(rule)
    has_mul = "mul" in ops
    mul_count = max(_count_op(rule.lhs, "mul"), _count_op(rule.rhs, "mul"))
    if has_mul and mul_count >= 2:
        # Two independent multipliers hit bit-blasted SAT wall at >=8b; prove at 4b & 6b.
        test_widths = (4, 6)
    elif has_mul:
        test_widths = tuple(w for w in widths if w <= 8) or (4, 8)
    else:
        test_widths = tuple(w for w in widths if w <= 32) or (4, 8, 16)
    matrix = []

    def _run_all(base_dir):
        for signed in rule.signed_modes:
            for w in test_widths:
                case_dir = Path(base_dir) / f"{'s' if signed else 'u'}_{w}"
                case_dir.mkdir(parents=True, exist_ok=True)
                (case_dir / "lhs.v").write_text(
                    _emit_module("gold", vars_sorted, rule.lhs, w, signed=signed), encoding="utf-8"
                )
                (case_dir / "rhs.v").write_text(
                    _emit_module("cand", vars_sorted, rule.rhs, w, signed=signed), encoding="utf-8"
                )
                fraig_block = (
                    "techmap\nopt -fast\nabc -script \"+&get -n; &fraig -y; &put\"\n"
                    "opt_expr\nopt_merge\nopt_clean\n"
                    if has_mul else ""
                )
                script = (
                    "read_verilog lhs.v\n"
                    "prep -top gold\n"
                    "design -stash gold_d\n"
                    "design -reset\n"
                    "read_verilog rhs.v\n"
                    "prep -top cand\n"
                    "design -stash cand_d\n"
                    "design -reset\n"
                    "design -copy-from gold_d -as gold gold\n"
                    "design -copy-from cand_d -as cand cand\n"
                    "miter -equiv -flatten -make_assert gold cand miter\n"
                    f"{fraig_block}"
                    "sat -verify -prove-asserts -show-all miter\n"
                )
                try:
                    log = run_yosys(script, case_dir, name="rule_sat", timeout=timeout)
                    low = log.lower()
                    if "sat proof finished - no model found: success" in low:
                        matrix.append({"width": w, "signed": signed, "status": "proved"})
                    elif "fail!" in low or "found model: fail" in low or "counterexample" in low:
                        witness = _parse_rule_witness(log)
                        matrix.append({"width": w, "signed": signed, "status": "rejected", "witness": witness})
                        return "rejected", f"Counterexample at w={w}, signed={signed}: {witness}", matrix
                    else:
                        matrix.append({"width": w, "signed": signed, "status": "error"})
                        return "error", f"Unexpected Yosys SAT output at w={w}, signed={signed}", matrix
                except RuntimeError as exc:
                    msg = str(exc)
                    if "timed out" in msg.lower():
                        matrix.append({"width": w, "signed": signed, "status": "timeout"})
                        return "timeout", f"SAT timed out at w={w}, signed={signed}", matrix
                    # Yosys returns non-zero exit when `sat -verify` finds a counterexample.
                    log_path = case_dir / "rule_sat.log"
                    log_txt = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else msg
                    if "fail" in log_txt.lower() or "counterexample" in log_txt.lower() or "trigger" in log_txt.lower():
                        witness = _parse_rule_witness(log_txt)
                        matrix.append({"width": w, "signed": signed, "status": "rejected", "witness": witness})
                        return "rejected", f"Counterexample at w={w}, signed={signed}: {witness}", matrix
                    matrix.append({"width": w, "signed": signed, "status": "error"})
                    return "error", f"Yosys error at w={w}, signed={signed}: {msg[:240]}", matrix
        return "verified", "", matrix

    if work_dir is not None:
        return _run_all(work_dir)
    with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
        return _run_all(tmp)


def screen_rule_ppa(rule: RuleSpec, *, width=8, signed=False, work_dir=None):
    """Evaluate Nangate45 area/depth impact of LHS vs RHS to separate soundness from PPA gain."""
    vars_sorted, _ = validate_rule_spec(rule)
    synth = SynthEvaluator()

    def _run_screen(base_dir):
        base = Path(base_dir)
        base.mkdir(parents=True, exist_ok=True)
        lhs_v = base / "lhs.v"
        rhs_v = base / "rhs.v"
        lhs_v.write_text(_emit_module("rule_top", vars_sorted, rule.lhs, width, signed=signed), encoding="utf-8")
        rhs_v.write_text(_emit_module("rule_top", vars_sorted, rule.rhs, width, signed=signed), encoding="utf-8")
        m_before = synth.evaluate(lhs_v, "rule_top", base / "synth_lhs")
        m_after = synth.evaluate(rhs_v, "rule_top", base / "synth_rhs")
        area_delta_pct = (
            round(100.0 * (m_after.area - m_before.area) / m_before.area, 2)
            if m_before.area > 0 else 0.0
        )
        depth_delta = int(m_after.depth - m_before.depth)
        improves_ppa = (
            (m_after.area < m_before.area - 1e-9 and m_after.depth <= m_before.depth)
            or (m_after.depth < m_before.depth and m_after.area <= m_before.area + 1e-9)
        )
        return {
            "width": width,
            "area_before": m_before.area,
            "area_after": m_after.area,
            "depth_before": m_before.depth,
            "depth_after": m_after.depth,
            "area_delta_pct": area_delta_pct,
            "depth_delta": depth_delta,
            "ppa_gain": improves_ppa,
        }

    if work_dir is not None:
        return _run_screen(work_dir)
    with tempfile.TemporaryDirectory(dir=OUTPUT_DIR) as tmp:
        return _run_screen(tmp)


class RuleStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS verified_rules (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    lhs_json TEXT NOT NULL,
                    rhs_json TEXT NOT NULL,
                    signed_modes TEXT NOT NULL,
                    conditions TEXT NOT NULL,
                    source TEXT NOT NULL,
                    formal_status TEXT NOT NULL,
                    counterexample TEXT NOT NULL,
                    width_matrix TEXT NOT NULL,
                    area_before REAL,
                    area_after REAL,
                    depth_before INTEGER,
                    depth_after INTEGER,
                    area_delta_pct REAL,
                    depth_delta INTEGER,
                    ppa_gain INTEGER NOT NULL DEFAULT 0
                )
            """)

    def upsert(self, rule: RuleSpec, formal_status, counterexample, matrix, ppa=None):
        lhs_j = json.dumps(rule.lhs, sort_keys=True)
        rhs_j = json.dumps(rule.rhs, sort_keys=True)
        rid = hashlib.sha256(f"{rule.name}:{lhs_j}:{rhs_j}".encode()).hexdigest()[:20]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                INSERT OR REPLACE INTO verified_rules VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                rid, rule.name, lhs_j, rhs_j,
                json.dumps(list(rule.signed_modes)),
                rule.conditions, rule.source, formal_status, counterexample,
                json.dumps(matrix),
                ppa["area_before"] if ppa else None,
                ppa["area_after"] if ppa else None,
                ppa["depth_before"] if ppa else None,
                ppa["depth_after"] if ppa else None,
                ppa["area_delta_pct"] if ppa else None,
                ppa["depth_delta"] if ppa else None,
                int(bool(ppa and ppa["ppa_gain"])),
            ))
        return rid

    def load_verified_rules(self, *, require_ppa_gain=True):
        query = "SELECT name, lhs_json, rhs_json, signed_modes, conditions, source FROM verified_rules WHERE formal_status = 'verified'"
        if require_ppa_gain:
            query += " AND ppa_gain = 1"
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(query).fetchall()
        return [
            RuleSpec(
                name=r[0],
                lhs=json.loads(r[1]),
                rhs=json.loads(r[2]),
                signed_modes=tuple(bool(x) for x in json.loads(r[3])),
                conditions=r[4],
                source=r[5],
            )
            for r in rows
        ]

    def load_all_rules(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                "SELECT name, lhs_json, rhs_json, signed_modes, conditions, source, formal_status FROM verified_rules"
            ).fetchall()
        return [
            (
                RuleSpec(
                    name=r[0],
                    lhs=json.loads(r[1]),
                    rhs=json.loads(r[2]),
                    signed_modes=tuple(bool(x) for x in json.loads(r[3])),
                    conditions=r[4],
                    source=r[5],
                ),
                r[6],
            )
            for r in rows
        ]

    def summary(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute(
                "SELECT formal_status, ppa_gain, COUNT(*) FROM verified_rules GROUP BY formal_status, ppa_gain"
            ).fetchall()
        return {f"{st}:ppa={g}": n for st, g, n in rows}


def export_rule_catalog(store: RuleStore, out_md):
    out_md = Path(out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(store.path)) as db:
        rows = db.execute("""
            SELECT name, lhs_json, rhs_json, signed_modes, formal_status, counterexample,
                   area_before, area_after, depth_before, depth_after, area_delta_pct, depth_delta, ppa_gain, source
            FROM verified_rules ORDER BY formal_status ASC, ppa_gain DESC, name ASC
        """).fetchall()

    def _fmt(j):
        return expr_to_verilog(json.loads(j))

    gain_rows = [r for r in rows if r[4] == "verified" and r[12] == 1]
    neutral_rows = [r for r in rows if r[4] == "verified" and r[12] == 0]
    rejected_rows = [r for r in rows if r[4] != "verified"]

    lines = [
        "# Verified Rewrite Rule Library (Lean ASPEN via Yosys SAT + Nangate45)",
        "",
        f"Database: `{store.path.as_posix()}` | Summary: `{store.summary()}`",
        "",
        f"## 1. Formally Verified & PPA-Positive Rules ({len(gain_rows)})",
        "",
        "| Name | Rewrite (`LHS → RHS`) | Area (8b) | ΔArea | Depth (8b) | ΔDepth | Source |",
        "| :--- | :--- | ---: | ---: | :---: | :---: | :--- |",
    ]
    for r in gain_rows:
        lines.append(
            f"| `{r[0]}` | `{_fmt(r[1])}` → `{_fmt(r[2])}` | {r[6]:.2f} → {r[7]:.2f} | "
            f"**{r[10]:+.2f}%** | {r[8]} → {r[9]} | {r[11]:+d} | `{r[13]}` |"
        )
    lines += [
        "",
        f"## 2. Formally Verified but PPA-Neutral/Negative ({len(neutral_rows)})",
        "",
        "| Name | Rewrite (`LHS → RHS`) | Area (8b) | ΔArea | Depth (8b) | ΔDepth | Note |",
        "| :--- | :--- | ---: | ---: | :---: | :---: | :--- |",
    ]
    for r in neutral_rows:
        lines.append(
            f"| `{r[0]}` | `{_fmt(r[1])}` → `{_fmt(r[2])}` | {r[6]:.2f} → {r[7]:.2f} | "
            f"{r[10]:+.2f}% | {r[8]} → {r[9]} | {r[11]:+d} | Sound, skipped by PPA gate |"
        )
    lines += [
        "",
        f"## 3. Rejected / Unproven Rules ({len(rejected_rows)})",
        "",
        "| Name | Rewrite (`LHS → RHS`) | Status | Witness / Reason |",
        "| :--- | :--- | :---: | :--- |",
    ]
    for r in rejected_rows:
        lines.append(f"| `{r[0]}` | `{_fmt(r[1])}` → `{_fmt(r[2])}` | `{r[4]}` | `{r[5]}` |")
    lines.append("")
    out_md.write_text("\n".join(lines), encoding="utf-8")
