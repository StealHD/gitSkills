"""Opt-in maintenance policy; never extends the schema-3 manifest."""
from __future__ import annotations

import fnmatch
import math
from pathlib import Path
import re
import sys

from project_controls_common import ControlError, canonical_relative, parse_json_object, read_utf8_regular

VERSION = "0.4.0"


def finding(code, severity, message, **extra):
    return {"code": code, "severity": severity, "message": message, **extra}


def read_input(argument):
    if argument == "-":
        raw = sys.stdin.read(2 * 1024 * 1024 + 1)
        if len(raw.encode("utf-8")) > 2 * 1024 * 1024:
            raise ControlError("file_too_large", "JSON input exceeds the supported size")
    else:
        path = Path(argument).absolute()
        if path.is_symlink():
            raise ControlError("symbolic_link", "JSON input must not be a symbolic link")
        raw = read_utf8_regular(path.resolve(), "JSON input")
    return parse_json_object(raw, "JSON input")


def keys(value, allowed, label):
    if not isinstance(value, dict) or set(value) - set(allowed):
        raise ControlError("policy.invalid", f"invalid fields in {label}")


def strings(value, label):
    if not isinstance(value, list) or not all(isinstance(x, str) and x for x in value):
        raise ControlError("policy.invalid", f"{label} must be a string array")
    for item in value:
        canonical_relative(item, label)
    return value


def matches(path, patterns):
    return any(fnmatch.fnmatchcase(path, p) or (p.startswith("**/") and fnmatch.fnmatchcase(path, p[3:])) for p in patterns)


def load_policy(argument=None):
    policy = read_input(argument) if argument else {"schema": 1}
    keys(policy, {"schema", "scan", "budgets", "indexes", "context"}, "policy")
    if type(policy.get("schema")) is not int or policy["schema"] != 1:
        raise ControlError("policy.schema", "policy schema must be 1")
    scan = policy.get("scan", {})
    keys(scan, {"exclude_globs", "history_globs"}, "scan")
    for k, value in scan.items():
        strings(value, k)
    for name in ("budgets", "indexes"):
        if not isinstance(policy.get(name, []), list):
            raise ControlError("policy.invalid", f"{name} must be an array")
    for rule in policy.get("budgets", []):
        keys(rule, {"glob", "max_bytes", "warn_ratio"}, "budget")
        canonical_relative(rule.get("glob"), "budget glob")
        limit = rule.get("max_bytes")
        ratio = rule.get("warn_ratio", .8)
        if type(limit) is not int or limit <= 0 or type(ratio) not in (int, float) or not math.isfinite(ratio) or not 0 < ratio <= 1:
            raise ControlError("policy.invalid", "budget requires positive max_bytes and warn_ratio in (0, 1]")
    for rule in policy.get("indexes", []):
        keys(rule, {"path", "members", "id_pattern"}, "index")
        canonical_relative(rule.get("path"), "index path")
        strings(rule.get("members"), "index members")
        if "id_pattern" in rule:
            try:
                if not isinstance(rule["id_pattern"], str):
                    raise TypeError
                re.compile(rule["id_pattern"])
            except (TypeError, re.error):
                raise ControlError("policy.invalid", "id_pattern must be a valid regular expression") from None
    context = policy.get("context", {})
    keys(context, {"always", "entrypoints"}, "context")
    strings(context.get("always", []), "context always")
    entrypoints = context.get("entrypoints", {})
    if not isinstance(entrypoints, dict):
        raise ControlError("policy.invalid", "context entrypoints must map directory paths to file paths")
    for directory, path in entrypoints.items():
        canonical_relative(directory, "context directory")
        canonical_relative(path, "context entrypoint")
        if not path.startswith(directory + "/"):
            raise ControlError("policy.invalid", "context entrypoint must be inside its directory")
    return policy
