"""Run state, course-weighted PPA selection, and RTLScout Elite Pool."""

import math
import random
from typing import TypedDict

from src.config import scoring_weights
from src.optimizer.reflector import classify_failure, diagnostic


class RunState(TypedDict, total=False):
    baseline: dict
    best: dict
    path: str
    working_source: str
    critical_path: dict
    elite_pool: list
    lessons: list
    round: int
    label: str
    candidate: str
    candidate_raw_source: str
    prescreen_metrics: dict
    prescreen_cp: dict
    verified: bool
    stop: bool
    message: str
    history: list


def course_optimization_score(area_score, delay_score, token_score, runtime_score):
    """Combine course-normalized component scores, once their rankings are known."""
    w = scoring_weights
    return (
        w.weight_area * area_score
        + w.weight_delay * delay_score
        + w.weight_token * token_score
        + w.weight_runtime * runtime_score
    )


def _has_delay_ps(*items):
    return all(isinstance(m, dict) and m.get("delay_ps") is not None for m in items)


def ppa_cost(metrics, baseline):
    """Normalized course-weighted PPA cost (0.5 * area_norm + 0.3 * timing_norm).

    Uses real Liberty critical-path delay (`delay_ps`, from ABC `stime -p`) whenever both
    `metrics` and `baseline` provide it; falls back to combinational gate-count `depth`.
    """
    w = scoring_weights
    base_area = max(float(baseline.get("area", 1.0)), 1e-9)
    area_ratio = float(metrics["area"]) / base_area if baseline.get("area", 0) > 0 else float(metrics["area"])
    if _has_delay_ps(metrics, baseline):
        base_delay = float(baseline["delay_ps"])
        if base_delay > 0:
            timing_ratio = float(metrics["delay_ps"]) / base_delay
        else:
            timing_ratio = 0.0 if float(metrics["delay_ps"]) <= 1e-9 else float(metrics["delay_ps"])
    else:
        base_depth = max(float(baseline.get("depth", 1.0)), 1.0)
        timing_ratio = float(metrics["depth"]) / base_depth if baseline.get("depth", 0) > 0 else float(metrics["depth"])
    return round(w.weight_area * area_ratio + w.weight_delay * timing_ratio, 9)


def weighted_gain_pp(metrics, baseline):
    """Return weighted hardware gain in percentage points: 50*(1-A/A0) + 30*(1-T/T0)."""
    w = scoring_weights
    ba = max(float(baseline.get("area", 1.0)), 1e-9)
    a_gain = (1.0 - float(metrics["area"]) / ba) * 100.0 if baseline.get("area", 0) > 0 else 0.0
    if _has_delay_ps(metrics, baseline) and float(baseline["delay_ps"]) > 0:
        t_gain = (1.0 - float(metrics["delay_ps"]) / float(baseline["delay_ps"])) * 100.0
    else:
        bd = max(float(baseline.get("depth", 1.0)), 1.0)
        t_gain = (1.0 - float(metrics["depth"]) / bd) * 100.0 if baseline.get("depth", 0) > 0 else 0.0
    return round(w.weight_area * a_gain + w.weight_delay * t_gain, 5)


def is_strict_feasible(metrics, baseline, *, max_depth=None):
    """Return True iff candidate strictly shrinks area without worsening timing."""
    if not isinstance(metrics, dict) or not isinstance(baseline, dict):
        return False
    if float(metrics["area"]) >= float(baseline["area"]) - 1e-9:
        return False
    if max_depth is not None:
        return int(metrics["depth"]) <= int(max_depth)
    if _has_delay_ps(metrics, baseline):
        return float(metrics["delay_ps"]) <= float(baseline["delay_ps"]) + 1e-6
    return int(metrics["depth"]) <= int(baseline["depth"])


def improves(candidate, best, baseline, max_depth=None, *, selection_mode="strict"):
    """Check whether candidate strictly improves incumbent under timing & area guardrails.

    `selection_mode="strict"` (default): enforces non-worsening area AND non-worsening timing
    when `max_depth` is unset.
    `selection_mode="weighted"`: ranks purely by weighted hardware cost `0.5*(A/A0) + 0.3*(T/T0)`
    (allowing single-metric trade-offs, matching L5-L9 dual-flow STA experiments).
    """
    use_delay = (max_depth is None) and _has_delay_ps(candidate, best, baseline)
    if selection_mode == "weighted":
        if max_depth is not None and candidate["depth"] > max_depth:
            return False

        def rank_w(m):
            timing = float(m["delay_ps"]) if use_delay else m["depth"]
            return (ppa_cost(m, baseline), m["area"], timing, m["depth"])

        return rank_w(candidate) < rank_w(best)

    if use_delay:
        limit_ps = float(baseline["delay_ps"])
        cand_over = max(0.0, float(candidate["delay_ps"]) - limit_ps - 1e-6)
        best_over = max(0.0, float(best["delay_ps"]) - limit_ps - 1e-6)
        if abs(cand_over - best_over) > 1e-9:
            return cand_over < best_over
    else:
        limit = baseline["depth"] if max_depth is None else max_depth
        cand_over = max(0, candidate["depth"] - limit)
        best_over = max(0, best["depth"] - limit)
        if cand_over != best_over:
            return cand_over < best_over
    if max_depth is None and candidate["area"] > baseline["area"] + 1e-9:
        return False

    def rank(m):
        timing = float(m["delay_ps"]) if use_delay else m["depth"]
        return (ppa_cost(m, baseline), m["area"], timing, m["depth"])

    return rank(candidate) < rank(best)


