"""Protect the complete interactive setup contract and dated configuration files."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml

from scripts.workspace import BUILDER

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('wp21_setup_prompts', ROOT / 'setup.py')
SETUP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SETUP)


class SetupPromptTests(unittest.TestCase):
    """Exercise original inputs, optional values and safe YAML persistence."""

    def test_original_inputs_and_optional_test_directory_are_prompted_and_retained(self):
        original = {'ENV_NAME', 'CONT_NAME', 'CONT_LOC', 'SAMPLE_PATH', 'SAMPLE_NAME',
                    'SAMPLE_EOS', 'PROJECT_FOLDER', 'PROJECT_NAME', 'TEST_FOLDER',
                    'TEST_PACKAGE', 'KRB_ACCOUNT', 'KRB_PASSWORD', 'KUBEFLOW_FILE', 'JUPYTER_PORT'}
        answers = dict(ENV_NAME='jetSeeding', TEST_FOLDER='/tmp/test tools', TEST_PACKAGE='wp21_train',
                       JUPYTER_PORT='8899', KRB_ACCOUNT='service-account', KRB_PASSWORD='/tmp/password.pass')
        asked   = []

        def answer(prompt):
            key = prompt.split(' — ', 1)[0]
            asked.append(key)
            return answers.get(key, '')

        with patch('builtins.input', side_effect=answer):
            values = SETUP.prompt_config()
        self.assertTrue(original.issubset(asked))
        for key, value in answers.items():
            self.assertEqual(values[key], value)
        for key in ('KUBEFLOW_LIFETIME', 'KUBEFLOW_NAMESPACE', 'KUBEFLOW_KRB_SECRET', 'KUBEFLOW_IMAGE_PULL_SECRET', 'KUBEFLOW_GPU_COUNT'):
            self.assertNotIn(key, asked)
            self.assertNotIn(key, values)
        for key in ('REGISTRY_IMAGE_PATH', 'WP21_SIF_FILE', 'EOS_PATH', 'EOS_MGM_URL', 'WP21_GPU'):
            self.assertNotIn(key, asked)
        self.assertEqual(values['EOS_PATH'], '/eos/project/a/atlas-ngt-wp21/apptainer_containers')
        self.assertEqual(values['EOS_MGM_URL'], 'root://eosproject.cern.ch')
        binds, env, port = BUILDER.launch_settings(values, check_paths=False)
        self.assertIn(('/tmp/test tools/wp21_train', '/workspace/testDir', False), binds)
        self.assertEqual((env['JPORT'], port), ('8899', '8899'))

    def test_kubeflow_optional_settings_are_offered_when_enabled(self):
        asked = []

        def answer(prompt):
            key = prompt.split(' — ', 1)[0]
            asked.append(key)
            return {'KUBEFLOW_FILE': 'yes', 'KUBEFLOW_SELECTOR_KEY': 'example.org/model'}.get(key, '')

        with patch('builtins.input', side_effect=answer):
            SETUP.prompt_config()
        for key in ('KUBEFLOW_LIFETIME', 'KUBEFLOW_NAMESPACE', 'KUBEFLOW_KRB_SECRET', 'KUBEFLOW_IMAGE_PULL_SECRET', 'KUBEFLOW_GPU_COUNT'):
            self.assertIn(key, asked)

    def test_lifetime_reprompts_before_saving(self):
        durations = iter(('8d', '10h'))

        def answer(prompt):
            if prompt.startswith('KUBEFLOW_LIFETIME '):
                return next(durations)
            return 'yes' if prompt.startswith('KUBEFLOW_FILE ') else ''

        with patch('builtins.input', side_effect=answer), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(SETUP.prompt_config()['KUBEFLOW_LIFETIME'], '10h')

    def test_invalid_port_is_reprompted(self):
        ports = iter(('70000', 'not-a-port', '9000'))
        with patch('builtins.input', side_effect=lambda p: next(ports) if p.startswith('JUPYTER_PORT ') else ''), \
                contextlib.redirect_stdout(io.StringIO()):
            values = SETUP.prompt_config()
        self.assertEqual(values['JUPYTER_PORT'], '9000')

    def test_default_filename_contains_env_and_date_and_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            previous = os.getcwd()
            try:
                os.chdir(folder)
                values = dict(SETUP.DEFAULTS, ENV_NAME='jetSeeding', TEST_FOLDER='/tmp/tools',
                              TEST_PACKAGE='train', JUPYTER_PORT='8899')
                with patch('builtins.input', return_value=''), contextlib.redirect_stdout(io.StringIO()):
                    filename = Path(SETUP.save_config(values))
                self.assertRegex(filename.name, r'^jetSeeding_\d{4}-\d{2}-\d{2}\.yml$')
                saved = yaml.safe_load(filename.read_text())
                self.assertEqual(saved['exports'], values)
                self.assertTrue({'DEV_USER', 'DEV_EMAIL', 'CREATED', 'TIME_ZONE', 'HOSTNAME', 'SHELL'} <= saved['metadata'].keys())
                before = filename.read_text()
                with patch('builtins.input', return_value=str(filename)), self.assertRaises(FileExistsError):
                    SETUP.save_config(dict(values, JUPYTER_PORT='9999'))
                self.assertEqual(filename.read_text(), before)
            finally:
                os.chdir(previous)


class UpdateConfigTests(unittest.TestCase):
    def test_update_retains_paths_metadata_and_unprompted_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.yml'
            document = {'exports': {'ENV_NAME': 'existing', 'PROJECT_FOLDER': './models',
                                    'JUPYTER_PORT': 8899, 'WP21_GPU': 'no',
                                    'SAMPLE_NAME': 'old', 'EOS_MGM_URL': 'root://custom'},
                        'metadata': {'owner': 'someone'}, 'notes': 'keep me'}
            path.write_text(yaml.safe_dump(document))
            answers = {'JUPYTER_PORT': '9001', 'SAMPLE_NAME': '!clear'}
            with patch('builtins.input', side_effect=lambda p: answers.get(p.split(' — ')[0], '')):
                SETUP.update_config(path)
            saved = yaml.safe_load(path.read_text())
            self.assertEqual(saved['metadata'], document['metadata'])
            self.assertEqual(saved['notes'], 'keep me')
            self.assertEqual(saved['exports']['PROJECT_FOLDER'], './models')
            self.assertEqual(saved['exports']['JUPYTER_PORT'], '9001')
            self.assertEqual(saved['exports']['SAMPLE_NAME'], '')
            self.assertEqual(saved['exports']['EOS_MGM_URL'], 'root://custom')
            self.assertEqual(saved['exports']['WP21_GPU'], 'no')

    def test_invalid_update_preserves_file_and_cleans_temporary_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.yml'
            path.write_text('exports: {ENV_NAME: existing}\n')
            before = path.read_text()
            with patch.object(SETUP, 'prompt_config', return_value=dict(SETUP.DEFAULTS, CONT_LOC='invalid')):
                with self.assertRaises(ValueError):
                    SETUP.update_config(path)
            self.assertEqual(path.read_text(), before)
            self.assertEqual(list(Path(folder).iterdir()), [path])

    def test_cancel_preserves_original(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.yml'
            path.write_text('exports: {ENV_NAME: existing}\n')
            before = path.read_text()
            with patch('builtins.input', side_effect=EOFError):
                with self.assertRaises(EOFError):
                    SETUP.update_config(path)
            self.assertEqual(path.read_text(), before)
