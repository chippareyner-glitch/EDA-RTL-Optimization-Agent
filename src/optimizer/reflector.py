"""Compact actionable diagnostics, failure classification, and RTLScout lessons-learned reflection."""

import re


PAIR_RE = re.compile(r"gold\s*=\s*([0-9a-fA-FxXzZ']+)[,\s]+(?:vs\s+)?opt\s*=\s*([0-9a-fA-FxXzZ']+)")


def _has_xz(literal):
    val = re.sub(r"^\d+'[bhdoBHDO]", "", literal.strip())
    return bool(re.search(r"[xXzZ]", val))


def classify_failure(message):
    """Return (failure_tag, repair_directive) for a concise high-signal feedback loop."""
    text = str(message or "")
    low = text.lower()
    if "signature mismatch" in low or "missing port" in low or "unexpected port" in low or "parameter" in low and "mismatch" in low:
        return (
            "SIGNATURE_MISMATCH",
            "Restore exact module name, parameters, port order, directions, signedness, and bit widths.",
        )
    if "repeated rtl" in low or "duplicate" in low:
        return (
            "REPEATED_RTL",
            "Generate a structurally different equivalent RTL; do not repeat the same code.",
        )
    if "unsupported directives" in low or "syntax error" in low or "did not return a complete" in low or "patch hunk" in low or "yosys elaborate failed" in low or "compile:" in low or "verilog compile error" in low:
        return (
            "SYNTAX_ERROR",
            "Fix the cited Verilog syntax/construct issue; output only pure synthesizable RTL or valid SEARCH/REPLACE blocks.",
        )
    pairs = PAIR_RE.findall(text)
    if pairs:
        gold_has_xz = any(_has_xz(g) for g, _ in pairs)
        opt_has_xz = any(_has_xz(o) for _, o in pairs)
        if gold_has_xz:
            return (
                "FOUR_STATE_X",
                "Preserve explicit 4-state 'x'/'z' outputs on unused/invalid branches; never fold 'x' constants to 0/1.",
            )
        if opt_has_xz:
            return (
                "UNINTENDED_X",
                "Candidate produced unexpected 'x'/'z' where reference is 0/1; check out-of-range bit/part selects, undriven wires, or uninitialized regs.",
            )
    if "4-state" in low or "four_state" in low or "1'bx" in low:
        return (
            "FOUR_STATE_X",
            "Preserve explicit 4-state 'x'/'z' outputs on unused/invalid branches; never fold 'x' constants to 0/1.",
        )
    if "sequential bmc mismatch" in low or "reset" in low or "clock" in low:
        return (
            "RESET_OR_CLOCK",
            "Preserve exact reset sensitivity (async vs sync), reset value, clock edge, and handshake cycle latency.",
        )
    if "did not converge" in low or "maxsteps" in low:
        return (
            "INDUCTION_LIMIT",
            "Formal induction exceeded step bound; keep state register encoding and reset structure intact.",
        )
    if "timed out" in low or "exceeded" in low or "timeout" in low:
        return (
            "TIMEOUT",
            "Verification timed out; make simpler local algebraic/mux edits without structural blowup.",
        )
    if "mismatch" in low or "witness" in low or "base case" in low or "unproven" in low or "fail!" in low:
        return (
            "FUNC_MISMATCH",
            "Fix the functional bug revealed by the counterexample/waveform mismatch against reference.",
        )
    return ("REJECTED", "Revise the candidate against reference using a distinct equivalent structure.")


def diagnostic(text, limit=650):
    lines = [line.strip() for line in str(text).splitlines() if line.strip()]
    useful = [
        line for line in lines
        if re.search(
            r"witness|gold=|opt=|line\s+\d+|error|fail|unproven|unproved|mismatch|port|parameter|signature|timeout|delay|ps|depth|area|counterexample|invalid|bmc",
            line,
            re.I,
        )
    ]
    chosen = useful or lines
    if len(chosen) > 5:
        chosen = chosen[-5:]
    out = "\n".join(chosen)
    if len(out) <= limit:
        return out
    return out[: limit - 3] + "..." if limit > 3 else out[:limit]


def feedback(history, lessons=None, *, repair_error=None):
    if not history and not lessons and not repair_error:
        return ""
    parts = []
    if lessons:
        parts.append("Trajectory lessons: " + " | ".join(lessons[-4:]))
    if repair_error:
        tag, directive = classify_failure(repair_error)
        parts.append(f"Repair directive [{tag}]: {directive}")
        parts.append("Last attempt: " + diagnostic(repair_error))
    elif history:
        last = history[-1]
        raw_msg = last.get("message", "")
        if raw_msg:
            if last.get("verified") is True and last.get("accepted") is True:
                parts.append("Last verified best: " + diagnostic(raw_msg))
                parts.append("Goal: Find a strictly better equivalent design without worsening real delay_ps (or depth) or area.")
            elif last.get("verified") is True and last.get("accepted") is False:
                parts.append("Last attempt (equivalent, no PPA gain): " + diagnostic(raw_msg))
                parts.append("Goal: Try a distinct equivalent architecture with lower full area (incl. FFs) or lower real delay_ps.")
            elif "verified" not in last and "accepted" not in last:
                parts.append("Reference: " + diagnostic(raw_msg))
            else:
                tag, directive = classify_failure(raw_msg)
                parts.append(f"Repair directive [{tag}]: {directive}")
                parts.append("Last attempt: " + diagnostic(raw_msg))
    return "\n" + "\n".join(parts)
