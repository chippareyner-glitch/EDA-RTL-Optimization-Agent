"""Seed rule verification runner and JSON proposal entry point for Lean ASPEN (0 LLM API calls)."""

import argparse
import json
from pathlib import Path

from src.config import OUTPUT_DIR
from src.optimizer.rule_dsl import RuleSpec
from src.optimizer.rule_verifier import RuleStore, export_rule_catalog, screen_rule_ppa, verify_rule_formal


SEED_CANDIDATE_RULES = [
    RuleSpec(
        name="mul_distrib_factor",
        lhs={"op": "add", "args": [
            {"op": "mul", "args": [{"var": "A"}, {"var": "B"}]},
            {"op": "mul", "args": [{"var": "A"}, {"var": "C"}]},
        ]},
        rhs={"op": "mul", "args": [
            {"var": "A"},
            {"op": "add", "args": [{"var": "B"}, {"var": "C"}]},
        ]},
        conditions="Fixed-width modular arithmetic (distributive law holds modulo 2^W).",
    ),
    RuleSpec(
        name="mul_by_two_shift",
        lhs={"op": "mul", "args": [{"var": "A"}, {"const": 2}]},
        rhs={"op": "shl", "args": [{"var": "A"}, {"const": 1}]},
        conditions="Fixed-width arithmetic; left shift by 1 equals multiply by 2.",
    ),
    RuleSpec(
        name="add_self_shift",
        lhs={"op": "add", "args": [{"var": "A"}, {"var": "A"}]},
        rhs={"op": "shl", "args": [{"var": "A"}, {"const": 1}]},
        conditions="Fixed-width arithmetic; A + A equals A << 1.",
    ),
    RuleSpec(
        name="mux_share_add_left",
        lhs={"op": "mux", "args": [
            {"var": "S"},
            {"op": "add", "args": [{"var": "A"}, {"var": "B"}]},
            {"op": "add", "args": [{"var": "A"}, {"var": "C"}]},
        ]},
        rhs={"op": "add", "args": [
            {"var": "A"},
            {"op": "mux", "args": [{"var": "S"}, {"var": "B"}, {"var": "C"}]},
        ]},
        conditions="Mutually exclusive additions sharing one operand.",
    ),
    RuleSpec(
        name="mux_share_add_both",
        lhs={"op": "add", "args": [
            {"op": "mux", "args": [{"var": "S"}, {"var": "A"}, {"var": "C"}]},
            {"op": "mux", "args": [{"var": "S"}, {"var": "B"}, {"var": "D"}]},
        ]},
        rhs={"op": "mux", "args": [
            {"var": "S"},
            {"op": "add", "args": [{"var": "A"}, {"var": "B"}]},
            {"op": "add", "args": [{"var": "C"}, {"var": "D"}]},
        ]},
        conditions="Test whether fusing mux-selected add arms hurts area (expected PPA-negative!).",
    ),
    RuleSpec(
        name="mux_share_mul_factor",
        lhs={"op": "mux", "args": [
            {"var": "S"},
            {"op": "mul", "args": [{"var": "A"}, {"var": "B"}]},
            {"op": "mul", "args": [{"var": "C"}, {"var": "D"}]},
        ]},
        rhs={"op": "mul", "args": [
            {"op": "mux", "args": [{"var": "S"}, {"var": "A"}, {"var": "C"}]},
            {"op": "mux", "args": [{"var": "S"}, {"var": "B"}, {"var": "D"}]},
        ]},
        conditions="Mutually exclusive multipliers of identical width and signedness.",
    ),
    RuleSpec(
        name="add_sub_cancel",
        lhs={"op": "sub", "args": [
            {"op": "add", "args": [{"var": "A"}, {"var": "B"}]},
            {"var": "B"},
        ]},
        rhs={"var": "A"},
        conditions="Fixed-width modular arithmetic.",
    ),
    RuleSpec(
        name="add_zero_elim",
        lhs={"op": "add", "args": [{"var": "A"}, {"const": 0}]},
        rhs={"var": "A"},
        conditions="Additive identity.",
    ),
    RuleSpec(
        name="sub_zero_elim",
        lhs={"op": "sub", "args": [{"var": "A"}, {"const": 0}]},
        rhs={"var": "A"},
        conditions="Subtractive identity.",
    ),
    RuleSpec(
        name="demorgan_nor_to_and",
        lhs={"op": "not", "args": [{"op": "or", "args": [{"var": "A"}, {"var": "B"}]}]},
        rhs={"op": "and", "args": [
            {"op": "not", "args": [{"var": "A"}]},
            {"op": "not", "args": [{"var": "B"}]},
        ]},
        conditions="Bitwise De Morgan identity (sound; verify Nangate45 PPA).",
    ),
    # Deliberate unsound trap rules to verify that Yosys SAT catches invalid LLM proposals.
    RuleSpec(
        name="trap_unsound_factor",
        lhs={"op": "add", "args": [
            {"op": "mul", "args": [{"var": "A"}, {"var": "B"}]},
            {"var": "C"},
        ]},
        rhs={"op": "mul", "args": [
            {"var": "A"},
            {"op": "add", "args": [{"var": "B"}, {"var": "C"}]},
        ]},
        conditions="Deliberate invalid factoring trap.",
    ),
    RuleSpec(
        name="trap_lossy_shift_roundtrip",
        lhs={"op": "shl", "args": [{"op": "shr", "args": [{"var": "A"}, {"const": 1}]}, {"const": 1}]},
        rhs={"var": "A"},
        conditions="Deliberate lossy shift trap (drops LSB).",
    ),
]


def verify_and_store_rules(rules, out_db, *, catalog_path=None):
    store = RuleStore(out_db)
    results = []
    for rule in rules:
        status, reason, matrix = verify_rule_formal(rule)
        ppa = screen_rule_ppa(rule, width=8, signed=False) if status == "verified" else None
        rid = store.upsert(rule, status, reason, matrix, ppa)
        results.append({
            "id": rid,
            "name": rule.name,
            "formal_status": status,
            "reason": reason,
            "ppa": ppa,
        })
    if catalog_path:
        export_rule_catalog(store, catalog_path)
    return store, results


def load_rules_from_json(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    rules = []
    for item in raw:
        rules.append(RuleSpec(
            name=item["name"],
            lhs=item["lhs"],
            rhs=item["rhs"],
            signed_modes=tuple(bool(x) for x in item.get("signed_modes", [False, True])),
            conditions=item.get("conditions", ""),
            source=item.get("source", "llm"),
        ))
    return rules


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proposals", type=Path, help="Optional JSON file of candidate LLM RuleSpecs")
    parser.add_argument("--out-db", type=Path, default=OUTPUT_DIR / "rule_library" / "verified_rules.sqlite3")
    parser.add_argument("--catalog", type=Path, default=OUTPUT_DIR / "rule_library" / "rules_catalog.md")
    args = parser.parse_args()

    rules = load_rules_from_json(args.proposals) if args.proposals else SEED_CANDIDATE_RULES
    store, results = verify_and_store_rules(rules, args.out_db, catalog_path=args.catalog)
    print(json.dumps({
        "rule_db": str(args.out_db),
        "catalog": str(args.catalog),
        "summary": store.summary(),
        "results": results,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
