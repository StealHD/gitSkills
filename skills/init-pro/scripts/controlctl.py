#!/usr/bin/env python3
"""Read-only init-pro maintenance entrypoint with opt-in policy and review."""
from __future__ import annotations

import argparse
import json
import sys

sys.dont_write_bytecode = True

from control_inventory import inventory, load_manifest, safe_target
from control_policy import VERSION, finding, load_policy
from control_quality import budgets, check_indexes, context
from control_review import build_review, verify_receipt
from project_controls_common import ControlError, resolve_project_root


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", action="version", version="init-pro " + VERSION)
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("audit", "check", "context"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--project-root", required=True)
        cmd.add_argument("--format", choices=("json", "markdown"), default="json")
        cmd.add_argument("--policy")
        if name == "audit":
            cmd.add_argument("--include-history", action="store_true")
            cmd.add_argument("--max-commits", type=int, default=200)
        else:
            cmd.add_argument("--base")
            cmd.add_argument("--head")
        if name == "check":
            cmd.add_argument("--require-review", action="store_true")
            cmd.add_argument("--review-json")
        if name == "context":
            cmd.add_argument("--topic", action="append", default=[])
    return p


def execute(args):
    root = resolve_project_root(args.project_root)
    policy = load_policy(args.policy)
    report = {"schema": 1, "tool_version": VERSION, "command": args.command, "scope": {"structure": "WORKTREE", "policy_configured": bool(args.policy)}, "findings": []}
    if args.command == "audit":
        if args.max_commits <= 0:
            raise ControlError("arguments.invalid", "max-commits must be positive")
        import audit_project_controls as auditor
        data = auditor.audit(root, args.max_commits, policy=policy, include_history=args.include_history)
        report["audit"] = data
        report["findings"].extend(data["diagnostics"])
        report["scope"].update({"inventory": data["inventory_mode"], "include_history": args.include_history})
        manifest, _ = load_manifest(root)
    else:
        if args.head and not args.base or (args.command == "check" and (args.require_review or args.review_json) and not args.base):
            raise ControlError("arguments.invalid", "head and review options require --base")
        if args.command == "check" and args.policy == "-" and args.review_json == "-":
            raise ControlError("arguments.invalid", "policy and review cannot both consume stdin")
        # Reject secret/symlink authorities before a structural reader opens them.
        manifest, _ = load_manifest(root)
        if manifest:
            for entry in manifest["topics"].values():
                safe_target(root, entry["path"])
        import validate_project_controls as validator
        try:
            structural = validator.validate(root, "project-controls.json", None)
        except validator.UsageError:
            raise ControlError("structure.path_error", "Structural check encountered an unsafe or unreadable control path") from None
        report["findings"].extend(structural["findings"])
        manifest, _ = load_manifest(root)
        if manifest is None or any(f["severity"] == "error" for f in report["findings"]):
            return report
        for entry in manifest["topics"].values():
            safe_target(root, entry["path"])
        review = build_review(root, manifest, args.base, args.head) if args.base else None
        if review:
            report["review"] = review
            if args.command == "check":
                report["findings"].extend(verify_receipt(review, args.review_json, args.require_review))
        items, mode = inventory(root, manifest, policy)
        report["scope"]["inventory"] = mode
        report["inventory"] = {"files": sum(i["kind"] == "file" for i in items), "mapped_bytes": sum(i["bytes"] for i in items if i["owners"])}
        if args.command == "context":
            selected = list(args.topic) + ([t["topic"] for t in review["topics"]] if review else [])
            data, findings = context(root, manifest, selected, policy)
            report["context"] = data
            report["findings"].extend(findings)
        else:
            data, findings = budgets(root, items, policy)
            report["budgets"] = data
            report["findings"].extend(findings)
            report["findings"].extend(check_indexes(root, items, policy))
            # validate() already performs complete root/archive WORKLOG validation once.
            report["checks"] = ["manifest", "worklog", "budgets", "indexes"]
    if manifest:
        report["findings"].extend(finding("watch.unconfigured", "warning", "Topic has no watch coverage", topic=name) for name, entry in sorted(manifest["topics"].items()) if not entry["watch"])
    report["semantic_review"] = ["Verify current phase and enabled capabilities against evidence.", "Check superseded decisions and incomplete validation claims.", "Reading candidates do not override repository instructions."]
    return report


def emit(report, format_name):
    if format_name == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
        return
    print(f"# init-pro {report['tool_version']} {report['command']}\n\nStatus: **{report['status']}**\n")
    print("Scope: " + json.dumps(report.get("scope", {}), ensure_ascii=False) + "\n")
    for item in report["findings"]:
        location = item.get("path", item.get("topic", ""))
        print(f"- [{item['severity']}] {item['code']}: {item['message']} {location}")
    for key in ("audit", "inventory", "budgets", "context", "review", "checks", "semantic_review"):
        if key in report:
            print(f"\n## {key}\n\n```json\n{json.dumps(report[key], ensure_ascii=False, indent=2)}\n```")


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        report = execute(args)
        levels = {f["severity"] for f in report["findings"]}
        status, code = ("FAIL", 1) if "error" in levels else ("REVIEW_REQUIRED", 3) if "review" in levels else ("STRUCTURAL_PASS", 0)
    except (ControlError, OSError, UnicodeError, ValueError) as exc:
        report = {"schema": 1, "tool_version": VERSION, "command": args.command, "findings": [finding(getattr(exc, "code", "input.invalid"), "error", "Maintenance input could not be processed safely")]}
        status, code = "ERROR", 2
    report["status"] = status
    emit(report, args.format)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
