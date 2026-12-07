"""Version reporting uses the selected framework checkout, not the shell cwd."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/wp21.sh'


class VersionTests(unittest.TestCase):
    def git(self, root, *args):
        return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()

    def invoke(self, root, cwd, *args):
        (Path(root) / 'scripts').mkdir(exist_ok=True)
        import shutil
        shutil.copyfile(SCRIPT.parent / 'framework_version.py', Path(root) / 'scripts/framework_version.py')
        return subprocess.run(
            ['bash', '-c', 'source "$1"; shift; wp21 version "$@"', 'test', str(SCRIPT), *(args or ('--local',))],
            cwd=cwd, env=dict(os.environ, FRAMEWORK_DIR=str(root)), capture_output=True, text=True)

    def test_branch_detached_and_linked_worktree(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'framework checkout'
            root.mkdir()
            self.git(root, 'init', '-q', '-b', 'test-version')
            self.git(root, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                     'commit', '--allow-empty', '-qm', 'fixture')
            commit = self.git(root, 'rev-parse', 'HEAD')
            result = self.invoke(root, folder)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('Branch: test-version\n', result.stdout)
            self.assertIn('Commit: ' + commit + '\n', result.stdout)
            self.git(root, 'checkout', '--detach', '-q')
            result = self.invoke(root, folder)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('Branch: (detached HEAD)', result.stdout)
            self.assertIn(commit, result.stdout)
            linked = Path(folder) / 'linked checkout'
            self.git(root, 'worktree', 'add', '--detach', '-q', str(linked))
            result = self.invoke(linked, folder)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(commit, result.stdout)
            nested = root / 'archive'
            nested.mkdir()
            result = self.invoke(nested, root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Git metadata is unavailable', result.stdout + result.stderr)

    def test_arguments_and_empty_checkout(self):
        with tempfile.TemporaryDirectory() as folder:
            self.git(folder, 'init', '-q')
            result = self.invoke(folder, folder)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Cannot determine the framework commit', result.stdout + result.stderr)
            result = self.invoke(folder, folder, 'extra')
            self.assertEqual(result.returncode, 2)
            self.assertIn('Use wp21 version', result.stdout + result.stderr)


class UpstreamVersionTests(unittest.TestCase):
    def test_remote_statuses_without_modifying_checkout(self):
        import contextlib
        import io
        from unittest.mock import patch
        from scripts import framework_version as version
        with tempfile.TemporaryDirectory() as folder:
            repo = VersionTests()
            repo.git(folder, 'init', '-q', '-b', 'fork-branch')
            repo.git(folder, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                     'commit', '--allow-empty', '-qm', 'fixture')
            head = repo.git(folder, 'rev-parse', 'HEAD')
            for remote, expected in [(head, 'LATEST'), ('0' * 40, 'DIFFERENT')]:
                output = io.StringIO()
                with patch.object(version, 'remote_commit', return_value=remote), contextlib.redirect_stdout(output):
                    self.assertEqual(version.report(folder), 0)
                self.assertIn('Status: ' + expected, output.getvalue())
                self.assertIn(version.UPSTREAM, output.getvalue())
                self.assertEqual(repo.git(folder, 'rev-parse', 'HEAD'), head)
                self.assertFalse((Path(folder) / '.git/FETCH_HEAD').exists())
            (Path(folder) / 'local.txt').touch()
            output = io.StringIO()
            with patch.object(version, 'remote_commit', return_value=head), contextlib.redirect_stdout(output):
                self.assertEqual(version.report(folder), 0)
            self.assertIn('Working tree: modified', output.getvalue())
            self.assertIn('not a clean copy', output.getvalue())
            for failure in (subprocess.TimeoutExpired('git', 20), subprocess.CalledProcessError(128, 'git')):
                output = io.StringIO()
                with patch.object(version, 'remote_commit', side_effect=failure), contextlib.redirect_stdout(output):
                    self.assertEqual(version.report(folder), 1)
                self.assertIn('Status: UNKNOWN', output.getvalue())
            with patch.object(version, 'remote_commit') as query, contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(version.report(folder, local=True), 0)
                query.assert_not_called()

    def test_query_uses_canonical_branch_noninteractive_and_timeout(self):
        from unittest.mock import patch
        from scripts import framework_version as version
        result = subprocess.CompletedProcess([], 0, 'a' * 40 + '\trefs/heads/optunaImpl\n')
        with patch.object(version.subprocess, 'run', return_value=result) as run:
            self.assertEqual(version.remote_commit(), 'a' * 40)
        self.assertEqual(run.call_args.args[0][-2:], [version.UPSTREAM, version.REFERENCE])
        self.assertEqual(run.call_args.kwargs['timeout'], 20)
        self.assertEqual(run.call_args.kwargs['env']['GIT_TERMINAL_PROMPT'], '0')
        with patch.object(version.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '')):
            with self.assertRaises(ValueError):
                version.remote_commit()
