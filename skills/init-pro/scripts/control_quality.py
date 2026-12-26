"""Opt-in byte budgets, local Markdown index checks and context inventory."""
from __future__ import annotations

from collections import Counter
from html.parser import HTMLParser
from pathlib import PurePosixPath
import posixpath
import re
from urllib.parse import unquote, urlsplit

from control_inventory import safe_target
from control_policy import finding, matches
from project_controls_common import ControlError, read_utf8_regular


class Anchors(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = []

    def handle_starttag(self, tag, attrs):
        self.values.extend(v for k, v in attrs if v and (k == "id" or (tag == "a" and k == "name")))


def prose(text):
    lines, fence = [], None
    for line in text.splitlines():
        marker = re.match(r"^\s{0,3}(`{3,}|~{3,})", line)
        if marker:
            run = marker[1]
            if fence is None:
                fence = run
            elif run[0] == fence[0] and len(run) >= len(fence):
                fence = None
            continue
        if fence is None:
            lines.append(line)
    return "\n".join(lines)


def anchors(text):
    text = prose(text)
    parser = Anchors()
    parser.feed(text)
    found, seen = list(parser.values), Counter()
    for title in re.findall(r"^ {0,3}#{1,6}\s+(.+?)\s*#*\s*$", text, re.M):
        title = re.sub(r"<[^>]*>", "", title).lower()
        slug = re.sub(r"[^\w\-\s]", "", title).replace(" ", "-")
        value = slug if not seen[slug] else f"{slug}-{seen[slug]}"
        seen[slug] += 1
        found.append(value)
    return found


def links(text):
    text = prose(text)
    inline = re.findall(r"(?<!!)\[[^\]]*\]\(\s*(<[^>]*>|[^\s)]+)(?:\s+[^)]*)?\)", text)
    definitions = dict((k.casefold(), v.strip("<>")) for k, v in re.findall(r"^\s*\[([^\]]+)\]:\s*(<[^>]*>|\S+)", text, re.M))
    for label, ref in re.findall(r"(?<!!)\[([^\]]+)\]\[([^\]]*)\]", text):
        if (ref or label).casefold() in definitions:
            inline.append(definitions[(ref or label).casefold()])
    return [value.strip("<>") for value in inline]


def budgets(root, items, policy):
    rows, findings = [], []
    for rule in policy.get("budgets", []):
        selected = [i for i in items if i["kind"] == "file" and matches(i["path"], [rule["glob"]])]
        if not selected:
            findings.append(finding("budget.unmatched", "warning", "Budget glob matched no files", glob=rule["glob"]))
        for item in selected:
            size, limit = item["bytes"], rule["max_bytes"]
            rows.append({"path": item["path"], "glob": rule["glob"], "bytes": size, "max_bytes": limit, "remaining_bytes": limit - size})
            if size > limit:
                findings.append(finding("budget.exceeded", "error", "Configured byte budget exceeded", path=item["path"]))
            elif size >= limit * rule.get("warn_ratio", .8):
                findings.append(finding("budget.near_limit", "warning", "Consider splitting this source behind a short index", path=item["path"]))
    return rows, findings


def check_indexes(root, items, policy):
    findings = []
    files = {i["path"] for i in items if i["kind"] == "file"}
    for rule in policy.get("indexes", []):
        index = rule["path"]
        try:
            text = read_utf8_regular(safe_target(root, index), "index")
        except ControlError as exc:
            if exc.code == "missing_path":
                findings.append(finding("index.missing", "error", "Configured index is missing", path=index))
                continue
            raise
        members = sorted(p for p in files if p != index and matches(p, rule["members"]))
        covered, identifiers = set(), Counter()
        for member in members:
            body = read_utf8_regular(safe_target(root, member), "index member")
            counts = Counter(anchors(body))
            if any(n > 1 for n in counts.values()):
                findings.append(finding("index.duplicate_anchor", "error", "Duplicate anchor in member", path=member))
            if "id_pattern" in rule:
                identifiers.update(m.group(0) if not m.lastindex else m.group(1) for m in re.finditer(rule["id_pattern"], prose(body), re.M))
        if any(n > 1 for n in identifiers.values()):
            findings.append(finding("index.duplicate_id", "error", "Member IDs are not unique", path=index))
        for link in links(text):
            parsed = urlsplit(link)
            if parsed.scheme or parsed.netloc:
                continue
            destination = unquote(parsed.path)
            if destination.startswith("/"):
                findings.append(finding("index.unsafe_link", "error", "Local index link must be repository-relative", path=index))
                continue
            relative = posixpath.normpath(posixpath.join(str(PurePosixPath(index).parent), destination)) if destination else index
            target = safe_target(root, relative)
            if not target.is_file():
                findings.append(finding("index.missing_target", "error", "Local link target is missing", path=index, target=relative))
                continue
            covered.add(relative)
            if parsed.fragment:
                if unquote(parsed.fragment) not in anchors(read_utf8_regular(target, "link target")):
                    findings.append(finding("index.missing_anchor", "error", "Local link anchor is missing", path=index, target=relative))
        for member in sorted(set(members) - covered):
            findings.append(finding("index.uncovered_member", "error", "Member is absent from its index", path=index, target=member))
    return findings


def context(root, manifest, selected, policy):
    topics = manifest["topics"]
    unknown = set(selected) - topics.keys()
    if unknown:
        raise ControlError("context.unknown_topic", "Requested context topic is not mapped")
    reasons, findings = {}, []
    def add(path, reason):
        reasons.setdefault(path, set()).add(reason)
    for path in policy.get("context", {}).get("always", []):
        add(path, "policy.always")
    for name in sorted(set(selected) | {"instructions"}):
        entry = topics[name]
        path = entry["path"]
        if entry["kind"] == "directory":
            path = policy.get("context", {}).get("entrypoints", {}).get(path, path + "/README.md")
            if not safe_target(root, path).is_file():
                findings.append(finding("context.index_missing", "warning", "Declare a context entrypoint; directory was not expanded", path=entry["path"], topic=name))
                continue
        add(path, "topic:" + name)
    rows = []
    for path in sorted(reasons):
        target = safe_target(root, path)
        if not target.is_file():
            findings.append(finding("context.missing", "error", "Requested reading source is missing", path=path))
            continue
        rows.append({"path": path, "bytes": target.stat().st_size, "reasons": sorted(reasons[path])})
    return {"files": rows, "total_bytes": sum(r["bytes"] for r in rows)}, findings
