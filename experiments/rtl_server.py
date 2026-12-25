"""Isolated stdio experiment. One public case per process, no model or network needed."""
import argparse
from dataclasses import asdict
import math
from pathlib import Path

from mcp.server.fastmcp import FastMCP

from src.config import WORKSPACE_ROOT as ROOT
from src.optimizer.local_rules import RTLIL_ARITH_RULES, RTLIL_SYNTH_RULES, source_candidates
from src.optimizer.rtlil_arith import generate_rtlil_candidate
from src.optimizer.structure_analyzer import analyze_rtl_file
from src.tools.equiv_checker import EquivalenceChecker
from src.tools.formal_checker import FormalChecker
from src.tools.synth_evaluator import SynthEvaluator
from src.utils.verilog_helper import interface, top_name
from src.workflow.runner import _extract_elab_module
from src.workflow.state import sta_verdict


def serve(case, folder):
    root = ROOT / "opti_demo_repo/opti_demo-main/case"
    gold = root / f"case{case}/rtl.v"
    tb = root / f"tb/case{case}_tb.v"
    original = gold.read_text(encoding="utf-8-sig")
    top = top_name(original)
    signature = interface(original, top).signature()
    service = FastMCP("rtl-recipe-probe")
    synth = SynthEvaluator()
    rewrites = dict(source_candidates(original, top))
    recipes = list(rewrites) + list(RTLIL_ARITH_RULES) + list(RTLIL_SYNTH_RULES)
    paths = {"gold": gold}
    metrics = {}
    cache = {}
    attempts = {}
    verdicts = {}

    def measure(path, name):
        m = asdict(synth.evaluate(path, top, folder / name / "synth"))
        if any(m[k] is None or not math.isfinite(m[k]) or m[k] <= 0
               for k in ("area", "delay_ps")):
            raise ValueError("Missing or nonpositive PPA. This probe only supports timed designs.")
        return m

    @service.tool()
    def inspect_design() -> dict:
        """Get baseline ABC timing, structural hints, recipe names and remaining trials."""
        if "gold" not in metrics:
            metrics["gold"] = measure(gold, "gold")
        info = analyze_rtl_file(gold, top=top, opt_pass="opt_expr -keepdc", cache=cache)
        return {"cells": info["top_cell_types"], "source": list(rewrites), "top": top, "gold": metrics["gold"], "remaining": 4 - len(attempts),
                "hints": [v["kind"] for v in info["opportunities"]], "recipes": recipes}

    @service.tool()
    def try_recipe(parent: str, recipe: str) -> dict:
        """Apply one listed recipe to gold or a prior candidate ID. Unverified results may seed trials."""
        if "gold" not in metrics or parent not in paths or recipe not in recipes:
            raise ValueError("Inspect first and use only known parents and listed recipes")
        key = (parent, recipe)
        if key in attempts:
            return attempts[key]
        if len(attempts) >= 4:
            raise ValueError("Trial budget exhausted")
        name = f"c{len(attempts)+1}"
        attempts[key] = {"status": "failed", "recipe": recipe}
        work = folder / name
        src = original if parent == "gold" else _extract_elab_module(paths[parent].read_text(), top)
        if not src:
            raise ValueError("Cannot chain this candidate")
        work.mkdir()
        if recipe in rewrites:
            if parent != "gold":
                raise ValueError("Source rewrites require gold")
            code = rewrites[recipe]
        else:
            code = generate_rtlil_candidate(src, original, top, recipe, work / "gen", elaboration_cache=cache)
        if interface(code, top).signature() != signature:
            raise ValueError("Interface changed")
        path = work / "candidate.v"
        path.write_text(code)
        metrics[name] = measure(path, name)
        paths[name] = path
        attempts[key] = {"id": name, "parent": parent, "recipe": recipe, "status": "unverified",
                         "metrics": metrics[name], "remaining_at_creation": 4 - len(attempts)}
        return attempts[key]

    @service.tool()
    def verify_candidate(candidate: str) -> dict:
        """Run public simulation and formal proof against gold. Only validated gains qualify."""
        if candidate == "gold" or candidate not in paths:
            raise ValueError("Unknown candidate")
        if candidate not in verdicts:
            work, path = folder / candidate, paths[candidate]
            sim, msg = EquivalenceChecker().verify(str(gold), str(path), top, str(tb), str(work / "sim"))
            proved, proof = FormalChecker().verify(gold, path, top, work / "formal") if sim else (False, "skipped")
            result = sta_verdict(metrics["gold"], metrics[candidate], equivalent=sim and proved)
            verdicts[candidate] = dict(result, candidate=candidate, sim=sim, formal=proved,
                                        simulation=str(msg)[:180], proof=str(proof)[:180])
        return verdicts[candidate]

    service.run(transport="stdio")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", type=int, default=4, choices=range(1, 9))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    serve(args.case, args.out)
