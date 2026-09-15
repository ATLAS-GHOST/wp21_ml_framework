"""Portable run records shared by training, conversion and synthesis."""
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tarfile

import yaml


def read_params(path):
    with open(path) as stream:
        params = yaml.safe_load(stream)
    if not isinstance(params, dict) or not isinstance(params.get('meta'), dict):
        raise ValueError('params.yml must contain mappings data and meta')
    if not isinstance(params.get('data'), dict):
        raise ValueError('params.yml.data must be a mapping of metrics and project provenance')
    return params


def metrics(data, prefix=''):
    result = {}
    for key, value in data.items():
        if not isinstance(key, str) or not key or '/' in key:
            raise ValueError('Metric keys must be nonempty strings without slashes')
        if not prefix and key == 'project_commit_sha':
            if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', value):
                raise ValueError('data.project_commit_sha must be a full Git commit SHA')
            continue
        name = f'{prefix}/{key}' if prefix else key
        if isinstance(value, dict):
            result.update(metrics(value, name))
        elif isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            result[name] = float(value)
        else:
            raise ValueError(f'Metric {name} must be a finite number')
    return result


def write_params(path, params):
    metrics(params['data'])
    Path(path).write_text(yaml.safe_dump(params, sort_keys=False))


def publish_params(client, run_id, path, step):
    params = read_params(path)
    values = metrics(params['data'])
    if 'project_commit_sha' in params['data']:
        client.set_tag(run_id, 'project.commit_sha', params['data']['project_commit_sha'])
    # Same artifact path deliberately replaces the previous params.yml snapshot.
    client.log_artifact(run_id, str(path))
    for name, value in values.items():
        client.log_metric(run_id, name, value, step=step)


def winner_metrics(winner, trial, objective):
    history = getattr(trial.history, 'history', trial.history)
    epoch   = winner.get('epoch')
    if epoch is None:
        epoch = trial.best_epoch
    if epoch is None:
        epoch = len(history[objective]) - 1
    epoch             = int(epoch)
    result            = {key: float(values[epoch]) for key, values in history.items()
              if len(values) > epoch and epoch >= 0}
    # The selector's objective/EBOPs refer to the chosen checkpoint.
    result[objective] = float(winner['score'])
    if 'ebops' in winner:
        result['ebops'] = float(winner['ebops'])
    result['winner_trial'] = int(winner['trial'])
    result['winner_epoch'] = epoch
    metrics(result)
    return result


def environment(path):
    versions = {d.metadata['Name']: d.version for d in importlib.metadata.distributions()
                if d.metadata.get('Name')}
    record   = {'python': platform.python_version(), 'platform': platform.platform(),
              'packages': versions, 'ci_image': os.getenv('CI_JOB_IMAGE'),
              'framework_commit': os.getenv('CI_COMMIT_SHA')}
    Path(path).write_text(json.dumps(record, indent=2))


def project_commit(root):
    """Return the pinned CI gitlink, or the actual project checkout for local runs.

    Do not run rev-parse inside an artifact-only project directory: Git would
    walk upwards and incorrectly return the framework repository's HEAD.
    """
    root = Path(root).resolve()
    if os.getenv('CI') != 'true' and (root / 'project/.git').exists():
        proc = subprocess.run(['git', '-C', str(root / 'project'), 'rev-parse', 'HEAD'],
                              capture_output=True, text=True)
        if proc.returncode == 0:
            return proc.stdout.strip()
    proc   = subprocess.run(['git', '-C', str(root), 'ls-tree', 'HEAD', '--', 'project'],
                          capture_output=True, text=True)
    fields = proc.stdout.split()
    if proc.returncode == 0 and len(fields) >= 3 and fields[0] == '160000':
        return fields[2]
    raise ValueError('Cannot determine project commit; use a committed project submodule')


def snapshot(root, output, params):
    """Archive infrastructure and runtime sources; project inputs are identified by Git SHA."""
    root, output = Path(root), Path(output)
    staging      = output / 'reproduce'
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    ignore = shutil.ignore_patterns('.git', '__pycache__', '*.pyc', '.venv')
    for name in ['scripts', 'ci']:
        shutil.copytree(root / name, staging / name, ignore=ignore)
    # Capture the installed packages used by this image, not an unrelated gitlink.
    for name in ['wp21_train', 'wp21_ml_utils']:
        spec = importlib.util.find_spec(name)
        if spec is None or not spec.submodule_search_locations:
            raise RuntimeError(f'{name} must be installed in the selected image environment')
        shutil.copytree(Path(next(iter(spec.submodule_search_locations))),
                        staging / 'installed_packages' / name, ignore=ignore)
    shutil.copy2(root / '.gitlab-ci.yml', staging / '.gitlab-ci.yml')
    write_params(staging / 'params.yml', params)
    for name in ['winner.yml', 'winner.keras', 'trials.json']:
        shutil.copy2(output / name, staging / name)
    environment(staging / 'environment.json')
    proc    = subprocess.run(['git', '-C', str(root), 'rev-parse', 'HEAD'],
                          capture_output=True, text=True)
    commits = {'.': proc.stdout.strip() if proc.returncode == 0 else os.getenv('CI_COMMIT_SHA'),
               'project': params['data']['project_commit_sha']}
    (staging / 'commits.json').write_text(json.dumps(commits, indent=2))
    checksums = {}
    for path in sorted(staging.rglob('*')):
        if path.is_file():
            digest = hashlib.sha256()
            with path.open('rb') as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(block)
            checksums[str(path.relative_to(staging))] = digest.hexdigest()
    (staging / 'sha256.json').write_text(json.dumps(checksums, indent=2))
    with tarfile.open(output / 'reproduce.tar.gz', 'w:gz') as archive:
        archive.add(staging, arcname='reproduce')
    shutil.rmtree(staging)
