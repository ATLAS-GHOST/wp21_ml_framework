#!/usr/bin/env python3
"""Prepare a private wp21 shell session from launcher config.yml.

Called by sourced setup.sh. This writes configuration and optional Kubeflow
YAML, but never launches containers, installs tools or modifies the parent shell.
"""
import argparse
from datetime import datetime
import getpass
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile

import yaml

from scripts.kubeflow_profiles import PROFILE_KEYS, prompt_resources
from scripts.workspace import DEFAULT_LIFETIME, validate_lifetime, DEFAULTS, OPTIONAL, normalize, kubeflow_manifest, prepare

PROMPTS = {
    'ENV_NAME': 'Name of this working configuration',
    'CONT_NAME': 'Container name (or full image reference for custom)',
    'CONT_LOC': 'Container location: harbor, cvmfs or custom',
    'SAMPLE_PATH': '[Optional] Sample parent directory or EOS source path',
    'SAMPLE_NAME': '[Optional] Sample name; leave blank to use the directory',
    'SAMPLE_EOS': 'Fetch the sample from EOS at startup: yes/no',
    'PROJECT_FOLDER': 'Project parent directory; blank uses the config directory',
    'PROJECT_NAME': '[Optional] Project subdirectory name',
    'TEST_FOLDER': '[Optional] Test/development package parent directory',
    'TEST_PACKAGE': '[Optional] Test/development package directory name (mounted at /workspace/testDir)',
    'KRB_ACCOUNT': '[Optional] CERN account for Kerberos authentication',
    'KRB_PASSWORD': '[Optional] Path to the Kerberos password file, NOT the password',
    'KUBEFLOW_FILE': 'Generate the CERN NGT Kubeflow manifest: yes/no',
    'JUPYTER_PORT': 'Jupyter notebook/lab port (1–65535)',
    'KUBEFLOW_LIFETIME': 'Pod lifetime in hours or days (e.g. 10h or 3d, maximum 7d)',
    'KUBEFLOW_NAMESPACE': '[Optional] Kubeflow namespace; blank uses current context',
    'KUBEFLOW_KRB_SECRET': '[Optional] Kubernetes Secret with password.pass (required if a password file is configured)',
    'KUBEFLOW_IMAGE_PULL_SECRET': '[Optional] Kubernetes image-pull Secret',
}
CHOICES = {'CONT_LOC': ('harbor', 'cvmfs', 'custom'), 'SAMPLE_EOS': ('yes', 'no'),
           'KUBEFLOW_FILE': ('yes', 'no'), 'WP21_GPU': ('auto', 'yes', 'no')}


def prompt_config(initial=None):
    """Prompt for original launcher inputs and only enabled Kubeflow settings.

    Enter retains the displayed default, including blank optional fields. Invalid
    choices/ports are requested again. Returned values are YAML exports, not code.
    """
    values = dict(DEFAULTS)
    values.update(initial or {})
    values = {key: '' if value is None else ('yes' if value is True else 'no' if value is False else str(value).strip())
              for key, value in values.items()}
    prompts = dict(PROMPTS)
    if initial is not None:
        prompts.update({key: 'Current launcher setting' for key in sorted(set(DEFAULTS) | OPTIONAL) if key not in prompts and key not in PROFILE_KEYS | {'KUBEFLOW_GPU_COUNT'}})
        print('Enter keeps the current value; type !clear to empty an optional field.')
    for key, description in prompts.items():
        if key.startswith('KUBEFLOW_') and key != 'KUBEFLOW_FILE' and values['KUBEFLOW_FILE'] != 'yes':
            continue
        while True:
            default = values.get(key, '')
            if key == 'KUBEFLOW_LIFETIME':
                default = default or DEFAULT_LIFETIME
            answer  = input(f'{key} — {description} [{default}]: ').strip()
            value   = '' if answer == '!clear' else answer or default
            if key in CHOICES:
                value = value.lower()
            if key in CHOICES and value not in CHOICES[key]:
                print(f'Choose one of: {", ".join(CHOICES[key])}')
                continue
            if key == 'KUBEFLOW_LIFETIME':
                try:
                    value = validate_lifetime(value or DEFAULT_LIFETIME)
                except ValueError as error:
                    print(error)
                    continue
            if key == 'JUPYTER_PORT' and (not value.isdigit() or not 1 <= int(value) <= 65535):
                print('Enter a port between 1 and 65535.')
                continue
            if key == 'KUBEFLOW_GPU_COUNT' and value and not value.isdigit():
                print('Enter a nonnegative integer or leave blank.')
                continue
            if key == 'ENV_NAME' and (Path(value).name != value or value in ('.', '..')):
                print('Use a configuration name without directory separators.')
                continue
            values[key] = value
            break
    if values['KUBEFLOW_FILE'] == 'yes':
        prompt_resources(values)
    return values


def save_config(values):
    """Save exports and host metadata, defaulting to <env>_YYYY-MM-DD.yml."""
    now      = datetime.now().astimezone()
    default  = f'{values["ENV_NAME"]}_{now:%Y-%m-%d}.yml'
    filename = Path(input(f'Save config as [{default}]: ').strip() or default).resolve()
    email    = ''
    try:
        result = subprocess.run(['git', 'config', '--get', 'user.email'], capture_output=True, text=True)
        email  = result.stdout.strip() if result.returncode == 0 else ''
    except FileNotFoundError:
        pass
    document = {'exports': values, 'metadata': {
        'DEV_USER': getpass.getuser(), 'DEV_EMAIL': email, 'CREATED': now.strftime('%Y-%m-%d'),
        'TIME_ZONE': now.strftime('%z'), 'HOSTNAME': socket.gethostname(), 'SHELL': os.environ.get('SHELL', '')}}
    # Never overwrite an existing user configuration when accepting a default.
    with filename.open('x') as stream:
        yaml.safe_dump(document, stream, sort_keys=False)
    print(f'Saved configuration: {filename}')
    return str(filename)


def update_config(filename):
    """Edit current values; validate before atomically replacing the source YAML."""
    filename = Path(filename).resolve()
    normalize(filename)
    document = yaml.safe_load(filename.read_text())
    document['exports'] = prompt_config(document['exports'])
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', dir=filename.parent, prefix='.wp21-config-',
                                         suffix='.yml', delete=False) as stream:
            temporary = Path(stream.name)
            yaml.safe_dump(document, stream, sort_keys=False)
        values = normalize(temporary)
        if values['KUBEFLOW_FILE'] == 'yes':
            kubeflow_manifest(values)
        temporary.chmod(filename.stat().st_mode & 0o777)
        temporary.replace(filename)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    print(f'Updated configuration: {filename}')
    return str(filename)


def main():
    """Load a supplied config or prompt for the full launcher configuration."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config')
    parser.add_argument('--update', action='store_true', help='Edit and overwrite the existing configuration')
    parser.add_argument('--state-dir', required=True)
    args = parser.parse_args()
    try:
        filename = args.config
        if args.update:
            if not filename:
                filename = (Path(args.state_dir) / 'source_config').read_text().strip()
            filename = update_config(filename)
        if not filename:
            filename = save_config(prompt_config())
        prepare(filename, args.state_dir)
        return 0
    except (OSError, ValueError, yaml.YAMLError, EOFError, KeyboardInterrupt) as error:
        print(f'wp21 setup: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
