from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SKILL = Path(os.environ.get('INIT_PRO_SKILL_ROOT', ROOT / 'skills/init-pro'))
CTL = SKILL / 'scripts/controlctl.py'
LOG = SKILL / 'scripts/worklogctl.py'


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='init-pro-maintenance-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve() / 'project'
        self.root.mkdir()
        self.manifest = {'init_pro': {'schema': 3, 'project_id': 'fixture', 'profile': 'minimal'},
            'topics': {'instructions': {'path': 'AGENTS.md', 'kind': 'file', 'managed': False, 'watch': []},
                'phase': {'path': 'PLAN.md', 'kind': 'file', 'managed': False, 'watch': []},
                'interface': {'path': 'docs/api', 'kind': 'directory', 'managed': False, 'watch': ['src/api/**']},
                'ui': {'path': 'docs/ui', 'kind': 'directory', 'managed': False, 'watch': ['frontend/**']}},
            'worklog': {'mode': 'compact', 'path': 'WORKLOG.md', 'archive_dir': 'archive/worklog', 'max_active_entries': 20}}
        self.write('project-controls.json', self.manifest)
        self.write('AGENTS.md', '# Instructions\nproject-controls.json PLAN.md docs/api docs/ui\n')
        self.write('PLAN.md', '# Current phase\n')
        self.write('docs/api/README.md', '# API\n\n[First](one.md#first)\n')
        self.write('docs/api/one.md', '# First\n')
        self.write('docs/ui/README.md', '# UI\n')
        self.write('src/api/example.py', 'value = 1\n')
        self.write('WORKLOG.md', '# WORKLOG\n\n<!-- init-pro:compact-worklog schema=1 -->\n\nEntries are maintained by `worklogctl.py`; read-only and no-op tasks are not logged.\n')

    def write(self, path, content):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(content) if isinstance(content, dict) else content)
        return target

    def run_tool(self, script, *args):
        return subprocess.run([sys.executable, str(script), *args], cwd=ROOT, text=True, capture_output=True,
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})

    def ctl(self, command='check', *args):
        result = self.run_tool(CTL, command, '--project-root', str(self.root), *args)
        self.assertNotIn('Traceback', result.stderr)
        return result, json.loads(result.stdout)

    def git(self, *args):
        result = subprocess.run(['git', '-C', str(self.root), *args], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def init_git(self):
        self.git('init', '-q')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.test')
        self.git('config', 'commit.gpgsign', 'false')
        self.git('config', 'core.hooksPath', '/dev/null')
        return self.commit()

    def commit(self):
        self.git('add', '.')
        self.git('commit', '-qm', 'fixture')
        return self.git('rev-parse', 'HEAD')

    def policy(self, **parts):
        path = Path(self.temp.name) / 'policy.json'
        path.write_text(json.dumps({'schema': 1, **parts}))
        return str(path)

    def codes(self, report):
        return {f['code'] for f in report['findings']}

    def test_legacy_schema_passes_and_exposes_empty_watch(self):
        result, report = self.ctl()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(report['tool_version'], '0.4.0')
        self.assertIn('watch.unconfigured', self.codes(report))
        self.assertEqual(report['budgets'], [])

    def test_git_inventory_honors_ignored_but_keeps_tracked(self):
        self.write('tracked/README.md', '# tracked\n')
        self.init_git()
        self.write('.gitignore', 'ignored/\ntracked/\n')
        self.write('ignored/README.md', '# ignored\n')
        self.write('new/README.md', '# new\n')
        result, report = self.ctl('audit')
        paths = {c['path'] for c in report['audit']['candidates']}
        self.assertEqual(result.returncode, 0)
        self.assertIn('tracked/README.md', paths)
        self.assertIn('new/README.md', paths)
        self.assertNotIn('ignored/README.md', paths)

    def test_directory_members_and_custom_topics_are_owned(self):
        _, report = self.ctl('audit')
        items = {i['path']: i for i in report['audit']['candidates']}
        self.assertIn('interface', items['docs/api/one.md']['topics'])
        self.assertIn('ui', items['docs/ui/README.md']['topics'])
        self.assertIn('mapped-authority', items['docs/api']['signals'])

    def test_history_is_opt_in_and_does_not_create_shadows(self):
        self.write('archive/old/API_CONTRACT.md', '# Old API\n')
        _, report = self.ctl('audit')
        self.assertNotIn('archive/old/API_CONTRACT.md', {i['path'] for i in report['audit']['candidates']})
        _, report = self.ctl('audit', '--include-history')
        old = next(i for i in report['audit']['candidates'] if i['path'].startswith('archive/'))
        self.assertIn('historical', old['signals'])
        self.assertFalse(any('archive/old/API_CONTRACT.md' in s['paths'] for s in report['audit']['shadow_signals']))

    def test_invalid_manifest_is_audit_warning_but_check_failure(self):
        self.write('project-controls.json', {'init_pro': {'schema': 3}})
        result, report = self.ctl('audit')
        self.assertEqual(result.returncode, 0)
        self.assertIn('manifest.unusable', self.codes(report))
        result, _ = self.ctl()
        self.assertEqual(result.returncode, 1)

    def test_mapped_sources_cannot_be_hidden_by_scan_exclusion(self):
        (self.root / 'PLAN.md').unlink()
        policy = self.policy(scan={'exclude_globs': ['PLAN.md']})
        result, _ = self.ctl('check', '--policy', policy)
        self.assertEqual(result.returncode, 1)

    def test_symlink_authority_is_rejected_without_reading_target(self):
        (self.root / 'PLAN.md').unlink()
        outside = Path(self.temp.name) / 'outside'
        outside.write_text('private evidence')
        (self.root / 'PLAN.md').symlink_to(outside)
        result, report = self.ctl()
        self.assertEqual(result.returncode, 2)
        self.assertNotIn('private evidence', result.stdout)

    def test_output_contains_neither_home_path_nor_control_body(self):
        self.write('PLAN.md', '# Phase\nSECRET_LITERAL_SHOULD_NOT_APPEAR\n')
        result, _ = self.ctl('audit')
        self.assertNotIn(str(self.root), result.stdout)
        self.assertNotIn('SECRET_LITERAL', result.stdout)

    def test_budget_thresholds_and_no_policy_default(self):
        self.write('PLAN.md', 'x' * 80)
        policy = self.policy(budgets=[{'glob': 'PLAN.md', 'max_bytes': 100}])
        result, report = self.ctl('check', '--policy', policy)
        self.assertEqual(result.returncode, 0)
        self.assertIn('budget.near_limit', self.codes(report))
        self.write('PLAN.md', 'x' * 100)
        result, _ = self.ctl('check', '--policy', policy)
        self.assertEqual(result.returncode, 0)
        self.write('PLAN.md', 'x' * 101)
        result, report = self.ctl('check', '--policy', policy)
        self.assertEqual(result.returncode, 1)
        self.assertIn('budget.exceeded', self.codes(report))
        result, _ = self.ctl()
        self.assertEqual(result.returncode, 0)

    def test_bad_policy_is_usage_error(self):
        for parts in ({'budgets': [{'glob': 'PLAN.md', 'max_bytes': True}]}, {'scan': {'exclude_globs': ['../escape']}}, {'schema': 99}):
            with self.subTest(parts=parts):
                result, _ = self.ctl('check', '--policy', self.policy(**parts))
                self.assertEqual(result.returncode, 2)

    def test_index_links_anchors_and_members(self):
        policy = self.policy(indexes=[{'path': 'docs/api/README.md', 'members': ['docs/api/*.md']}])
        result, _ = self.ctl('check', '--policy', policy)
        self.assertEqual(result.returncode, 0)
        self.write('docs/api/two.md', '# Second\n')
        self.write('docs/api/README.md', '[first](one.md#missing)\n[other](absent.md)\n')
        result, report = self.ctl('check', '--policy', policy)
        self.assertEqual(result.returncode, 1)
        self.assertTrue({'index.missing_anchor', 'index.missing_target', 'index.uncovered_member'} <= self.codes(report))

    def test_duplicate_ids_and_anchors(self):
        self.write('docs/api/one.md', '# First\nID: A1\n<a id="same"></a><a id="same"></a>')
        self.write('docs/api/two.md', '# Second\nID: A1\n')
        policy = self.policy(indexes=[{'path': 'docs/api/README.md', 'members': ['docs/api/*.md'], 'id_pattern': r'^ID: (\w+)'}])
        _, report = self.ctl('check', '--policy', policy)
        self.assertIn('index.duplicate_id', self.codes(report))
        self.assertIn('index.duplicate_anchor', self.codes(report))

    def test_fenced_examples_are_not_index_links(self):
        self.write('docs/api/README.md', '[First](one.md#first)\n```md\n[example](missing.md)\n```\n')
        result, _ = self.ctl('check', '--policy', self.policy(indexes=[{'path': 'docs/api/README.md', 'members': ['docs/api/*.md']}]))
        self.assertEqual(result.returncode, 0)

    def test_context_is_deduplicated_and_does_not_expand_directory(self):
        result, report = self.ctl('context', '--topic', 'interface', '--topic', 'interface', '--topic', 'context')
        self.assertEqual(result.returncode, 0)
        files = report['context']['files']
        self.assertEqual({f['path'] for f in files}, {'AGENTS.md', 'docs/api/README.md'})
        self.assertEqual(report['context']['total_bytes'], sum((self.root / f['path']).stat().st_size for f in files))

    def test_context_missing_index_is_an_actionable_warning(self):
        (self.root / 'docs/api/README.md').unlink()
        _, report = self.ctl('context', '--topic', 'interface')
        self.assertIn('context.index_missing', self.codes(report))
        self.assertNotIn('docs/api/one.md', {f['path'] for f in report['context']['files']})

    def receipt(self, report, disposition='reviewed_no_change'):
        path = Path(self.temp.name) / 'receipt.json'
        path.write_text(json.dumps({'schema': 1, 'reviews': [{'topic': t['topic'], 'fingerprint': t['fingerprint'], 'disposition': disposition, 'reason': 'Reviewed behavior and compatibility'} for t in report['review']['topics']]}))
        return str(path)

    def test_no_doc_change_receipt_satisfies_explicit_review(self):
        base = self.init_git()
        self.write('src/api/example.py', 'value = 2\n')
        result, report = self.ctl('check', '--base', base, '--require-review')
        self.assertEqual(result.returncode, 3, result.stdout)
        receipt = self.receipt(report)
        result, report = self.ctl('check', '--base', base, '--require-review', '--review-json', receipt)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertTrue(all(t['reviewed'] for t in report['review']['topics']))

    def test_doc_touch_does_not_satisfy_review_and_receipt_goes_stale(self):
        base = self.init_git()
        self.write('src/api/example.py', 'value = 2\n')
        self.write('docs/api/README.md', '# API change\n')
        result, report = self.ctl('check', '--base', base, '--require-review')
        self.assertEqual(result.returncode, 3)
        receipt = self.receipt(report, 'updated')
        result, _ = self.ctl('check', '--base', base, '--require-review', '--review-json', receipt)
        self.assertEqual(result.returncode, 0)
        self.write('src/api/example.py', 'value = 3\n')
        result, report = self.ctl('check', '--base', base, '--require-review', '--review-json', receipt)
        self.assertEqual(result.returncode, 3)
        self.assertIn('review.stale', self.codes(report))

    def test_updated_disposition_requires_an_authority_change(self):
        base = self.init_git()
        self.write('src/api/example.py', 'value = 2\n')
        _, report = self.ctl('check', '--base', base)
        result, report = self.ctl('check', '--base', base, '--require-review', '--review-json', self.receipt(report, 'updated'))
        self.assertEqual(result.returncode, 3)

    def test_rename_new_and_staged_changes_are_in_review(self):
        base = self.init_git()
        self.git('mv', 'src/api/example.py', 'src/api/renamed.py')
        self.write('src/api/untracked.py', 'fresh = True\n')
        self.write('src/api/renamed.py', 'unstaged = True\n')
        _, report = self.ctl('check', '--base', base)
        self.assertEqual(set(report['review']['topics'][0]['files']), {'src/api/example.py', 'src/api/renamed.py', 'src/api/untracked.py'})

    def test_head_range_fingerprint_ignores_later_working_code(self):
        base = self.init_git()
        self.write('src/api/example.py', 'value = 2\n')
        head = self.commit()
        result, first = self.ctl('check', '--base', base, '--head', head)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.write('src/api/example.py', 'value = 3\n')
        _, second = self.ctl('check', '--base', base, '--head', head)
        self.assertEqual(first['review'], second['review'])

    def test_invalid_range_is_usage_error(self):
        for args in (('--head', 'HEAD'), ('--require-review',), ('--base', 'missing')):
            result, _ = self.ctl('check', *args)
            self.assertEqual(result.returncode, 2)

    def entry(self):
        return {'task_id': 'task-1', 'recorded_on': '2026-08-01', 'status': 'partial', 'result': 'Implemented bounded change', 'validation': ['Unit tests passed; final gate pending'], 'unresolved': ['Final gate pending'], 'control_topics': ['interface']}

    def log_call(self, command, *args):
        result = self.run_tool(LOG, command, '--project-root', str(self.root), *args)
        return result, json.loads(result.stdout or result.stderr)

    def append_entry(self):
        path = self.write('entry.json', self.entry())
        result, _ = self.log_call('append', '--entry-json', str(path))
        self.assertEqual(result.returncode, 0, result.stderr)
        return path

    def finalized(self):
        desired = self.entry()
        desired.update(status='completed', validation=['Unit tests and final gate passed'], unresolved=[], commit='a' * 40)
        return desired

    def test_show_and_finalize_preserve_identity_and_are_idempotent(self):
        self.append_entry()
        result, shown = self.log_call('show', '--task-id', 'task-1')
        self.assertEqual(result.returncode, 0)
        self.assertEqual(shown['entry'], self.entry())
        self.assertEqual(len(shown['entry_sha256']), 64)
        target = self.write('final.json', self.finalized())
        before = (self.root / 'WORKLOG.md').read_bytes()
        result, preview = self.log_call('finalize', '--task-id', 'task-1', '--entry-json', str(target), '--dry-run')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(before, (self.root / 'WORKLOG.md').read_bytes())
        for expected in ('FINALIZED', 'ALREADY_FINALIZED'):
            result, report = self.log_call('finalize', '--task-id', 'task-1', '--entry-json', str(target), '--approve-plan', preview['plan_hash'])
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(report['status'], expected)
        result, _ = self.log_call('validate')
        self.assertEqual(result.returncode, 0)

    def test_finalize_rejects_immutable_fields_and_stale_plan(self):
        self.append_entry()
        for field, value in [('task_id', 'other'), ('recorded_on', '2026-08-02'), ('result', 'rewritten'), ('control_topics', ['ui'])]:
            payload = self.finalized()
            payload[field] = value
            target = self.write('final.json', payload)
            result, _ = self.log_call('finalize', '--task-id', 'task-1', '--entry-json', str(target), '--dry-run')
            self.assertEqual(result.returncode, 2, result.stdout)
        target = self.write('final.json', self.finalized())
        _, preview = self.log_call('finalize', '--task-id', 'task-1', '--entry-json', str(target), '--dry-run')
        with (self.root / 'WORKLOG.md').open('a') as f:
            f.write('\n')
        result, _ = self.log_call('finalize', '--task-id', 'task-1', '--entry-json', str(target), '--approve-plan', preview['plan_hash'])
        self.assertEqual(result.returncode, 2)

    def test_finalize_archived_record_keeps_root_and_mode(self):
        self.manifest['worklog']['max_active_entries'] = 1
        self.write('project-controls.json', self.manifest)
        self.append_entry()
        other = self.entry()
        other['task_id'] = 'task-2'
        target = self.write('second.json', other)
        self.log_call('append', '--entry-json', str(target))
        archive = self.root / 'archive/worklog/2026-08.md'
        archive.chmod(0o600)
        before = (self.root / 'WORKLOG.md').read_bytes()
        target = self.write('final.json', self.finalized())
        _, preview = self.log_call('finalize', '--task-id', 'task-1', '--entry-json', str(target), '--dry-run')
        result, report = self.log_call('finalize', '--task-id', 'task-1', '--entry-json', str(target), '--approve-plan', preview['plan_hash'])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(report['path'], 'archive/worklog/2026-08.md')
        self.assertEqual(before, (self.root / 'WORKLOG.md').read_bytes())
        self.assertEqual(archive.stat().st_mode & 0o777, 0o600)
        result, _ = self.log_call('validate')
        self.assertEqual(result.returncode, 0)


    def load_worklog(self):
        from tests.test_init_pro_worklog import load_script_module
        return load_script_module('maintenance_worklog_faults', LOG)

    def direct_finalization(self):
        self.append_entry()
        target = self.write('final.json', self.finalized())
        module = self.load_worklog()
        config = module.load_config(self.root)
        api = SimpleNamespace(**vars(module))
        preview = module.finalize_ops.finalize(api, config, 'task-1', str(target), dry_run=True, approve_plan=None)
        return module, config, api, target, preview['plan_hash']

    def test_interrupted_publication_leaves_complete_old_or_new_record(self):
        for after in (False, True):
            with self.subTest(after_replace=after):
                # Reset the task for each independent interruption point.
                self.write('WORKLOG.md', '# WORKLOG\n\n<!-- init-pro:compact-worklog schema=1 -->\n\nEntries are maintained by `worklogctl.py`; read-only and no-op tasks are not logged.\n')
                module, config, api, target, plan = self.direct_finalization()
                real_replace = module.finalize_ops.os.replace
                def fail_replace(*args, **kwargs):
                    if after:
                        real_replace(*args, **kwargs)
                    raise OSError('injected publication interruption')
                with mock.patch.object(module.finalize_ops.os, 'replace', side_effect=fail_replace):
                    with self.assertRaises(OSError):
                        module.finalize_ops.finalize(api, config, 'task-1', str(target), dry_run=False, approve_plan=plan)
                result, _ = self.log_call('validate')
                self.assertEqual(result.returncode, 0)
                _, shown = self.log_call('show', '--task-id', 'task-1')
                self.assertEqual(shown['entry'], self.finalized() if after else self.entry())
                result, report = self.log_call('finalize', '--task-id', 'task-1', '--entry-json', str(target), '--approve-plan', plan)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(report['status'], 'ALREADY_FINALIZED' if after else 'FINALIZED')

    def test_concurrent_edit_is_not_overwritten(self):
        module, config, api, target, plan = self.direct_finalization()
        writer = api.write_temp_file
        def racing_write(*args, **kwargs):
            staged = writer(*args, **kwargs)
            with (self.root / 'WORKLOG.md').open('a') as handle:
                handle.write('\nConcurrent note\n')
            return staged
        api.write_temp_file = racing_write
        with self.assertRaises(module.SafetyError) as failure:
            module.finalize_ops.finalize(api, config, 'task-1', str(target), dry_run=False, approve_plan=plan)
        self.assertEqual(failure.exception.code, 'concurrent_change')
        self.assertIn('Concurrent note', (self.root / 'WORKLOG.md').read_text())

    def test_staged_content_tampering_is_rejected(self):
        module, config, api, target, plan = self.direct_finalization()
        before = (self.root / 'WORKLOG.md').read_bytes()
        writer = api.write_temp_file
        def tampered(*args, **kwargs):
            staged = writer(*args, **kwargs)
            staged.path.write_text('altered staging bytes')
            return staged
        api.write_temp_file = tampered
        with self.assertRaises(module.SafetyError):
            module.finalize_ops.finalize(api, config, 'task-1', str(target), dry_run=False, approve_plan=plan)
        self.assertEqual(before, (self.root / 'WORKLOG.md').read_bytes())

    def test_finalize_requires_evidence_and_rejects_secrets(self):
        self.append_entry()
        for validation in ([], ['sk-' + 'a' * 32]):
            desired = self.finalized()
            desired['validation'] = validation
            target = self.write('final.json', desired)
            result, _ = self.log_call('finalize', '--task-id', 'task-1', '--entry-json', str(target), '--dry-run')
            self.assertNotEqual(result.returncode, 0)

    def test_directory_members_do_not_shadow_their_own_authority(self):
        _, report = self.ctl('audit')
        self.assertNotIn('interface', {f['topic'] for f in report['audit']['shadow_signals']})

    def test_no_mutation_from_read_only_commands(self):
        self.init_git()
        before = {p.relative_to(self.root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob('*') if p.is_file() and '.git' not in p.parts}
        for command in ('audit', 'check', 'context'):
            self.ctl(command)
        after = {p.relative_to(self.root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob('*') if p.is_file() and '.git' not in p.parts}
        self.assertEqual(before, after)
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_markdown_reports_contain_scope_and_diagnostics(self):
        result = self.run_tool(CTL, 'check', '--project-root', str(self.root), '--format', 'markdown')
        self.assertEqual(result.returncode, 0)
        self.assertIn('Scope:', result.stdout)
        self.assertIn('watch.unconfigured', result.stdout)
        self.assertNotIn(str(self.root), result.stdout)

    def test_cli_version_is_available_outside_repository(self):
        result = self.run_tool(CTL, '--version')
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), 'init-pro 0.4.0')


    def test_hard_process_exit_keeps_archive_valid_and_retryable(self):
        import textwrap
        for after in (False, True):
            with self.subTest(after_replace=after):
                # Each crash has a separate compact archive namespace.
                self.manifest['worklog']['archive_dir'] = 'archive/' + ('after' if after else 'before')
                self.manifest['worklog']['max_active_entries'] = 1
                self.write('project-controls.json', self.manifest)
                self.write('WORKLOG.md', '# WORKLOG\n\n<!-- init-pro:compact-worklog schema=1 -->\n\nEntries are maintained by `worklogctl.py`; read-only and no-op tasks are not logged.\n')
                self.append_entry()
                other = self.entry()
                other['task_id'] = 'task-2'
                self.log_call('append', '--entry-json', str(self.write('other.json', other)))
                target = self.write('final.json', self.finalized())
                _, preview = self.log_call('finalize', '--task-id', 'task-1', '--entry-json', str(target), '--dry-run')
                program = textwrap.dedent("""
                    import os, sys
                    from pathlib import Path
                    sys.dont_write_bytecode = True
                    sys.path.insert(0, sys.argv[1])
                    import worklogctl as api
                    original = api.finalize_ops.os.replace
                    def die(*args, **kwargs):
                        if sys.argv[5] == 'after':
                            original(*args, **kwargs)
                        os._exit(79)
                    api.finalize_ops.os.replace = die
                    with api.project_lock(Path(sys.argv[2]), exclusive=True):
                        config = api.load_config(Path(sys.argv[2]))
                        api.finalize_ops.finalize(api, config, 'task-1', sys.argv[3], dry_run=False, approve_plan=sys.argv[4])
                """)
                result = subprocess.run([sys.executable, '-c', program, str(LOG.parent), str(self.root), str(target), preview['plan_hash'], 'after' if after else 'before'], capture_output=True, text=True)
                self.assertEqual(result.returncode, 79, result.stderr)
                result, _ = self.log_call('validate')
                self.assertEqual(result.returncode, 0, result.stderr)
                _, shown = self.log_call('show', '--task-id', 'task-1')
                self.assertEqual(shown['entry'], self.finalized() if after else self.entry())
                result, _ = self.log_call('finalize', '--task-id', 'task-1', '--entry-json', str(target), '--approve-plan', preview['plan_hash'])
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_review_in_nested_git_project_has_relative_paths(self):
        outer = self.root
        nested = outer / 'nested'
        nested.mkdir()
        import shutil
        for path in list(outer.iterdir()):
            if path == nested:
                continue
            shutil.move(str(path), nested / path.name)
        self.init_git()
        base = self.git('rev-parse', 'HEAD')
        self.root = nested
        self.write('src/api/example.py', 'changed = True\n')
        result, report = self.ctl('check', '--base', base)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(report['review']['topics'][0]['files'], ['src/api/example.py'])


if __name__ == '__main__':
    unittest.main()
