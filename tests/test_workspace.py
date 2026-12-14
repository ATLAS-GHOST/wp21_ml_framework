"""Check launcher parity and cleanup using mocks; no containers are launched."""
import importlib.util
import contextlib
import io
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('workspace', ROOT / 'scripts/workspace.py')
WS   = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WS)


class WorkspaceTests(unittest.TestCase):
    """Cover path normalization, Pod settings, shell restoration and command routing."""

    def test_relative_paths_use_config_directory_and_isolate_old_exports(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, CONT_NAME='old-image'):
            path = Path(folder) / 'config.yml'
            path.write_text('exports:\n  PROJECT_FOLDER: ./models\n  PROJECT_NAME: example\n')
            values = WS.normalize(path)
            self.assertEqual(values['CONT_NAME'], 'ml_dev')
            binds, _, _ = WS.BUILDER.launch_settings(values, check_paths=False)
            self.assertEqual(binds[0][0], folder + '/models/example')
            path.write_text('exports:\n  PATH: /other/bin\n')
            with self.assertRaisesRegex(ValueError, 'Unknown'):
                WS.normalize(path)

    def test_kubeflow_keeps_image_paths_env_and_entrypoint_order(self):
        values = dict(WS.DEFAULTS, ENV_NAME='MyProject', PROJECT_FOLDER='/eos/project/code',
                      PROJECT_NAME='model', SAMPLE_PATH='/eos/project/data', SAMPLE_NAME='sample.npz',
                      TEST_FOLDER='/eos/project/tools', TEST_PACKAGE='train', WP21_GPU='no')
        manifest = WS.kubeflow_manifest(values, ['python', '/workspace/workDir/main.py'])
        container = manifest['spec']['containers'][0]
        binds, env, _ = WS.BUILDER.launch_settings(values, check_paths=False)
        self.assertEqual(container['image'], WS.BUILDER.image(values))
        self.assertEqual({v['name']: v['value'] for v in container['env']}, env)
        script = container['args'][0]
        for source, target, _ in binds:
            self.assertIn(f'ln -sfn {shlex.quote(source)} {shlex.quote(target)}', script)
        self.assertTrue(script.endswith('exec /usr/local/bin/entrypoint.sh "$@"'))
        self.assertEqual(container['args'][-2:], ['python', '/workspace/workDir/main.py'])
        self.assertNotIn('nodeSelector', manifest['spec'])
        self.assertNotIn('resources', container)
        self.assertNotIn('enable_gpu', script)
        with self.assertRaisesRegex(ValueError, 'shared'):
            WS.kubeflow_manifest(dict(values, PROJECT_FOLDER='/home/local'))

    def test_kubeflow_password_uses_secret_and_never_host_contents(self):
        values = dict(WS.DEFAULTS, PROJECT_FOLDER='/eos/project/code', KRB_PASSWORD='/home/user/password.pass',
                      KUBEFLOW_KRB_SECRET='cern-account', KUBEFLOW_NAMESPACE='user-ns')
        manifest = WS.kubeflow_manifest(values)
        self.assertEqual(manifest['spec']['volumes'][0]['secret']['secretName'], 'cern-account')
        self.assertNotIn('/home/user/password.pass', json.dumps(manifest))
        self.assertEqual(manifest['metadata']['namespace'], 'user-ns')

    def test_setup_clean_restore_and_switch_configs_in_same_shell(self):
        with tempfile.TemporaryDirectory() as folder:
            first  = Path(folder) / 'first.yml'
            second = Path(folder) / 'second.yml'
            first.write_text(yaml.safe_dump({'exports': {'ENV_NAME': 'first', 'PROJECT_FOLDER': folder}}))
            second.write_text(yaml.safe_dump({'exports': {'ENV_NAME': 'second', 'PROJECT_FOLDER': folder}}))
            script = '''set -eu
export ENV_NAME=original
original_path=$PATH
drun() { echo previous-command; }
source "$1/setup.sh" "$2"
first_state=$WP21_SESSION_DIR
[[ $ENV_NAME == first ]]
wp21 help >/dev/null
dbuild() { [[ $1 == --no-cache ]]; }
wp21 build docker --no-cache
export PATH="$PATH:/tmp/wp21-first-session"
source "$1/setup.sh" "$3"
[[ $ENV_NAME == second && ! -e $first_state ]]
second_state=$WP21_SESSION_DIR
[[ $PATH == "$original_path" ]]
export PATH="$PATH:/tmp/wp21-second-session"
wp21 clean
[[ $ENV_NAME == original && $PATH == "$original_path" && ! -e $second_state ]]
[[ -z ${WP21_BUILDER_CONFIG+x} && -z ${FRAMEWORK_DIR+x} ]]
[[ $(drun) == previous-command ]]
! declare -F wp21
! declare -F abuild
! declare -F kerror
! declare -F kstop
'''
            env = dict(os.environ)
            for name in ('FRAMEWORK_DIR', 'WP21_BUILDER_CONFIG', 'WP21_SESSION_DIR', 'BASH_ENV'):
                env.pop(name, None)
            subprocess.run(['bash', '-c', script, 'bash', str(ROOT), str(first), str(second)],
                           env=env, capture_output=True, text=True, check=True)

    def test_lifetime_override_is_per_launch(self):
        values = dict(WS.DEFAULTS, PROJECT_FOLDER='/eos/project/code', KUBEFLOW_FILE='yes')
        self.assertEqual(WS.kubeflow_manifest(values)['metadata']['labels']['lifetime'], '1d')
        values['KUBEFLOW_LIFETIME'] = '3d'
        command = ['python', 'train.py', '--lifetime', 'application-option']
        with tempfile.TemporaryDirectory() as folder, patch.object(WS.subprocess, 'run') as run:
            for options, expected in [(['--lifetime', '10h'], '10h'), (['--lifetime=7d'], '7d'), ([], '3d')]:
                WS.kube('run', values, folder, options + command)
                pod = yaml.safe_load((Path(folder) / 'kubeflow.yaml').read_text())
                self.assertEqual(pod['metadata']['labels']['lifetime'], expected)
                self.assertEqual(pod['spec']['containers'][0]['args'][1:], ['wp21-start', *command])
            run.reset_mock()
            for invalid in ('8d', '169h', '0h', '1.5d', '10', ''):
                with self.assertRaisesRegex(ValueError, 'lifetime'):
                    WS.kube('run', values, folder, ['--lifetime', invalid])
            with self.assertRaisesRegex(ValueError, 'lifetime'):
                WS.kube('run', values, folder, ['--lifetime'])
            run.assert_not_called()

    def test_kube_dispatches_named_pod_in_namespace(self):
        values = dict(WS.DEFAULTS, PROJECT_FOLDER='/eos/project/code', KUBEFLOW_FILE='yes',
                      KUBEFLOW_NAMESPACE='my-ns')
        with tempfile.TemporaryDirectory() as folder, patch.object(WS.subprocess, 'run') as run:
            run.return_value.returncode = 0
            self.assertEqual(WS.kube('delete', values, folder, []), 0)
            self.assertEqual(run.call_args.args[0], ['kubectl', '--namespace', 'my-ns', 'delete', 'pod', 'wp21-pod'])
            WS.kube('errors', values, folder, ['--tail=20'])
            self.assertEqual(run.call_args.args[0], ['kubectl', '--namespace', 'my-ns', 'logs', 'wp21-pod',
                                                   '-c', 'container', '--previous', '--tail=20'])

    def test_invalid_setup_does_not_exit_calling_shell(self):
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(['bash', '-c', 'source "$1/setup.sh" "$2/missing"; echo shell-alive',
                                     'bash', str(ROOT), folder], capture_output=True, text=True)
            self.assertIn('shell-alive', result.stdout)

    def test_check_reports_paths_sif_and_eos_without_launching_tools(self):
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / 'ml_dev.sif'
            image.touch()
            values = dict(WS.DEFAULTS, PROJECT_FOLDER=folder, SAMPLE_PATH=folder,
                          WP21_SIF_FILE=str(image), EOS_PATH=folder)
            output = io.StringIO()
            with patch.object(WS.shutil, 'which', return_value=None), \
                    patch.object(WS.subprocess, 'run') as run, contextlib.redirect_stdout(output):
                self.assertEqual(WS.check(values), 0)
                values['TEST_FOLDER'] = folder + '/missing-parent'
                self.assertEqual(WS.check(values), 1)
                run.assert_not_called()
            self.assertIn('EOS mount:', output.getvalue())
            self.assertIn('MISSING: TEST_FOLDER=', output.getvalue())


    def test_error_and_delete_cli_aliases_route_to_kubeflow(self):
        script = r'''set -eu
export FRAMEWORK_DIR="$1" WP21_SESSION_DIR=/tmp/test-session
source "$1/scripts/wp21.sh"
python3() { printf '%s\n' "$@"; }
[[ $(wp21 error kubeflow --tail=20) == *$'errors\n--tail=20' ]]
[[ $(wp21 errors kubeflow) == *errors ]]
[[ $(kerror --tail=20) == *$'errors\n--tail=20' ]]
[[ $(wp21 delete kubeflow) == *delete ]]
[[ $(wp21 stop kubeflow) == *delete ]]
[[ $(kstop) == *delete ]]
'''
        subprocess.run(['bash', '-c', script, 'bash', str(ROOT)], check=True, capture_output=True, text=True)

    def test_make_apptainer_delegates_to_same_abuild_with_literal_arguments(self):
        script = r'''set -eu
source "$1/scripts/wp21.sh"
abuild() { printf '%s\n' "$@"; }
made=$(wp21 make apptainer --sif-file '/tmp/model with spaces.sif' --force)
built=$(wp21 build apptainer --sif-file '/tmp/model with spaces.sif' --force)
[[ "$made" == "$built" ]]
[[ "$made" == $'--sif-file\n/tmp/model with spaces.sif\n--force' ]]
'''
        subprocess.run(['bash', '-c', script, 'bash', str(ROOT)], check=True, capture_output=True, text=True)

    def test_delete_docker_routes_literal_image_arguments(self):
        script = r'''set -eu
source "$1/scripts/wp21.sh"
_wp21_container() { printf '%s\n' "$@"; }
[[ $(wp21 delete docker) == ddelete ]]
[[ $(wp21 delete docker example.org/ml:old abc123) == $'ddelete\nexample.org/ml:old\nabc123' ]]
'''
        subprocess.run(['bash', '-c', script, 'bash', str(ROOT)], check=True, capture_output=True, text=True)


class UpdateSessionTests(unittest.TestCase):
    def test_update_refreshes_session_and_clean_restores_original_exports(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / 'config.yml'
            config.write_text(yaml.safe_dump({'exports': {'ENV_NAME': 'before', 'PROJECT_FOLDER': folder}}))
            script = r'''set -eu
export ENV_NAME=original
export KUBEFLOW_NAMESPACE=original-ns
source "$1/setup.sh" "$2" >/dev/null
wp21 update config < <(printf 'after\n'; for i in {1..60}; do printf '\n'; done)
[[ $ENV_NAME == after ]]
[[ $(cat "$WP21_SESSION_DIR/source_config") == "$2" ]]
wp21 clean
[[ $ENV_NAME == original && $KUBEFLOW_NAMESPACE == original-ns ]]
'''
            subprocess.run(['bash', '-c', script, 'bash', str(ROOT), str(config)],
                           check=True, capture_output=True, text=True)
