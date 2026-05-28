"""Port of backend/internal/eval/engine.go — evaluation runs entirely client-side."""

from __future__ import annotations
from typing import Any
from .hash import bucket


def evaluate(flag: dict, user: dict, segments: dict[str, list] | None = None) -> int:
    if segments is None:
        segments = {}

    if not flag.get("enabled"):
        return flag.get("default_variation", 0)

    rules = flag.get("rules") or []
    if not rules:
        return flag.get("default_variation", 0)

    num_variations = len(flag.get("variations") or [])
    default = flag.get("default_variation", 0)

    for rule in rules:
        if _matches_all(rule.get("conditions") or [], user, segments):
            return _serve(rule, flag["key"], user.get("key", ""), num_variations, default)

    return default


def _serve(rule: dict, flag_key: str, user_key: str, num_variations: int, default: int) -> int:
    if rule.get("serve") is not None:
        idx = rule["serve"]
        return idx if 0 <= idx < num_variations else default

    rollout = rule.get("rollout") or []
    if rollout:
        return _rollout(rollout, flag_key, user_key, num_variations, default)

    return default


def _rollout(steps: list, flag_key: str, user_key: str, num_variations: int, default: int) -> int:
    b = bucket(flag_key, user_key)
    cumulative = 0
    for step in steps:
        cumulative += step["weight"]
        if b < cumulative:
            idx = step["variation"]
            return idx if 0 <= idx < num_variations else default
    return default


def _matches_all(conditions: list, user: dict, segments: dict) -> bool:
    return all(_match(c, user, segments) for c in conditions)


def _match(c: dict, user: dict, segments: dict) -> bool:
    raw = user.get(c["attribute"])
    if raw is None:
        return False
    attr = str(raw)

    values = c.get("values") or []
    if c.get("segment") and c.get("operator") in ("in", "notIn"):
        values = segments.get(c["segment"]) or []

    op = c.get("operator", "")

    if op == "equals":
        return bool(values) and attr == str(values[0])
    if op == "in":
        return any(attr == str(v) for v in values)
    if op == "notIn":
        return not any(attr == str(v) for v in values)
    if op == "contains":
        return bool(values) and str(values[0]) in attr
    if op == "startsWith":
        return bool(values) and attr.startswith(str(values[0]))
    if op == "endsWith":
        return bool(values) and attr.endswith(str(values[0]))
    if op in ("gt", "gte", "lt", "lte"):
        return _compare_numeric(op, attr, values)

    return False


def _compare_numeric(op: str, attr: str, values: list) -> bool:
    if not values:
        return False
    try:
        a, b = float(attr), float(str(values[0]))
    except ValueError:
        return False
    return {"gt": a > b, "gte": a >= b, "lt": a < b, "lte": a <= b}[op]
