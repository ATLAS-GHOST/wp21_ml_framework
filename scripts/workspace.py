"""Host workspace configuration, diagnostics and CERN NGT Kubeflow launching.

Docker-builder owns image selection and runtime settings. This module prepares
one session config for its commands and the equivalent NGT Pod manifest.
"""
import argparse
import importlib.util
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

import yaml

ROOT     = Path(__file__).resolve().parents[1]
SPEC     = importlib.util.spec_from_file_location('wp21_container_commands', ROOT / 'docker/common/containers.py')
BUILDER  = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)
PROFILE_SPEC = importlib.util.spec_from_file_location('wp21_profiles', ROOT / 'scripts/kubeflow_profiles.py')
PROFILES = importlib.util.module_from_spec(PROFILE_SPEC)
PROFILE_SPEC.loader.exec_module(PROFILES)
DEFAULTS = dict(ENV_NAME='wp21', CONT_NAME='ml_dev', CONT_LOC='harbor', PROJECT_FOLDER='', PROJECT_NAME='',
                SAMPLE_PATH='', SAMPLE_NAME='', SAMPLE_EOS='no', TEST_FOLDER='', TEST_PACKAGE='',
                KRB_ACCOUNT='', KRB_PASSWORD='', KUBEFLOW_FILE='no', JUPYTER_PORT='8888', WP21_GPU='auto',
                EOS_PATH='/eos/project/a/atlas-ngt-wp21/apptainer_containers',
                EOS_MGM_URL='root://eosproject.cern.ch')
DEFAULT_LIFETIME = '1d'
OPTIONAL = {'KUBEFLOW_LIFETIME', 'REGISTRY_IMAGE_PATH', 'WP21_SIF_FILE', 'EOS_PATH', 'EOS_MGM_URL', 'KUBEFLOW_NAMESPACE',
            'KUBEFLOW_KRB_SECRET', 'KUBEFLOW_IMAGE_PULL_SECRET', 'KUBEFLOW_GPU_COUNT'} | PROFILES.PROFILE_KEYS
PATHS    = {'PROJECT_FOLDER', 'SAMPLE_PATH', 'TEST_FOLDER', 'KRB_PASSWORD', 'WP21_SIF_FILE'}


def normalize(filename):
    """Read a config without inheriting a previous session's launcher variables.

    Relative local paths are resolved against config.yml's directory. $HOME and
    other host variables can be used in paths; shell expressions are never run.
    """
    filename = Path(filename).resolve()
    document = yaml.safe_load(filename.read_text())
    exports  = document.get('exports') if isinstance(document, dict) else None
    if not isinstance(exports, dict):
        raise ValueError('config.yml requires an exports mapping')
    unknown = set(exports) - set(DEFAULTS) - OPTIONAL
    if unknown:
        raise ValueError(f'Unknown launcher settings: {sorted(unknown)}')
    values = dict(DEFAULTS)
    for key, value in exports.items():
        if not isinstance(value, (str, int, bool, type(None))) and not (key == 'KUBEFLOW_GPU_COUNT' and isinstance(value, float)):
            raise ValueError(f'{key} must be a scalar value')
        values[key] = '' if value is None else ('yes' if value is True else 'no' if value is False else str(value).strip())
    values['PROJECT_FOLDER'] = values['PROJECT_FOLDER'] or str(filename.parent)
    for key in PATHS:
        if not values.get(key):
            continue
        if key == 'SAMPLE_PATH' and values['SAMPLE_EOS'] == 'yes':
            continue
        path        = Path(os.path.expandvars(os.path.expanduser(values[key])))
        values[key] = str(path if path.is_absolute() else filename.parent / path)
    for key in ('PROJECT_NAME', 'TEST_PACKAGE', 'SAMPLE_NAME'):
        value = values[key]
        if value and (Path(value).name != value or value in ('.', '..')):
            raise ValueError(f'{key} must be a basename; put its parent directory in the folder setting')
    for key in ('SAMPLE_EOS', 'KUBEFLOW_FILE'):
        if values[key] not in ('yes', 'no'):
            raise ValueError(f'{key} must be yes or no')
    if values['WP21_GPU'] not in ('yes', 'no', 'auto'):
        raise ValueError('WP21_GPU must be yes, no or auto')
    if values['CONT_LOC'] not in ('harbor', 'custom', 'cvmfs'):
        raise ValueError('CONT_LOC must be harbor, custom or cvmfs')
    BUILDER.launch_settings(values, check_paths=False)
    if values['KUBEFLOW_FILE'] == 'yes' and values.get('KUBEFLOW_DEVICE'):
        PROFILES.resources(values)
    return values


def validate_lifetime(value):
    match = re.fullmatch(r'([1-9][0-9]{0,2})([hd])', value)
    if not match or int(match[1]) > (168 if match[2] == 'h' else 7):
        raise ValueError('Use a Kubeflow lifetime of 1h–168h or 1d–7d, e.g. 10h or 3d')
    return value


