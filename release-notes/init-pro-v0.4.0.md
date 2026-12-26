# init-pro v0.4.0

Existing projects can use the new maintenance commands with their schema 3 manifest and compact WORKLOG. No migration is required.

- Run `controlctl.py audit` to see which project documents cover each topic. Add `--include-history` to include historical documents.
- Use `controlctl.py context` with `--topic` or `--base` to list relevant documents without reading every file in a directory.
- Run `controlctl.py check` to validate the manifest and work log. Document size limits, index checks, and required review evidence are opt-in. A structural pass still leaves the content review to you.
- Inspect an existing task with `worklogctl.py show` and preview its final status and evidence with `finalize --dry-run`. Applying the reviewed plan updates that record in place.

Download either archive and extract the `init-pro/` directory into your skills directory. To upgrade, replace the previous skill directory while keeping your project's own files in place.

From the extracted `init-pro/` directory, run `python3 scripts/controlctl.py --version` to check the installation. It should print `init-pro 0.4.0`.

[Maintenance guide](https://github.com/StealHD/gitSkills/blob/init-pro/v0.4.0/skills/init-pro/references/maintenance.md)
