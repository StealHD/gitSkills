"""Diff-bound review receipts. Evidence proves scope, never semantic correctness."""
from __future__ import annotations

import hashlib
import json
import os
import stat

from control_inventory import git, safe_target
from control_policy import finding, matches, read_input
from project_controls_common import ControlError, normalize_manifest_schema, parse_json_object, read_regular_bytes


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def command(root, *args):
    result = git(root, *args)
    if result is None or result.returncode:
        raise ControlError("review.git_failed", "Unable to resolve the requested Git review range")
    return result.stdout


def revision(root, value):
    return command(root, "rev-parse", "--verify", "--end-of-options", value + "^{commit}").decode().strip()


def blob(root, rev, prefix, path):
    result = git(root, "ls-tree", "-z", rev, "--", prefix + path)
    if result is None or result.returncode:
        raise ControlError("review.git_failed", "Unable to inspect review tree")
    if not result.stdout:
        return None
    header = result.stdout.split(b"\t", 1)[0].decode().split()
    return {"mode": header[0], "type": header[1], "object": header[2]}


def working_blob(root, path):
    target = safe_target(root, path)
    try:
        metadata = target.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(metadata.st_mode):
        raise ControlError("review.unsafe_file", "Review inputs must be regular files")
    data = read_regular_bytes(target, "review file")
    return {"mode": stat.S_IMODE(metadata.st_mode), "sha256": hashlib.sha256(data).hexdigest()}


def build_review(root, manifest, base, head=None):
    base_sha = revision(root, base)
    head_sha = revision(root, head) if head else None
    prefix = command(root, "rev-parse", "--show-prefix").decode().strip()
    # ls-tree paths below are relative to the Git root, even for nested projects.
    git_root = command(root, "rev-parse", "--show-toplevel").decode().strip()
    from pathlib import Path
    git_root = Path(git_root)
    if head_sha:
        raw = command(git_root, "show", head_sha + ":" + prefix + "project-controls.json")
        manifest = normalize_manifest_schema(parse_json_object(raw.decode("utf-8"), "review manifest"))
    raw = command(root, "diff", "--name-only", "--no-renames", "--relative", "-z", base_sha, *([head_sha] if head_sha else []), "--", ".")
    changed = {os.fsdecode(x) for x in raw.split(b"\0") if x}
    if not head_sha:
        changed.update(os.fsdecode(x) for x in command(root, "ls-files", "--others", "--exclude-standard", "-z", "--", ".").split(b"\0") if x)
    topics = manifest["topics"]
    affected = []
    for name, entry in sorted(topics.items()):
        hits = sorted(p for p in changed if matches(p, entry["watch"]) or p == entry["path"] or (entry["kind"] == "directory" and p.startswith(entry["path"] + "/")))
        if not hits:
            continue
        paths = set(hits)
        if entry["kind"] == "file":
            paths.add(entry["path"])
        elif head_sha:
            members = command(git_root, "ls-tree", "-r", "--name-only", "-z", head_sha, "--", prefix + entry["path"])
            paths.update(os.fsdecode(p)[len(prefix):] for p in members.split(b"\0") if p)
        else:
            from control_inventory import inventory
            items, _ = inventory(root, {"topics": {name: entry}})
            paths.update(i["path"] for i in items if i["kind"] != "directory" and name in i["owners"])
        evidence = [{"path": p, "before": blob(git_root, base_sha, prefix, p), "after": blob(git_root, head_sha, prefix, p) if head_sha else working_blob(root, p)} for p in sorted(paths)]
        identity = {"base": base_sha, "head": head_sha or "WORKTREE", "topic": name, "mapping": entry, "evidence": evidence}
        authority_changed = any(p == entry["path"] or (entry["kind"] == "directory" and p.startswith(entry["path"] + "/")) for p in hits)
        affected.append({"topic": name, "authority": entry["path"], "files": hits, "fingerprint": digest(identity), "authority_changed": authority_changed})
    return {"base": base_sha, "head": head_sha or "WORKTREE", "topics": affected}


def verify_receipt(review, argument, required):
    entries = {}
    if argument:
        receipt = read_input(argument)
        if set(receipt) != {"schema", "reviews"} or type(receipt["schema"]) is not int or receipt["schema"] != 1 or not isinstance(receipt["reviews"], list):
            raise ControlError("review.receipt_invalid", "Review receipt requires schema 1 and a reviews array")
        for entry in receipt["reviews"]:
            if not isinstance(entry, dict) or set(entry) != {"topic", "fingerprint", "disposition", "reason"} or not all(isinstance(v, str) for v in entry.values()):
                raise ControlError("review.receipt_invalid", "Invalid review entry fields")
            if entry["topic"] in entries or entry["disposition"] not in {"updated", "reviewed_no_change"} or not entry["reason"].strip():
                raise ControlError("review.receipt_invalid", "Review entries require unique topics, a disposition and a reason")
            entries[entry["topic"]] = entry
        if set(entries) - {t["topic"] for t in review["topics"]}:
            raise ControlError("review.receipt_invalid", "Receipt contains a topic outside the review range")
    findings = []
    for topic in review["topics"]:
        entry = entries.get(topic["topic"])
        valid = bool(entry and entry["fingerprint"] == topic["fingerprint"] and (entry["disposition"] != "updated" or topic["authority_changed"]))
        topic["reviewed"] = valid
        if not valid:
            code = "review.stale" if entry else "review.required"
            findings.append(finding(code, "review" if required else "warning", "A scope-bound review is required; document edits alone are not review evidence", topic=topic["topic"]))
    return findings
