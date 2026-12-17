"""Path resolution into tool results and the small set of derivation ops claims may use."""
from __future__ import annotations

import re

_TOK = re.compile(r"([^.\[\]]+)|\[(\d+)\]")


class PathError(KeyError):
    pass


def resolve(obj, path: str):
    cur = obj
    for name, idx in _TOK.findall(path):
        try:
            cur = cur[int(idx)] if idx else cur[name]
        except (KeyError, IndexError, TypeError) as e:
            raise PathError(f"{path}: {e}") from None
    return cur


def compute(op: str, vals: list):
    if any(v is None for v in vals):
        return None
    a = vals[0]
    b = vals[1] if len(vals) > 1 else None
    if op == "ratio":
        return round(a / b, 6) if b else None
    if op == "diff":
        return round(a - b, 6)
    if op == "sum":
        return round(sum(vals), 6)
    if op == "product":
        out = 1.0
        for v in vals:
            out *= v
        return round(out, 6)
    if op == "rel_gap":
        return round(a / b - 1, 6) if b else None
    raise ValueError(op)


def same(a, b, rel=0.01) -> bool:
    if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        return a == b
    if a == b:
        return True
    return abs(a - b) <= rel * max(abs(a), abs(b), 1e-9)
