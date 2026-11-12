"""Backend-neutral conversion/synthesis manifest validation."""
import importlib
import re
from pathlib import Path


def adapter(namespace, name):
    if not isinstance(name, str) or not re.fullmatch(r'[a-z][a-z0-9_]*', name):
        raise ValueError('Adapter names must be lowercase Python identifiers')
    return importlib.import_module(f'{namespace}.{name}')


def validate_manifest(bundle, manifest, expected_run_id):
    if manifest.get('schema_version') != 1:
        raise ValueError('Unsupported build manifest schema')
    if manifest.get('run_id') != expected_run_id:
        raise ValueError('Build bundle belongs to a different MLflow run')
    build_dir = (Path(bundle) / manifest['build_dir']).resolve()
    if not build_dir.is_relative_to(Path(bundle).resolve()) or not build_dir.is_dir():
        raise ValueError('Build directory must exist inside the conversion bundle')
    return build_dir