def kubeflow_manifest(values, arguments=None):
    """Generate a Pod using CERN's mount-eos/mount-cvmfs admission integration.

    Shared EOS paths are linked to the exact local runtime targets before the
    image entrypoint runs. Passwords use a Kubernetes Secret, never a host file
    embedded in YAML. The cluster supplies mounted storage and its ACLs.
    """
    binds, env, port = BUILDER.launch_settings(values, check_paths=False)
    name            = re.sub('[^a-z0-9-]', '-', values['ENV_NAME'].lower()).strip('-')
    if not name or len(name) > 59:
        raise ValueError('ENV_NAME must produce a Kubernetes name of 1–59 characters')
    links = ['set -eu']
    for source, target, _ in binds:
        if target == '/secrets/password.pass':
            if not values.get('KUBEFLOW_KRB_SECRET'):
                raise ValueError('Set KUBEFLOW_KRB_SECRET when using KRB_PASSWORD with Kubeflow')
            continue
        if not (source.startswith('/eos/') or source.startswith('/cvmfs/')):
            raise ValueError(f'NGT Kubeflow needs a shared /eos or /cvmfs path, not {source}')
        links += [f'test -e {shlex.quote(source)}', f'mkdir -p {shlex.quote(str(Path(target).parent))}',
                  f'if [ -d {shlex.quote(target)} ] && [ ! -L {shlex.quote(target)} ]; then rmdir {shlex.quote(target)}; fi',
                  f'ln -sfn {shlex.quote(source)} {shlex.quote(target)}']
    links += ['exec /usr/local/bin/entrypoint.sh "$@"']
    container = dict(name='container', image=BUILDER.image(values),
                     command=['bash', '-c'], args=['\n'.join(links), 'wp21-start', *(arguments or ['sleep', 'infinity'])],
                     env=[dict(name=key, value=value) for key, value in env.items()],
                     ports=[dict(containerPort=int(port))], securityContext={'runAsUser': 0})
    spec = dict(containers=[container], restartPolicy='Never')
    if values.get('KUBEFLOW_DEVICE'):
        placement, requested = PROFILES.resources(values)
        spec.update(placement)
        if requested:
            container['resources'] = requested
    else:
        # Preserve existing whole-GPU configs until explicitly updated.
        gpu_count = int(values.get('KUBEFLOW_GPU_COUNT') or ('0' if values['WP21_GPU'] == 'no' else '1'))
        if gpu_count < 0:
            raise ValueError('KUBEFLOW_GPU_COUNT must be nonnegative')
        if gpu_count:
            container['resources'] = {'limits': {'nvidia.com/gpu': gpu_count}}
    if values.get('KUBEFLOW_KRB_SECRET'):
        spec['volumes'] = [dict(name='kerberos', secret={'secretName': values['KUBEFLOW_KRB_SECRET'],
                            'items': [{'key': 'password.pass', 'path': 'password.pass'}]})]
        container['volumeMounts'] = [dict(name='kerberos', mountPath='/secrets', readOnly=True)]
    if values.get('KUBEFLOW_IMAGE_PULL_SECRET'):
        spec['imagePullSecrets'] = [{'name': values['KUBEFLOW_IMAGE_PULL_SECRET']}]
    metadata = dict(name=name + '-pod', labels={'mount-eos': 'true', 'mount-afs': 'false', 'mount-cvmfs': 'true'})
    metadata['labels']['lifetime'] = validate_lifetime(values.get('KUBEFLOW_LIFETIME') or DEFAULT_LIFETIME)
    if values.get('KUBEFLOW_NAMESPACE'):
        metadata['namespace'] = values['KUBEFLOW_NAMESPACE']
    return dict(apiVersion='v1', kind='Pod', metadata=metadata, spec=spec)


def prepare(filename, state):
    """Write private session exports and optional Pod manifest; no external actions."""
    values = normalize(filename)
    state  = Path(state)
    state.mkdir(parents=True, exist_ok=True)
    config = state / 'config.yml'
    config.write_text(yaml.safe_dump({'exports': values}, sort_keys=False))
    (state / 'source_config').write_text(str(Path(filename).resolve()) + '\n')
    (state / 'keys').write_text('\n'.join(sorted(set(DEFAULTS) | OPTIONAL)) + '\n')
    (state / 'exports.sh').write_text(''.join(f'export {key}={shlex.quote(value)}\n' for key, value in values.items()))
    if values['KUBEFLOW_FILE'] == 'yes':
        (state / 'kubeflow.yaml').write_text(yaml.safe_dump(kubeflow_manifest(values), sort_keys=False))
    else:
        (state / 'kubeflow.yaml').unlink(missing_ok=True)
    return values


