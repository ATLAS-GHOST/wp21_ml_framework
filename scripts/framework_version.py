"""Read checkout identity and compare it with canonical upstream, without fetching."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess

UPSTREAM = 'https://gitlab.cern.ch/atlas-nextgen-wp21/wp21_ml_framework.git'
REFERENCE = 'refs/heads/optunaImpl'


def remote_commit():
    """Query the live branch with a bounded, noninteractive network operation."""
    result = subprocess.run(
        ['git', 'ls-remote', '--exit-code', UPSTREAM, REFERENCE],
        env=dict(os.environ, GIT_TERMINAL_PROMPT='0', GCM_INTERACTIVE='Never'),
        capture_output=True, text=True, timeout=20, check=True)
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) == 2 and fields[1] == REFERENCE and re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', fields[0]):
            return fields[0]
    raise ValueError('The upstream branch did not return a valid commit ID')


def report(root, local=False):
    if not shutil.which('git'):
        print('wp21 version requires Git.')
        return 1
    root = Path(root)
    if not (root / '.git').exists():
        print('Framework Git metadata is unavailable; use a Git checkout and source setup.sh.')
        return 1
    def git(*args):
        return subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=True, timeout=20)
    try:
        head = git('rev-parse', '--verify', 'HEAD')
        if head.returncode:
            print('Cannot determine the framework commit; check that the checkout has a commit.')
            return 1
        branch = git('symbolic-ref', '--quiet', '--short', 'HEAD')
        status = git('status', '--porcelain', '--untracked-files=normal')
        if status.returncode:
            print('Cannot inspect the framework working tree.')
            return 1
    except (OSError, subprocess.TimeoutExpired):
        print('Cannot read framework Git metadata (Git failed or timed out).')
        return 1
    commit = head.stdout.strip()
    dirty = bool(status.stdout.strip())
    print('WP21 ML Framework')
    print('Branch:', branch.stdout.strip() if branch.returncode == 0 else '(detached HEAD)')
    print('Commit:', commit)
    print('Working tree:', 'modified (includes uncommitted/untracked files or submodule changes)' if dirty else 'clean')
    if local:
        print('Upstream check: skipped (--local)')
        return 0
    print('Upstream:', UPSTREAM, '(optunaImpl)', flush=True)
    try:
        remote = remote_commit()
    except (OSError, subprocess.SubprocessError, ValueError):
        print('Status: UNKNOWN — upstream check failed or timed out. Check network, access and branch availability.')
        return 1
    print('Upstream commit:', remote)
    if commit == remote:
        print('Status: LATEST — HEAD matches upstream optunaImpl.')
        if dirty:
            print('Local changes are present; the working tree is not a clean copy of that commit.')
    else:
        print('Status: DIFFERENT — HEAD does not match upstream optunaImpl.')
        print('A different hash may mean local work, an older commit or diverged history; it does not prove you are behind.')
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True)
    parser.add_argument('--local', action='store_true', help='Report local identity without network access')
    args = parser.parse_args()
    raise SystemExit(report(args.root, args.local))
