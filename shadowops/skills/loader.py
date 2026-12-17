"""Loads SKILL.md files: YAML front matter (tools, actions, thresholds) + prose procedure.

The front matter is what the offline agent and the guardrails read; the prose body is
what an LLM agent gets as its system prompt. One file drives both.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

SKILLS_DIR = Path(__file__).resolve().parents[2] / "skills"


@dataclass
class Skill:
    name: str
    case_type: str
    description: str
    tools: list[str]
    actions: dict[str, str]
    risk: dict[str, str]
    thresholds: dict[str, float]
    body: str
    path: Path
    evidence: dict = None

    def t(self, key: str) -> float:
        return float(self.thresholds[key])


def load_skill(path: Path) -> Skill:
    text = path.read_text()
    if not text.startswith("---"):
        raise ValueError(f"{path}: missing front matter")
    _, fm, body = text.split("---", 2)
    meta = yaml.safe_load(fm)
    for k in ("name", "case_type", "tools", "actions", "thresholds"):
        if k not in meta:
            raise ValueError(f"{path}: front matter missing {k}")
    return Skill(meta["name"], meta["case_type"], meta.get("description", ""), list(meta["tools"]),
                 dict(meta["actions"]), dict(meta.get("risk") or {}), dict(meta["thresholds"]), body.strip(), path,
                 dict(meta.get("evidence") or {}))


def load_skills(directory: Path = SKILLS_DIR) -> dict[str, Skill]:
    """Keyed by case_type."""
    out = {}
    for p in sorted(directory.glob("*/SKILL.md")):
        s = load_skill(p)
        out[s.case_type] = s
    return out
