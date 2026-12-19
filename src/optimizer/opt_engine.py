"""Generate a complete or patched RTL candidate while retaining the original external interface."""

import json
import re

from src.optimizer.experience import split_skill, structural_features
from src.optimizer.reflector import feedback
from src.prompts.expert_optimizer import build_expert_rtl_prompt
from src.utils.verilog_helper import (
    apply_search_replace_patch,
    describe_signature_diff,
    extract_verilog,
    interface,
    line_snippet,
    top_name,
    uncomment,
)


FORBIDDEN_CONSTRUCT_RE = re.compile(
    r"\x60(?!timescale\b|default_nettype\b)|\b(?:assume|restrict|assert|initial|bind|force|release)\b"
    r"|\$(?!signed\b|unsigned\b|clog2\b|bits\b)"
)


class OptEngine:
    def __init__(self, client, top=None):
        self.client = client
        self.top = top
        self.proposed_skill = None

    def optimize(self, verilog_code, metrics_history, failed_code=None, *,
                 critical_path=None, objective="area_and_delay", lessons=None,
                 repair_error=None, experience=None, experience_warnings=None):
        self.proposed_skill = None
        top = self.top or top_name(verilog_code)
        repair_mode = bool(failed_code or repair_error)
        prompt = build_expert_rtl_prompt(
            verilog_code,
            top,
            target_objective=objective,
            critical_path=critical_path,
            repair_mode=repair_mode,
        )
        if metrics_history or lessons or repair_error:
            prompt += feedback(metrics_history, lessons=lessons, repair_error=repair_error)
        if failed_code and failed_code != verilog_code and len(failed_code) <= 12000:
            prompt += "\nPrevious rejected candidate to repair:\n" + failed_code
        if experience is not None:
            if experience:
                prompt += (
                    "\nPrior tool-verified examples from other designs (optional hints that require "
                    "checking applicability here): " + json.dumps(list(experience.values()), ensure_ascii=False)
                )
            if experience_warnings:
                prompt += (
                    "\nAvoid (tool-verified anti-patterns from prior failures): "
                    + json.dumps(list(experience_warnings.values()), ensure_ascii=False)
                )
            tags = sorted(structural_features(verilog_code))
            if tags:
                prompt += (
                    "\nOptional metadata: inside the module code block, or before the first SEARCH block, "
                    'you may add one single-line comment // rtl-experience: {"tags": ["TAG"], '
                    '"strategy": "...", "conditions": "..."}. Describe the actual edit with a reusable '
                    "strategy (200 characters max) and applicability conditions (140 characters max). "
                    f"Use one to four of these tags: {', '.join(tags)}."
                )
        reply = self.client.generate(prompt)
        skill = None
        if experience is not None:
            reply, skill = split_skill(reply, verilog_code)
        if "<<<<<<< SEARCH" in reply and ">>>>>>> REPLACE" in reply:
            patch_base = failed_code if (failed_code and failed_code != verilog_code) else verilog_code
            try:
                raw = apply_search_replace_patch(patch_base, reply)
            except ValueError:
                if patch_base != verilog_code:
                    raw = apply_search_replace_patch(verilog_code, reply)
                else:
                    raise
        else:
            raw = extract_verilog(reply)
        # Strip benign synthesis attributes (* ... *) emitted by LLMs instead of rejecting valid RTL.
        candidate = re.sub(r"\(\*.*?\*\)", " ", raw, flags=re.S)
        clean = uncomment(candidate)
        bad = FORBIDDEN_CONSTRUCT_RE.search(clean)
        if bad:
            line_no = clean[: bad.start()].count("\n") + 1
            snippet = line_snippet(candidate, line_no)
            raise ValueError(
                f"Candidate contains unsupported directives or simulation constructs ({bad.group(0)} at {snippet})"
            )
        expected_spec = interface(verilog_code, top)
        actual_spec = interface(candidate, top)
        if expected_spec.signature() != actual_spec.signature():
            diff = describe_signature_diff(expected_spec, actual_spec)
            raise ValueError(f"Top port or parameter signature mismatch ({diff})")
        self.proposed_skill = skill
        return candidate