def check(values):
    """Report host tools, all configured input paths, EOS mount and selected SIF."""
    ready = True
    for tool in ('docker', 'apptainer', 'kubectl'):
        print(f'{tool}: {shutil.which(tool) or "not installed (required only for this runtime)"}')
    for key in sorted(PATHS | {'EOS_PATH'}):
        value = values.get(key)
        if not value or key == 'WP21_SIF_FILE' or (key == 'SAMPLE_PATH' and values['SAMPLE_EOS'] == 'yes'):
            continue
        exists = Path(value).exists()
        print(f'{"OK" if exists else "MISSING"}: {key}={value}')
        ready = ready and exists
    binds, _, _ = BUILDER.launch_settings(values, check_paths=False)
    for source, target, _ in binds:
        exists = Path(source).exists()
        print(f'{"OK" if exists else "MISSING"}: {source} -> {target}')
        ready = ready and exists
    if values['SAMPLE_EOS'] == 'yes':
        sample = values['SAMPLE_PATH']
        if '/eos/' not in sample:
            sample = '/eos/project/a/atlas-ngt-wp21/samples/' + sample
        sample = Path(sample) / values['SAMPLE_NAME']
        exists = sample.exists()
        print(f'{"OK" if exists else "NOT VISIBLE LOCALLY"}: EOS sample {sample}')
        ready = ready and exists
    spec   = importlib.util.spec_from_file_location('wp21_eos_mount', ROOT / 'docker/common/eos_mount.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    mount  = module.covering_eos_mount(values.get('EOS_PATH') or '/eos', Path('/proc/self/mountinfo').read_text())
    print('EOS mount: ' + (mount or 'not present; EOS access was not verified'))
    selected = BUILDER.sif(values)
    exists   = Path(selected).is_dir() if values['CONT_LOC'] == 'cvmfs' else Path(selected).is_file()
    print(f'{"OK" if exists else "MISSING"}: Apptainer image {selected}')
    print(f'Docker image: {BUILDER.image(values) if values["CONT_LOC"] != "cvmfs" else "CVMFS-only configuration"}')
    if values['KUBEFLOW_FILE'] == 'yes':
        kubeflow_manifest(values)
        print('Kubeflow: manifest configuration valid; cluster mounts and permissions need server-side verification.')
    return 0 if ready and exists else 1


def kube(action, values, state, arguments):
    """Manage the configured Pod using kubectl; no operation runs during setup."""
    if values['KUBEFLOW_FILE'] != 'yes':
        raise ValueError('Enable KUBEFLOW_FILE: yes in config.yml first')
    if action == 'run' and arguments:
        option, separator, duration = arguments[0].partition('=')
        if option == '--lifetime':
            if not separator:
                if len(arguments) < 2:
                    raise ValueError('--lifetime requires a duration, e.g. 10h')
                duration = arguments[1]
            values    = dict(values, KUBEFLOW_LIFETIME=validate_lifetime(duration))
            arguments = arguments[1 if separator else 2:]
            if arguments[:1] == ['--']:
                arguments = arguments[1:]
    manifest = kubeflow_manifest(values, arguments if action == 'run' else None)
    path     = Path(state) / 'kubeflow.yaml'
    base     = ['kubectl']
    if values.get('KUBEFLOW_NAMESPACE'):
        base += ['--namespace', values['KUBEFLOW_NAMESPACE']]
    pod  = manifest['metadata']['name']
    port = values['JUPYTER_PORT']
    if action == 'run':
        path.write_text(yaml.safe_dump(manifest, sort_keys=False))
        command = base + ['apply', '-f', str(path)]
    else:
        commands = {'delete': ['delete', 'pod', pod], 'status': ['get', 'pod', pod],
                    'logs': ['logs', pod, '-c', 'container'],
                    'errors': ['logs', pod, '-c', 'container', '--previous'],
                    'shell': ['exec', '-it', pod, '-c', 'container', '--', 'bash', '-i'],
                    'connect': ['exec', '-it', pod, '-c', 'container', '--', 'bash', '-i'],
                    'forward': ['port-forward', 'pod/' + pod, f'{port}:{port}']}
        command = base + commands[action] + arguments
    return subprocess.run(command).returncode


def main():
    """CLI backend for wp21 check and Kubeflow commands."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', required=True)
    parser.add_argument('action', choices=('check', 'run', 'delete', 'status', 'logs', 'errors', 'shell', 'connect', 'forward'))
    parser.add_argument('arguments', nargs=argparse.REMAINDER)
    args   = parser.parse_args()
    try:
        values = yaml.safe_load((Path(args.state) / 'config.yml').read_text())['exports']
        return check(values) if args.action == 'check' else kube(args.action, values, args.state, args.arguments)
    except (OSError, ValueError, yaml.YAMLError) as error:
        print(f'wp21: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
