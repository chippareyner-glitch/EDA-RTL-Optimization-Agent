"""Store compact, tool-verified optimization experience and anti-patterns across RTL designs.

Inspired by Dr. RTL (ICCAD'26) four-tier skill confidence (`high` / `medium` / `low` / `do_not_use`)
with dynamic promotion/demotion based on cross-design verification outcomes.
"""

from contextlib import closing
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from src.utils.verilog_helper import uncomment


OPERATORS = {
    "mux": r"\?|\bcase[xz]?\b",
    "multiply": r"(?<=[\w\])])\s*\*\s*(?=[\w(])",
    "add": r"\+",
    "subtract": r"-",
    "compare": r"(?<!<)<(?!<)|(?<!>)>(?!>)|[!=]=",
    "shift": r"<<|>>",
    "register": r"\b(?:posedge|negedge|always_ff)\b",
}

STRUCT_PATTERNS = {
    "explicit_x": r"\b\d*'[bhdx][0-9a-f_]*[xz][0-9a-f_xz]*\b",
    "signed_arith": r"\bsigned\b",
    "multi_shift": r"(?:<<|>>).*(?:<<|>>)",
    "mux_arith": r"(?:\?.*[\+\-\*]|[\+\-\*].*\?|\bcase[xz]?\b.*[\+\-\*])",
    "counter_wrap": r"==\s*(?:\d+'[bdh])?(?:3|7|15|31|63|127|255|0x[fF]+)\b",
    "pipeline_regs": r"(?:always\s*@\s*\([^)]*(?:posedge|negedge)[^)]*\).*?){2,}",
}

ALL_TAGS = set(OPERATORS) | set(STRUCT_PATTERNS)
CONFIDENCE_RANK = {"high": 3, "medium": 2, "low": 1, "do_not_use": 0}
METADATA = re.compile(r"^[ \t]*//[ \t]*rtl-experience:[ \t]*([^\r\n]*)\r?$", re.M)

_EXTRA_COLUMNS = (
    ("kind", "TEXT NOT NULL DEFAULT 'skill'"),
    ("confidence", "TEXT NOT NULL DEFAULT 'low'"),
    ("support_designs", "INTEGER NOT NULL DEFAULT 1"),
    ("applied_wins", "INTEGER NOT NULL DEFAULT 0"),
    ("applied_fails", "INTEGER NOT NULL DEFAULT 0"),
    ("source", "TEXT NOT NULL DEFAULT 'online'"),
    ("failure_tag", "TEXT NOT NULL DEFAULT ''"),
    ("design_family", "TEXT NOT NULL DEFAULT ''"),
)


@dataclass(frozen=True)
class Skill:
    tags: tuple[str, ...]
    strategy: str
    conditions: str


def fingerprint(rtl):
    normalized = re.sub(r"\s+", " ", uncomment(rtl)).strip()
    return hashlib.sha256(normalized.encode()).hexdigest()


def strategy_key(tags, strategy):
    norm = re.sub(r"[^a-z0-9]+", " ", strategy.lower()).strip()
    return hashlib.sha256((",".join(sorted(set(tags))) + "|" + norm).encode()).hexdigest()[:24]


def features(rtl):
    """Return matched base operator tags (kept backward compatible with existing callers)."""
    clean = uncomment(rtl)
    return frozenset(tag for tag, pattern in OPERATORS.items() if re.search(pattern, clean))


def structural_features(rtl):
    """Return union of base operator tags and lightweight RTL structural tags."""
    clean = uncomment(rtl)
    matched = {tag for tag, pattern in OPERATORS.items() if re.search(pattern, clean)}
    for tag, pattern in STRUCT_PATTERNS.items():
        if re.search(pattern, clean, re.I | re.S):
            matched.add(tag)
    if re.search(r"\b(?:posedge|negedge)\b", clean) and len(re.findall(r"<=", clean)) >= 3:
        matched.add("pipeline_regs")
    return frozenset(matched)


def _compute_confidence(kind, support_designs, applied_wins, applied_fails):
    if kind == "anti_pattern":
        return "do_not_use"
    # Require failures across >=2 independent design families before demoting a positive skill.
    if applied_fails >= 2 and applied_fails > applied_wins:
        return "do_not_use"
    total_support = int(support_designs) + int(applied_wins)
    if total_support >= 3 and applied_wins >= applied_fails:
        return "high"
    if total_support >= 2 and applied_wins >= applied_fails:
        return "medium"
    return "low"


