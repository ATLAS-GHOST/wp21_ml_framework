"""Portable run records shared by training, conversion and synthesis."""
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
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
        raise ValueError('params.yml.data must be a mapping of numeric metrics')
    return params


def metrics(data, prefix=''):
    result = {}
    for key, value in data.items():
        if not isinstance(key, str) or not key or '/' in key:
            raise ValueError('Metric keys must be nonempty strings without slashes')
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


def snapshot(root, output, params):
    """Archive actual sources/data, including dirty working files, excluding Git metadata."""
    root, output = Path(root), Path(output)
    staging      = output / 'reproduce'
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    ignore = shutil.ignore_patterns('.git', '__pycache__', '*.pyc', '.venv')
    for name in ['project', 'scripts', 'ci']:
        shutil.copytree(root / name, staging / name, ignore=ignore)
    # Capture the installed packages used by this image, not an unrelated gitlink.
    for name in ['wp21_train', 'wp21_ml_utils']:
        spec = importlib.util.find_spec(name)
        if spec is None or not spec.submodule_search_locations:
            raise RuntimeError(f'{name} must be installed in the selected image environment')
        shutil.copytree(Path(next(iter(spec.submodule_search_locations))),
                        staging / 'installed_packages' / name, ignore=ignore)
    shutil.copy2(root / '.gitlab-ci.yml', staging / '.gitlab-ci.yml')
    # External inputs are copied into the archive and paths made portable.
    portable = read_params(root / 'project/params.yml')
    for key, value in portable['meta']['data_paths'].items():
        source = (root / 'project' / value).resolve()
        target = staging / 'project/data' / f'{key}{source.suffix}'
        target.parent.mkdir(exist_ok=True)
        shutil.copy2(source, target)
        portable['meta']['data_paths'][key] = str(target.relative_to(staging / 'project'))
    source = (root / 'project' / portable['meta']['model_config']).resolve()
    shutil.copy2(source, staging / 'project/model.yml')
    portable['meta']['model_config'] = 'model.yml'
    write_params(staging / 'project/params.yml', portable)
    for name in ['winner.yml', 'winner.keras', 'trials.json']:
        shutil.copy2(output / name, staging / name)
    environment(staging / 'environment.json')
    commits = {}
    for name in ['.', 'project']:
        proc          = subprocess.run(['git', '-C', str(root / name), 'rev-parse', 'HEAD'],
                              capture_output=True, text=True)
        commits[name] = proc.stdout.strip() if proc.returncode == 0 else None
    if commits['.'] is None:
        commits['.'] = os.getenv('CI_COMMIT_SHA')
    if commits['project'] is None:
        proc   = subprocess.run(['git', '-C', str(root), 'ls-tree', 'HEAD', 'project'],
                              capture_output=True, text=True)
        fields = proc.stdout.split()
        if len(fields) >= 3 and fields[0] == '160000':
            commits['project'] = fields[2]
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
