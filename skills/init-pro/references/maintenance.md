# v0.4 maintenance interfaces

## Read-only commands and compatibility

All new commands live in `scripts/controlctl.py`, use Python's standard library and accept `--project-root` and `--format json|markdown`. They do not write reports, configuration or logs. JSON reports have report `schema: 1`, `tool_version`, `command`, `scope`, `status` and stable-coded `findings`. This report schema is independent from manifest schema 3 and policy schema 1.

- `audit [--include-history] [--max-commits 200] [--policy FILE]`: inventory mapped authorities and other candidates. Directory members inherit declared ownership, not additional competing authority. Invalid manifests produce a diagnostic and candidate discovery continues. The legacy audit CLI benefits from the same inventory repair and accepts `--include-history`.
- `check [--policy FILE] [--base REF [--head REF]] [--require-review] [--review-json FILE]`: check current manifest, full compact WORKLOG namespace and configured rules. Worklog validation runs once through the shared validator.
- `context [--topic NAME ...] [--base REF [--head REF]] [--policy FILE]`: list deduplicated instructions plus selected/affected authorities. Directories resolve to README or their configured entrypoint, with a warning if absent. No recursive body expansion. Policy can add always-read candidates; repository instructions still take precedence.

Legacy schema 3, compact log fields and validator/scaffold/worklog command interfaces remain accepted. The old validator's `--base` convention is preserved. New receipt-based gating is opt-in through `controlctl check --require-review`.

Status/exit codes: `STRUCTURAL_PASS`/0, `FAIL`/1, `ERROR`/2 for invalid input or unsafe paths, `REVIEW_REQUIRED`/3 for outstanding explicitly required review. Warnings do not change the exit code. Structural errors take precedence over review findings. Semantic review remains an Agent responsibility.

Candidate inventory excludes ignored files, secrets, common generated/cache directories and symlink traversal. Already tracked files remain candidates even if subsequently ignored. Explicitly mapped sources are checked despite candidate exclusion rules. Non-Git discovery has a 100,000-file bound; Git inventory errors do not silently switch a known Git project to filesystem discovery. Default historical patterns are `archive/**`, `archives/**`, plus the mapped compact archive. Historical bodies are read only with `--include-history`; WORKLOG structural validation necessarily checks its compact archives independently.

## Optional policy

Supply an explicit UTF-8 JSON file with `--policy FILE` (or `-` for stdin). No file is automatically discovered or created. Unknown fields and invalid values fail with exit 2. Paths and globs are safe repository-relative POSIX strings. Glob matching is case-sensitive, follows Python fnmatch semantics (including `/`), and leading `**/` also matches the root.

```json
{
  "schema": 1,
  "scan": {
    "exclude_globs": ["runtime/**", "generated/**"],
    "history_globs": ["archive/**", "historical/**"]
  },
  "budgets": [
    {"glob": "PLAN.md", "max_bytes": 16000, "warn_ratio": 0.8},
    {"glob": "docs/contracts/**/*.md", "max_bytes": 32000}
  ],
  "indexes": [
    {
      "path": "docs/decisions/README.md",
      "members": ["docs/decisions/records/*.md"],
      "id_pattern": "^### (DEC-[0-9]+)\\b"
    }
  ],
  "context": {
    "always": ["PLAN.md"],
    "entrypoints": {"docs/contracts": "docs/contracts/INDEX.md"}
  }
}
```

These numbers are examples, not default project limits. `scan`, `budgets`, `indexes` and `context` are optional. A policy never overrides manifest ownership. Without budgets, `check` reports mapped byte totals without introducing limits. Budget rules apply independently to matching files; exactly the limit passes, exceeding it fails, and reaching `warn_ratio` (default 0.8) warns. Unmatched rules warn. Reports include remaining bytes and a splitting suggestion; no document is moved.

Index rules check local inline/reference Markdown links, local anchors, coverage of matched members, duplicate member anchors and optional ID uniqueness. Fenced examples are ignored. `id_pattern` applies to each member's non-fenced text in multiline mode; the first capture group is the ID, or the complete match when there is no capture group. Include each ID once in a heading rather than matching every mention. External links are not fetched. Paths may use `../` within the repository; escapes, absolute local links and symlinks are rejected. Markdown heading slugs and HTML `id`/anchor `name` attributes are supported. No domain-specific decision numbering is assumed.

## Diff scope and review receipt