def split_skill(reply, parent):
    """An optional comment can describe the actual change in the same model reply."""
    matches = METADATA.findall(reply)
    if not matches:
        return reply, None
    rtl = METADATA.sub("", reply)
    if len(matches) != 1 or len(matches[0]) > 700:
        return rtl, None
    try:
        data = json.loads(matches[0])
        tags, strategy, conditions = data["tags"], data["strategy"], data["conditions"]
    except (ValueError, TypeError, KeyError):
        return rtl, None
    if (
        not isinstance(tags, list) or not 1 <= len(tags) <= 4
        or any(not isinstance(tag, str) or tag not in ALL_TAGS for tag in tags)
        or not isinstance(strategy, str) or not 1 <= len(strategy.strip()) <= 200
        or not isinstance(conditions, str) or not 1 <= len(conditions.strip()) <= 140
        or not set(tags) <= structural_features(parent)
    ):
        return rtl, None
    return rtl, Skill(tuple(sorted(set(tags))), " ".join(strategy.split()), " ".join(conditions.split()))


def _ensure_schema(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS rtl_experience (
            id TEXT PRIMARY KEY, design TEXT NOT NULL, sequential INTEGER NOT NULL,
            parent TEXT NOT NULL, candidate TEXT NOT NULL, tags TEXT NOT NULL,
            strategy TEXT NOT NULL, conditions TEXT NOT NULL,
            area_before REAL NOT NULL, area_after REAL NOT NULL,
            depth_before INTEGER NOT NULL, depth_after INTEGER NOT NULL,
            evidence TEXT NOT NULL
        )
    """)
    existing = {row[1] for row in db.execute("PRAGMA table_info(rtl_experience)").fetchall()}
    for col, col_def in _EXTRA_COLUMNS:
        if col not in existing:
            db.execute(f"ALTER TABLE rtl_experience ADD COLUMN {col} {col_def}")
    db.execute("""
        CREATE TABLE IF NOT EXISTS rtl_experience_support (
            skill_id TEXT NOT NULL,
            design_key TEXT NOT NULL,
            evidence TEXT NOT NULL,
            PRIMARY KEY (skill_id, design_key)
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS rtl_experience_outcomes (
            skill_id TEXT NOT NULL,
            design_key TEXT NOT NULL,
            outcome TEXT NOT NULL,
            PRIMARY KEY (skill_id, design_key, outcome)
        )
    """)


class ExperienceStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            _ensure_schema(db)

    def _register_support(self, db, skill_id, design_key, evidence):
        db.execute(
            "INSERT OR IGNORE INTO rtl_experience_support VALUES (?, ?, ?)",
            (skill_id, design_key, evidence),
        )
        return db.execute(
            "SELECT COUNT(*) FROM rtl_experience_support WHERE skill_id = ?",
            (skill_id,),
        ).fetchone()[0]

    def record(self, skill, design, parent, candidate, before, after, evidence,
               *, source="online", design_family="", struct_tags=None, allow_seed=False):
        # Caller supplies metrics only for an accepted, formally verified candidate.
        if not allow_seed and (
            after["area"] > before["area"] + 1e-9 or after["depth"] > before["depth"]
            or (after["area"] >= before["area"] - 1e-9 and after["depth"] >= before["depth"])
        ):
            return None
        parent_id, candidate_id = fingerprint(parent), fingerprint(candidate)
        design_key = (design_family or design).strip().lower()
        tags = tuple(sorted(set(skill.tags) | (set(struct_tags) if struct_tags else set())))
        seq = int("register" in features(parent))
        # Deduplicate equivalent strategies across independent designs to promote confidence.
        skey = strategy_key(skill.tags, skill.strategy)
        skill_id = hashlib.sha256(f"{design}:{parent_id}:{candidate_id}".encode()).hexdigest()[:24]
        with closing(sqlite3.connect(self.path)) as db, db:
            match = db.execute("""
                SELECT id, support_designs, applied_wins, applied_fails, tags, area_before, area_after
                FROM rtl_experience
                WHERE kind = 'skill' AND sequential = ? AND strategy = ?
                LIMIT 1
            """, (seq, skill.strategy)).fetchone()
            if match is None:
                # Also match via normalized strategy_key for minor punctuation differences.
                candidates = db.execute("""
                    SELECT id, support_designs, applied_wins, applied_fails, tags, strategy, area_before, area_after
                    FROM rtl_experience WHERE kind = 'skill' AND sequential = ?
                """, (seq,)).fetchall()
                for row in candidates:
                    if strategy_key(row[4].split(","), row[5]) == skey:
                        match = (row[0], row[1], row[2], row[3], row[4], row[6], row[7])
                        break

            if match is not None:
                existing_id, _, wins, fails, old_tags, old_ab, old_aa = match
                support = max(1, self._register_support(db, existing_id, design_key, evidence))
                merged_tags = ",".join(sorted(set(old_tags.split(",")) | set(tags)))
                conf = _compute_confidence("skill", support, wins, fails)
                # Keep best relative area improvement as headline evidence when promoting.
                old_ratio = (old_aa / old_ab) if old_ab > 0 else 1.0
                new_ratio = (after["area"] / before["area"]) if before["area"] > 0 else 1.0
                if new_ratio < old_ratio:
                    db.execute("""
                        UPDATE rtl_experience
                        SET tags=?, support_designs=?, confidence=?, area_before=?, area_after=?,
                            depth_before=?, depth_after=?, evidence=?
                        WHERE id=?
                    """, (merged_tags, support, conf, before["area"], after["area"],
                          before["depth"], after["depth"], evidence, existing_id))
                else:
                    db.execute("""
                        UPDATE rtl_experience
                        SET tags=?, support_designs=?, confidence=?
                        WHERE id=?
                    """, (merged_tags, support, conf, existing_id))
                return existing_id

            db.execute("""
                INSERT OR IGNORE INTO rtl_experience (
                    id, design, sequential, parent, candidate, tags, strategy, conditions,
                    area_before, area_after, depth_before, depth_after, evidence,
                    kind, confidence, support_designs, applied_wins, applied_fails,
                    source, failure_tag, design_family
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'skill', 'low', 1, 0, 0, ?, '', ?)
            """, (skill_id, design, seq, parent_id, candidate_id,
                  ",".join(tags), skill.strategy, skill.conditions,
                  before["area"], after["area"], before["depth"], after["depth"], evidence,
                  source, design_family))
            self._register_support(db, skill_id, design_key, evidence)
        return skill_id

    def record_anti_pattern(self, tags, strategy, conditions, design, failure_tag, evidence,
                            *, sequential=None, source="online", design_family=""):
        norm_tags = tuple(sorted(set(t for t in tags if t in ALL_TAGS)))
        if not norm_tags:
            norm_tags = ("mux",)
        seq = int(bool(sequential)) if sequential is not None else int("register" in norm_tags)
        clean_strat = " ".join(strategy.split())[:200]
        clean_cond = " ".join(conditions.split())[:140]
        item_id = hashlib.sha256(f"anti:{seq}:{failure_tag}:{clean_strat}".encode()).hexdigest()[:24]
        design_key = (design_family or design).strip().lower()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""
                INSERT OR IGNORE INTO rtl_experience (
                    id, design, sequential, parent, candidate, tags, strategy, conditions,
                    area_before, area_after, depth_before, depth_after, evidence,
                    kind, confidence, support_designs, applied_wins, applied_fails,
                    source, failure_tag, design_family
                ) VALUES (?, ?, ?, '', '', ?, ?, ?, 0.0, 0.0, 0, 0, ?,
                          'anti_pattern', 'do_not_use', 1, 0, 0, ?, ?, ?)
            """, (item_id, design, seq, ",".join(norm_tags), clean_strat, clean_cond,
                  evidence, source, failure_tag, design_family))
            support = max(1, self._register_support(db, item_id, design_key, evidence))
            db.execute(
                "UPDATE rtl_experience SET support_designs=? WHERE id=?",
                (support, item_id),
            )
        return item_id

    def record_outcome(self, skill_ids, *, succeeded, improved=False, design_key=""):
        """Update confidence tiers per distinct design family after applying retrieved skills."""
        if not skill_ids:
            return
        norm_key = design_key.strip().lower()
        with closing(sqlite3.connect(self.path)) as db, db:
            for sid in skill_ids:
                row = db.execute("""
                    SELECT kind, support_designs, applied_wins, applied_fails
                    FROM rtl_experience WHERE id = ?
                """, (sid,)).fetchone()
                if row is None or row[0] == "anti_pattern":
                    continue
                kind, support, wins, fails = row
                if succeeded and improved:
                    outcome = "win"
                elif not succeeded:
                    outcome = "fail"
                else:
                    continue
                if not norm_key:
                    norm_key = f"__legacy_{outcome}_{wins + fails + 1}"
                db.execute(
                    "INSERT OR IGNORE INTO rtl_experience_outcomes VALUES (?, ?, ?)",
                    (sid, norm_key, outcome),
                )
                wins = db.execute(
                    "SELECT COUNT(*) FROM rtl_experience_outcomes WHERE skill_id=? AND outcome='win'",
                    (sid,),
                ).fetchone()[0]
                fails = db.execute(
                    "SELECT COUNT(*) FROM rtl_experience_outcomes WHERE skill_id=? AND outcome='fail'",
                    (sid,),
                ).fetchone()[0]
                conf = _compute_confidence(kind, support, wins, fails)
                db.execute("""
                    UPDATE rtl_experience
                    SET applied_wins=?, applied_fails=?, confidence=?
                    WHERE id=?
                """, (wins, fails, conf, sid))

    def _match_rows(self, db, kind, design, design_family, tags, seq, include_do_not_use=False):
        params = [kind, design, int(seq)]
        query = """
            SELECT id, tags, strategy, conditions, confidence, support_designs,
                   applied_wins, applied_fails, failure_tag, design_family, area_before, area_after
            FROM rtl_experience
            WHERE kind = ? AND design != ? AND sequential = ?
        """
        if not include_do_not_use:
            query += " AND confidence != 'do_not_use'"
        if design_family:
            query += " AND (design_family = '' OR LOWER(design_family) != LOWER(?))"
            params.append(design_family)
        query += " ORDER BY rowid DESC LIMIT 256"
        rows = db.execute(query, params).fetchall()
        matched = []
        for row in rows:
            row_tags = set(row[1].split(",")) if row[1] else set()
            if not row_tags:
                continue
            overlap = len(row_tags & tags)
            is_subset = row_tags <= tags
            if is_subset or (kind == "anti_pattern" and overlap >= 2) or (
                kind == "skill" and overlap >= 2 and overlap / len(row_tags) >= 0.6
            ):
                conf_score = CONFIDENCE_RANK.get(row[4], 1)
                ratio = (row[11] / row[10]) if row[10] and row[10] > 0 else 1.0
                gain = 1.0 - ratio
                matched.append((
                    conf_score,
                    int(is_subset),
                    overlap,
                    int(row[5]) + int(row[6]),
                    round(gain, 4),
                    row,
                ))
        matched.sort(key=lambda item: (-item[0], -item[1], -item[2], -item[3], -item[4]))
        return [item[5] for item in matched]

    def retrieve_bundle(self, design, parent, *, max_skills=2, max_warnings=2, design_family=""):
        """Retrieve ranked positive skills and matching `do_not_use` anti-patterns."""
        tags = structural_features(parent)
        seq = "register" in tags
        skills = {}
        warnings = {}
        seen_s = set()
        seen_w = set()
        with closing(sqlite3.connect(self.path)) as db:
            for row in self._match_rows(db, "skill", design, design_family, tags, seq, include_do_not_use=False):
                key, _, strategy, conditions, conf, support, *_ = row
                pair = (strategy, conditions)
                if pair not in seen_s:
                    skills[key] = {
                        "strategy": strategy,
                        "conditions": conditions,
                        "confidence": conf,
                    }
                    seen_s.add(pair)
                if len(skills) >= max_skills:
                    break
            for row in self._match_rows(db, "anti_pattern", design, design_family, tags, seq, include_do_not_use=True):
                key, _, strategy, conditions, _, _, _, _, ftag, *_ = row
                pair = (strategy, conditions)
                if pair not in seen_w:
                    warnings[key] = {
                        "avoid": strategy,
                        "conditions": conditions,
                        "failure_tag": ftag,
                    }
                    seen_w.add(pair)
                if len(warnings) >= max_warnings:
                    break
        return {"skills": skills, "do_not_use": warnings}

    def retrieve(self, design, parent, *, max_skills=2, design_family=""):
        """Backward-compatible helper returning only positive skills dict."""
        bundle = self.retrieve_bundle(design, parent, max_skills=max_skills, max_warnings=0,
                                      design_family=design_family)
        return {
            key: {"strategy": val["strategy"], "conditions": val["conditions"]}
            for key, val in bundle["skills"].items()
        }

    def summary(self):
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("""
                SELECT kind, confidence, COUNT(*) FROM rtl_experience
                GROUP BY kind, confidence
            """).fetchall()
        return {f"{k}:{c}": n for k, c, n in rows}
