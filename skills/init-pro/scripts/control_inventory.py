"""Repository-owned inventory with manifest ownership and bounded discovery."""
from __future__ import annotations

import os
from pathlib import Path
import stat
import subprocess

from control_policy import finding, matches
from project_controls_common import (ControlError, canonical_relative, normalize_manifest_schema,
    parse_json_object, read_utf8_regular, target_without_symlinks)

SKIP = {".git", ".hg", ".svn", ".tox", ".venv", "__pycache__", "build", "dist", "node_modules", "vendor",
        ".pytest_cache", ".mypy_cache", ".ruff_cache", ".test-results", "coverage", "logs"}
SECRET_DIRS = {".secrets", "credentials", "private", "secrets", "vault"}
SECRET_FILES = {".env", ".npmrc", ".pypirc", "credentials.json", "credentials.yaml", "credentials.yml", "secrets.json", "secrets.yaml", "secrets.yml"}
MAX_FILES = 100000


def secret_path(path):
    parts = Path(path).parts
    name = parts[-1].casefold()
    return bool({p.casefold() for p in parts[:-1]} & SECRET_DIRS) or name in SECRET_FILES or name.startswith(".env.") or name.endswith((".key", ".pem", ".p12", ".pfx"))


def safe_target(root, relative):
    if secret_path(relative):
        raise ControlError("scan.secret_path", "control input points into an excluded secret path")
    return target_without_symlinks(root, relative, "control path")


def load_manifest(root):
    try:
        path = target_without_symlinks(root, "project-controls.json")
        raw = parse_json_object(read_utf8_regular(path, "manifest"), "manifest")
        return normalize_manifest_schema(raw), []
    except ControlError as exc:
        if exc.code == "missing_path":
            return None, []
        return None, [finding("manifest.unusable", "warning", "Existing manifest could not establish ownership", detail_code=exc.code)]


def git(root, *args):
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)
    except OSError:
        return None


def discover(root):
    probe = git(root, "rev-parse", "--is-inside-work-tree")
    if probe is not None and probe.returncode == 0 and probe.stdout.strip() == b"true":
        result = git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", ".")
        if result is None or result.returncode:
            raise ControlError("scan.git_failed", "Git repository inventory failed")
        paths = set(os.fsdecode(x) for x in result.stdout.split(b"\0") if x)
        if len(paths) > MAX_FILES:
            raise ControlError("scan.limit", "repository inventory exceeds 100000 files")
        return sorted(paths), "git"
    if any((p / ".git").exists() for p in (root, *root.parents)):
        raise ControlError("scan.git_failed", "Git repository inventory is unavailable")
    found = []
    for directory, names, files in os.walk(root, followlinks=False):
        names[:] = sorted(n for n in names if n.casefold() not in SKIP | SECRET_DIRS and not (Path(directory) / n).is_symlink())
        for name in files:
            found.append((Path(directory) / name).relative_to(root).as_posix())
            if len(found) > MAX_FILES:
                raise ControlError("scan.limit", "repository inventory exceeds 100000 files")
    return sorted(found), "filesystem"


def inventory(root, manifest=None, policy=None, include_history=False):
    policy = policy or {}
    scan = policy.get("scan", {})
    topics = (manifest or {}).get("topics", {})
    paths, mode = discover(root)
    paths = set(paths)
    # Mapped sources are explicit inputs even when Git ignores them.
    for entry in topics.values():
        relative = entry["path"]
        paths.add(relative)
        if entry["kind"] == "directory":
            target = safe_target(root, relative)
            if target.is_dir():
                for directory, names, files in os.walk(target, followlinks=False):
                    names[:] = sorted(n for n in names if n.casefold() not in SKIP | SECRET_DIRS and not (Path(directory) / n).is_symlink())
                    paths.update((Path(directory) / n).relative_to(root).as_posix() for n in files)
                    if len(paths) > MAX_FILES:
                        raise ControlError("scan.limit", "mapped inventory exceeds 100000 files")
    result = []
    history = scan.get("history_globs", ["archive/**", "archives/**"])
    archive = (manifest or {}).get("worklog", {}).get("archive_dir")
    for relative in sorted(paths):
        canonical_relative(relative, "inventory path")
        owners = sorted(name for name, e in topics.items() if relative == e["path"] or (e["kind"] == "directory" and relative.startswith(e["path"] + "/")))
        if secret_path(relative) or ({p.casefold() for p in Path(relative).parts} & SKIP):
            continue
        if not owners and matches(relative, scan.get("exclude_globs", [])):
            continue
        historical = not owners and (matches(relative, history) or (archive and relative.startswith(archive + "/")))
        if historical and not include_history:
            continue
        # Keep leaf symlinks visible as signals, but never inspect their contents.
        try:
            target_without_symlinks(root, str(Path(relative).parent), "inventory parent") if "/" in relative else None
            metadata = (root / relative).lstat()
        except FileNotFoundError:
            continue
        except ControlError:
            continue
        kind = "file" if stat.S_ISREG(metadata.st_mode) else "symlink" if stat.S_ISLNK(metadata.st_mode) else "directory" if stat.S_ISDIR(metadata.st_mode) else None
        if kind is None or (kind == "directory" and not owners):
            continue
        result.append({"path": relative, "kind": kind, "owners": owners, "historical": bool(historical), "bytes": metadata.st_size if kind == "file" else 0})
    return result, mode