`--base` resolves an exact commit. Without `--head`, the reviewed target is WORKTREE, combining staged and unstaged changes plus non-ignored untracked files. With `--head`, the diff, manifest mapping and authority fingerprints use that exact commit and ignore later working code edits. **Structural/policy checks still inspect the current workspace**, explicitly marked `scope.structure=WORKTREE`; this is not a claim to have validated a different checkout. For an all-at-one-revision CI check, run from that revision's checkout.

Each affected topic exposes `files`, `authority`, `authority_changed` and `fingerprint`. Changes to watched code or the authority itself select a topic. Fingerprints bind the resolved range, topic mapping, changed file identities and relevant authority contents. Binary files and deletions are represented by content/object identities; symlink traversal is disallowed. Review receipts themselves are not a new source of authority.

```json
{
  "schema": 1,
  "reviews": [
    {
      "topic": "interface",
      "fingerprint": "COPY_CURRENT_FINGERPRINT_FROM_CHECK",
      "disposition": "reviewed_no_change",
      "reason": "Reviewed error handling; public responses and compatibility are unchanged."
    }
  ]
}
```

Use `updated` only when the authority changed, or `reviewed_no_change` when review finds no contract update necessary. Every affected topic needs an entry when `--require-review` is enabled. Reasons must be nonempty. Duplicate/unknown topics or malformed receipts fail; stale fingerprints cannot satisfy review. A modified document without a receipt also cannot satisfy the new gate. With no required-review flag, pending/stale evidence is advisory. The tool does not certify the truth of the reason or infer human approval.

Pass a receipt with `--review-json FILE` or `-`. Policy and receipt cannot both consume stdin. Receipt files are caller-owned inputs, not automatically generated project records. Keep credentials and private information out of reasons.

## WORKLOG terminal evidence

```bash
python3 "$INIT_PRO_HOME/scripts/worklogctl.py" show \
  --project-root . --task-id TASK_ID
python3 "$INIT_PRO_HOME/scripts/worklogctl.py" finalize \
  --project-root . --task-id TASK_ID --entry-json final-entry.json --dry-run
python3 "$INIT_PRO_HOME/scripts/worklogctl.py" finalize \
  --project-root . --task-id TASK_ID --entry-json final-entry.json \
  --approve-plan REVIEWED_PLAN_HASH
```

`show` returns the selected full entry and its canonical SHA-256. `final-entry.json` supplies a complete entry copied from `show`, modifying only `status`, `validation`, `unresolved`, `commit`, `pr`. Completed finalization requires nonempty validation evidence. Identity, date, result and topics must remain identical, including optional-date presence. Preview shows before/after entries, file digest/mode and a plan hash bound to the manifest and target file. Do not put internal test artifacts or private paths in log evidence.

Activity or monthly archive placement does not change. A POSIX-exclusive apply lock protects the single-file atomic replacement; preview/show use a shared read lock. No rotation, other-record rewrite, sidecar journal, or schema migration occurs. If a preview becomes stale, preview again. Exact desired content already present returns `ALREADY_FINALIZED`, allowing safe retry after an uncertain successful rename. A missing/unreadable/invalid log or recoverable duplicate is rejected without repair; use the existing authorized append/rotate recovery separately.

If interrupted before rename, the old file remains; after rename, the complete new file remains. A failure after publication/fsync may leave the desired record already installed: inspect with `show`, then retry the same desired entry. Existing recognized temporary-file names may remain after hard process termination; they do not become compact entries. Never manually delete an unverified artifact to force validation through.

Write `partial` when the task still needs its final verification. After that verification, finalize the same record, then validate WORKLOG and diff. Do not describe an earlier code gate as proof for later code changes. Evidence-only updates do not require repeating unrelated business suites.

## Portable CI and maintainer validation

Pin a reviewed skill archive version and verify its SHA-256 with the existing artifact mechanism. Unpack it into a job-local directory, then invoke its scripts directly:

```bash
python3 "$INIT_PRO_HOME/scripts/controlctl.py" --version
python3 "$INIT_PRO_HOME/scripts/controlctl.py" check --project-root . --format json
# Only when the project explicitly adopts policy/review:
python3 "$INIT_PRO_HOME/scripts/controlctl.py" check --project-root . \
  --policy controls-policy.json --base "$BASE_REVISION" \
  --require-review --review-json review.json
```

No home-directory installation, network dependency, LLM service or generated CI workflow is required. Integrate with the project's existing gate; do not add a second full application test suite.

Maintainers run the existing init-pro regression suite plus maintenance tests, validate source/package synchronization, then unpack the built archive into an isolated environment and exercise the new entrypoint. Tests, temporary policies, receipts and evaluation reports stay outside the skill package. The package version is v0.4.0 while manifest schema stays 3.