def sta_verdict(baseline, final, *, equivalent=True, is_fallback=False):
    """Evaluate strict TA final acceptance using complete area (incl. FF) + real `delay_ps`."""
    if is_fallback:
        return {"accepted": False, "status": "FALLBACK", "reasons": ["baseline_fallback"]}
    reasons = []
    if not equivalent:
        reasons.append("equiv_failed")
    if float(final["area"]) >= float(baseline["area"]) - 1e-9:
        reasons.append("area_not_reduced")
    if _has_delay_ps(baseline, final):
        if float(final["delay_ps"]) > float(baseline["delay_ps"]) + 1e-6:
            reasons.append("delay_exceeded")
    elif int(final["depth"]) > int(baseline["depth"]):
        reasons.append("depth_exceeded")
    if not reasons:
        return {"accepted": True, "status": "ACCEPT", "reasons": []}
    return {"accepted": False, "status": "REJECT", "reasons": reasons}


def demo_verdict(baseline, final, *, equivalent=True, is_fallback=False):
    """Evaluate strict course Demo acceptance separately from internal PPA ranking.

    Course Demo (`run_demo.sh`) requires:
    - equivalence check PASS (and not an unmodified baseline fallback),
    - area strictly smaller than baseline,
    - depth less than or equal to baseline.
    """
    if is_fallback:
        return {"accepted": False, "status": "FALLBACK", "reasons": ["baseline_fallback"]}
    reasons = []
    if not equivalent:
        reasons.append("equiv_failed")
    if float(final["area"]) >= float(baseline["area"]) - 1e-9:
        reasons.append("area_not_reduced")
    if int(final["depth"]) > int(baseline["depth"]):
        reasons.append("depth_exceeded")
    if not reasons:
        return {"accepted": True, "status": "ACCEPT", "reasons": []}
    return {"accepted": False, "status": "REJECT", "reasons": reasons}


class ElitePool:
    """RTLScout-inspired Elite Pool with z-score softmax seeding and lessons memory."""

    def __init__(self, baseline, max_size=4, temperature=1.0, seed=42):
        self.baseline = baseline
        self.max_size = max_size
        self.temperature = max(temperature, 1e-3)
        self.rng = random.Random(seed)
        self.entries = []
        self.lessons = []

    def add(self, label, code, metrics, path=None):
        cost = ppa_cost(metrics, self.baseline)
        for existing in self.entries:
            if existing["code"].strip() == code.strip():
                return
        self.entries.append({
            "label": label,
            "code": code,
            "metrics": dict(metrics),
            "cost": cost,
            "path": str(path) if path else None,
        })
        self.entries.sort(key=lambda e: (e["cost"], e["metrics"]["area"], e["metrics"]["depth"]))
        if len(self.entries) > self.max_size:
            self.entries = self.entries[: self.max_size]

    def sample_seed(self):
        """Sample an elite entry via softmax(-z_i / T) over z-score normalized costs."""
        if not self.entries:
            return None
        if len(self.entries) == 1:
            return self.entries[0]
        costs = [e["cost"] for e in self.entries]
        mean = sum(costs) / len(costs)
        var = sum((c - mean) ** 2 for c in costs) / len(costs)
        std = math.sqrt(var) if var > 1e-12 else 1.0
        weights = [math.exp(-((c - mean) / std) / self.temperature) for c in costs]
        total = sum(weights)
        pick = self.rng.random() * total
        acc = 0.0
        for entry, w in zip(self.entries, weights):
            acc += w
            if pick <= acc:
                return entry
        return self.entries[0]

    def record_lesson(self, round_idx, label, verified, accepted, metrics, baseline, reason=""):
        if verified and accepted and metrics:
            da = metrics["area"] - baseline["area"]
            dd = metrics["depth"] - baseline["depth"]
            self.lessons.append(
                f"R{round_idx}({label}) WIN: area {da:+.2f}, depth {dd:+d}"
            )
        elif verified and metrics:
            self.lessons.append(
                f"R{round_idx}({label}) EQUIV-NO-GAIN: area={metrics['area']:.2f}, depth={metrics['depth']}"
            )
        elif metrics and "skipped SEC" in reason:
            self.lessons.append(
                f"R{round_idx}({label}) NO-PPA-GAIN: area={metrics['area']:.2f}, depth={metrics['depth']}"
            )
        else:
            tag, _ = classify_failure(reason)
            short = diagnostic(reason or "verification failed", limit=110).splitlines()[0]
            self.lessons.append(f"R{round_idx}({label}) REJECT[{tag}]: {short}")
        if len(self.lessons) > 6:
            self.lessons = self.lessons[-6:]
