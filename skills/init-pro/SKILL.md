---
name: init-pro
description: Initialize, adopt, audit, or maintain durable repository collaboration controls when topic ownership, context routing, phase drift, review evidence, document growth, or compact worklog completion need attention. Ordinary coding tasks with no control-plane question need only the repository's existing rules.
---

# Init Pro

Map durable repository topics to their real sources of truth, then keep that mapping useful across tasks. Reuse existing controls. Do not generate business code, a fixed document suite, or application configuration. Feature planning tools such as Spec Kit/OpenSpec remain responsible for individual features.

## Choose the task mode

| Mode | Workflow |
|---|---|
| Initialize | `inspect → audit → mapping review → dry-run → approved apply → structural validation → semantic review`, using a domain-hydrated proposal. |
| Adopt | Follow the initialization workflow, preserving existing authorities as `managed=false`; import non-compact history separately only when required. |
| Read-only audit | Inspect applicable AGENTS and status → run `controlctl.py audit` and `check` → inspect only evidence relevant to the findings. Do not scaffold, log, or rewrite documents. |
| Incremental maintenance | Inspect the task diff and mapped topics → select context → check applicable policies/review evidence → make the requested minimal change → validate and finish one worklog entry if warranted. |

A valid existing manifest normally calls for audit or maintenance. Never run adoption merely to answer a status or review question. Respect task scope and existing authorization; an already authorized change does not require another conversational approval solely because a tool uses a preview hash.

## Shared boundaries

- Keep one authority per topic. `instructions` and `context` may share AGENTS; other authorities stay distinct. Use indexed directories and scoped AGENTS where they reduce actual reading costs.
- Read only task-relevant references. Context output is a candidate list, not permission to bypass repository rules or expand every directory.
- Current semantics belong in contracts; current phase in its authority; accepted reasons and supersession in decisions. Distinguish `core | compatibility | disabled | planned` capabilities and implementation, verification, and deployment evidence.
- A structural pass is not semantic approval. Review phase consistency, superseded decisions, enabled capabilities and completion evidence yourself; cite files/commits and label inference. Do not add an LLM required CI check.
- Audit discovers Git-owned files plus non-ignored new files. Mapped sources remain explicit inputs; historical content is opt-in. Secrets, symlink traversal and unsafe paths remain excluded.
- Preserve schema 3 and existing WORKLOG records. New policy is explicit and separate from topic ownership. Do not manufacture project thresholds, empty policy files, receipts, or persistent reports.

## Commands

```bash
INIT_PRO_HOME="${CODEX_HOME:-$HOME/.codex}/skills/init-pro"
python3 "$INIT_PRO_HOME/scripts/controlctl.py" --version
python3 "$INIT_PRO_HOME/scripts/controlctl.py" audit --project-root . --format markdown
python3 "$INIT_PRO_HOME/scripts/controlctl.py" check --project-root . --format markdown
python3 "$INIT_PRO_HOME/scripts/controlctl.py" context --project-root . --topic interface
```

`controlctl` is read-only and writes stdout. With `check --base REF`, document changes produce review candidates, not proof of review. `--require-review` explicitly enables the review gate; `--review-json` supplies scope-bound evidence. Optional `--policy` enables byte budgets, index checks and context selection. Empty watch coverage and near-budget findings are warnings.

Read [maintenance.md](references/maintenance.md) for policy/receipt schemas, exact diff scope, exit codes, WORKLOG finalization and portable CI invocation. Read [practical-manual.md](references/practical-manual.md) only for initialization/adoption, approved scaffold, legacy import or maintainer packaging. Read [control-file-patterns.md](references/control-file-patterns.md) when resolving authority or semantic conflicts.

## Initialization and adoption safety

Use `audit_project_controls.py` and `scaffold_project_controls.py --dry-run`. Review target existence, type, content, mode and `plan_hash` before `--approve-plan HASH`. Changed targets require a fresh preview. Existing authorities remain byte-for-byte intact; never use `--force`. A missing managed file must have final domain content in the proposal.

`minimal` requires instructions and phase. `backend`, `cli` and `library` also require interface, architecture and decisions. Map capabilities only when a real machine-readable source is consumed by code or tests. Context defaults to instructions.

Import non-compact legacy WORKLOG through the separately previewed archive-only `import-legacy` transaction. Raw history remains outside the compact archive namespace. Run structural and worklog validation, then semantic review.

## Compact WORKLOG completion

Log persistent repository changes, important decisions or unresolved implementation risks. Read-only reviews, status checks and no-ops do not produce records. The root Agent owns at most one record per user task; helpers contribute evidence to it.

If the final gate is pending when recording the task, use `partial`. After verification, use `show` and previewed `finalize` to update only status, validation, unresolved items and commit/PR references. Task ID, date, result and topics are immutable. Then recheck log structure and diff; evidence-only finalization does not require rerunning unrelated business tests or justify claiming a different code revision passed.

Preserve idempotent append, the 20-entry maximum, monthly rotation, POSIX locking and interruption safety. Finalization changes a single existing file and never rotates records. Validation and previews are always read-only; no general historical rewrite operation is provided.
