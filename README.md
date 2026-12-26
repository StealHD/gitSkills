# gitSkills

Reusable Codex skills published for installation and reuse.

## Repository Layout

Each skill lives in its own directory under `skills/`. The repository root is reserved for release-control files, CI, and shared packaging scripts.

```text
.
+-- README.md
+-- skills.toml
+-- scripts/
|   +-- skillctl
+-- .github/
|   +-- workflows/
+-- skills/
    +-- book-skill/
    +-- codex-daily-report/
    +-- dbc-skill/
    +-- init-pro/
    +-- notion-task-manager/
    +-- tmdb-movie-discovery/
```

Do not put generated reports, local configs, webhook URLs, tokens, or user-specific IDs in skill source directories.

## Available Skills

### book-skill

`book-skill` finds ebooks on Anna’s Archive, compares editions and formats, resolves visible download links, and downloads selected files through supported browser tools when requested.

It preserves a four-column search table, handles supported verification through the normal UI within bounded time, and verifies completed files before delivery. A compatible agent, model, browser tools, and working network are required; installing the skill alone does not provide them.

- [Chinese quick-start guide](docs/book-skill-guide.md)
- [Online guide](https://doc.senmora.top:38483/docs/book-skill/)
- [v0.2.5 release](https://github.com/StealHD/gitSkills/releases/tag/book-skill/v0.2.5)

```text
Use $skill-installer to install https://github.com/StealHD/gitSkills/tree/main/skills/book-skill
```

### codex-daily-report

`codex-daily-report` generates concise Chinese daily, weekly, and monthly work reports from local Codex sessions.

It supports:

- China workday gating and automation schedule decisions.
- Daily reports on China workdays.
- Weekly reports on Sunday.
- Monthly reports on the last China workday.
- Dependency-ordered daily -> weekly/monthly generation.
- Monthly Markdown report records.
- WeCom bot sending through runtime configuration.

Skill path:

```text
skills/codex-daily-report/
```

### dbc-skill

`dbc-skill` helps Codex run database inspection workflows through a configured DBC FastAPI backend.

It supports:

- Runtime database inspection through the backend API.
- Instance discovery and PMM1/PMM3 source disambiguation.
- MySQL, PostgreSQL, MongoDB, and Oracle AWR inspection surfaces.
- Batch inspection status polling and report retrieval.
- Business-tag grouped full-scope summaries and actionable risk output.
- Actionable-high HTML report helpers with slow SQL context and inspection-window metadata.
- Local backend target configuration through `config/api-targets.local.json`.

Skill path:

```text
skills/dbc-skill/
```

### init-pro

`init-pro` helps teams set up and maintain repository instructions, project documents, and a compact work log.

It supports:

- Read-only audits, structural checks, and document selection by topic or Git diff with `controlctl.py`.
- Optional document size limits, index checks, and review records tied to the changes under review.
- Mapping-reviewed, hash-approved, no-clobber schema-v3 control scaffolds.
- Compact WORKLOG rotation, previewed updates to a single task's final status and evidence, and explicit legacy archiving.
- Source-of-truth, path-identity, context-read, interface, architecture, and decision controls.

[v0.4.0 release](https://github.com/StealHD/gitSkills/releases/tag/init-pro/v0.4.0) · [Maintenance guide](skills/init-pro/references/maintenance.md)

Skill path:

```text
skills/init-pro/
```

### notion-task-manager

`notion-task-manager` helps Codex use a Notion database as a personal task tracker.

It supports:

- Recording follow-up tasks into Notion.
- One Notion database per year.
- Month views filtered by creation time.
- Standard task views.
- Unfinished task summaries.
- Deadline reminders.
- Local configuration so public skill files never contain private Notion URLs or IDs.

Skill path:

```text
skills/notion-task-manager/
```

### tmdb-movie-discovery

`tmdb-movie-discovery` retrieves ranked movie lists and constrained read-only movie data from TMDB.

It supports:

- China-market and Simplified-Chinese results by default.
- High-rating and vote-count prioritization for popular and now-playing lists.
- Popularity-first upcoming releases with clear fallback labels.
- Standard movie metadata, poster links, and TMDB links without storing credentials.
- Safe title search, details, cast and crew, regional theatrical dates, watch providers, related films, discovery filters, and trending movies.
- Cinema-ready actor and regional historical/recent hit cards with trailers, casts, release details, and provider availability.

Skill path:

```text
skills/tmdb-movie-discovery/
```

OpenClaw users can install the same AgentSkills-compatible folder with:

```text
openclaw skills install /absolute/path/to/skills/tmdb-movie-discovery --as tmdb-movie-discovery
```

## Install

Install a single skill from its directory path:

```text
Use $skill-installer to install https://github.com/StealHD/gitSkills/tree/main/skills/codex-daily-report
```

```text
Use $skill-installer to install https://github.com/StealHD/gitSkills/tree/main/skills/dbc-skill
```

```text
Use $skill-installer to install https://github.com/StealHD/gitSkills/tree/main/skills/init-pro
```

```text
Use $skill-installer to install https://github.com/StealHD/gitSkills/tree/main/skills/notion-task-manager
```

```text
Use $skill-installer to install https://github.com/StealHD/gitSkills/tree/main/skills/tmdb-movie-discovery
```

Or install manually by copying one skill folder into your Codex skills directory:

```text
~/.codex/skills/codex-daily-report
~/.codex/skills/dbc-skill
~/.codex/skills/init-pro
~/.codex/skills/notion-task-manager
~/.codex/skills/tmdb-movie-discovery
```

## First Use

Read each skill's setup reference before enabling automation:

```text
skills/codex-daily-report/references/initial-setup.md
skills/dbc-skill/config/api-targets.example.json
skills/init-pro/references/
skills/notion-task-manager/references/notion-config.example.yaml
skills/tmdb-movie-discovery/references/tmdb-api.md
```

Keep local runtime configuration outside public source files.

## Release

Use `scripts/skillctl` for release-control actions:

```bash
python3 scripts/skillctl list
python3 scripts/skillctl check-sync codex-daily-report
python3 scripts/skillctl validate codex-daily-report
python3 scripts/skillctl pack codex-daily-report
python3 scripts/skillctl release codex-daily-report --dry-run
```

Before publishing a skill, sync the deployed maintenance copy from `~/.codex/skills/<skill>` into `skills/<skill>`, excluding local/private files such as `*.local.*`, then run `check-sync`. `scripts/skillctl release <skill>` also enforces this check.

Skill releases use namespaced tags:

```text
codex-daily-report/v0.1.0
codex-daily-report/v0.1.1
dbc-skill/v0.1.0
dbc-skill/v0.1.1
dbc-skill/v0.1.2
init-pro/v0.1.0
init-pro/v0.3.1
init-pro/v0.4.0
notion-task-manager/v0.1.0
notion-task-manager/v0.1.1
```

Pushing a tag matching `*/v*` runs the GitHub release workflow and uploads the packaged skill archive.
