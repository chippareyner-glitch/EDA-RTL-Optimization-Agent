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


def ppa_cost(metrics, baseline):
    """Normalized course-weighted PPA cost (0.5 * area_norm + 0.3 * depth_norm)."""
    w = scoring_weights
    base_area = max(float(baseline.get("area", 1.0)), 1e-9)
    base_depth = max(float(baseline.get("depth", 1.0)), 1.0)
    area_ratio = float(metrics["area"]) / base_area if baseline.get("area", 0) > 0 else float(metrics["area"])
    depth_ratio = float(metrics["depth"]) / base_depth if baseline.get("depth", 0) > 0 else float(metrics["depth"])
    return round(w.weight_area * area_ratio + w.weight_delay * depth_ratio, 9)


def improves(candidate, best, baseline, max_depth=None):
    """Check whether candidate strictly improves incumbent under depth & area guardrails.

    1. Depth constraint comes first: never increase depth past `limit`
       (`baseline["depth"]` by default, or user `--max-depth`). If incumbent
       still violates `limit`, progress toward `limit` wins.
    2. When `max_depth` is unset, never accept area worse than `baseline["area"]`
       so every accepted design satisfies non-worsening area AND non-worsening depth.
    3. Among feasible designs, rank by course-weighted normalized PPA cost
       `0.5 * (area / base_area) + 0.3 * (depth / base_depth)`, breaking ties by
       smaller area then smaller depth.
    """
    limit = baseline["depth"] if max_depth is None else max_depth
    cand_over = max(0, candidate["depth"] - limit)
    best_over = max(0, best["depth"] - limit)
    if cand_over != best_over:
        return cand_over < best_over
    if max_depth is None and candidate["area"] > baseline["area"] + 1e-9:
        return False

    def rank(m):
        return (ppa_cost(m, baseline), m["area"], m["depth"])

    return rank(candidate) < rank(best)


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
