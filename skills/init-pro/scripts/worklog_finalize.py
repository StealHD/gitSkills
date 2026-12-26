"""Single-record terminal evidence updates using the existing WORKLOG primitives."""
from __future__ import annotations

import hashlib
import os

from project_controls_common import read_regular_bytes, target_without_symlinks

MUTABLE = frozenset({"status", "validation", "unresolved", "commit", "pr"})


def locate(api, config, task_id):
    if config.mode != "compact":
        raise api.SafetyError("worklog_disabled", "worklog mode is off")
    root, archives = api.load_logs(config)
    findings = api.aggregate_findings(config, root, archives, include_limit=True, require_root=True)
    if findings:
        raise api.EntryValidationError(findings)
    matches = [(log, r) for log in [root, *archives] for r in log.records if r.entry["task_id"] == task_id]
    if len(matches) != 1:
        raise api.SafetyError("task_not_found", "task_id must identify one existing record")
    return matches[0]


def show(api, config, task_id):
    log, record = locate(api, config, task_id)
    return {"status": "FOUND", "path": log.path_text, "entry": record.entry,
            "entry_sha256": api.canonical_plan_hash(record.entry)}


def replace_record(api, config, log, text):
    """One rename commits either the old or complete new file; no multi-file rotation."""
    before = log.snapshot
    after = api.snapshot_after_write(before, text)
    if len(after.content) > api.MAX_INPUT_BYTES:
        raise api.SafetyError("file_too_large", "rendered worklog exceeds the supported size")
    root_fd = api.open_directory_fd(config.root, "project root")
    handle, staged, verification = None, None, None
    try:
        handle = api.open_target_handle(root_fd, config, log.path, [], create_parents=False)
        if not api.snapshot_equal(api.snapshot_handle(handle), before):
            raise api.SafetyError("concurrent_change", "worklog changed after preview")
        staged = api.write_temp_file(log.path, after.content, after.mode, parent_fd=handle.parent_fd)
        verification = api.verify_staged_for_publication(handle, staged, after)
        api.verify_target_handle(root_fd, config, handle)
        if not api.snapshot_equal(api.snapshot_handle(handle), before):
            raise api.SafetyError("concurrent_change", "worklog changed before publication")
        os.replace(staged.path.name, handle.leaf, src_dir_fd=handle.parent_fd, dst_dir_fd=handle.parent_fd)
        if api.target_identity(handle) != (staged.device, staged.inode) or not api.snapshot_equal(api.snapshot_handle(handle), after):
            raise api.SafetyError("concurrent_change", "published worklog could not be verified")
        api.fsync_directory(log.path.parent, descriptor=handle.parent_fd)
    finally:
        if verification is not None:
            os.close(verification)
        if staged is not None and handle is not None:
            api.unlink_staged_if_unchanged(handle, staged, missing_ok=True)
        if handle is not None:
            os.close(handle.parent_fd)
        os.close(root_fd)


def finalize(api, config, task_id, entry_argument, *, dry_run, approve_plan):
    log, record = locate(api, config, task_id)
    desired = api.read_entry_json(entry_argument)
    findings = api.validate_entry(desired, log.path_text, config.topics)
    findings.extend(api.sensitive_findings(api.stable_json(desired), log.path_text))
    if findings:
        raise api.EntryValidationError(findings)
    immutable_before = {k: v for k, v in record.entry.items() if k not in MUTABLE}
    immutable_after = {k: v for k, v in desired.items() if k not in MUTABLE}
    if immutable_before != immutable_after:
        raise api.SafetyError("immutable_entry_field", "finalize cannot change task identity, date, result or topics")
    if desired["status"] == "completed" and not desired["validation"]:
        raise api.SafetyError("validation_required", "completed finalization requires validation evidence")
    unchanged = desired == record.entry
    # After an uncertain successful write, retrying the same desired record is a no-op.
    if unchanged and not dry_run:
        return {"status": "ALREADY_FINALIZED", "path": log.path_text, "task_id": task_id,
                "entry_sha256": api.canonical_plan_hash(desired)}
    manifest = read_regular_bytes(target_without_symlinks(config.root, "project-controls.json"), "manifest")
    plan = {"operation": "finalize", "schema": 1, "path": log.path_text,
            "file_before": api.snapshot_public(log.snapshot),
            "manifest_sha256": hashlib.sha256(manifest).hexdigest(),
            "before": record.entry, "after": desired}
    plan_hash = api.canonical_plan_hash(plan)
    if dry_run:
        return {"status": "PREVIEW", "plan_hash": plan_hash, "plan": plan}
    if approve_plan != plan_hash:
        raise api.SafetyError("plan_mismatch", "finalize requires the matching current preview hash")
    text = log.text[:record.start] + api.render_entry(desired) + log.text[record.end:]
    # Verify formatting and all invariants before staging the replacement.
    parsed = api.parse_log(log.path, log.path_text, api.snapshot_after_write(log.snapshot, text), config.topics)
    if parsed.findings:
        raise api.EntryValidationError(list(parsed.findings))
    replace_record(api, config, log, text)
    return {"status": "FINALIZED", "path": log.path_text, "task_id": task_id,
            "entry_sha256": api.canonical_plan_hash(desired)}
