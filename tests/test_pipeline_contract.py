"""Test project extension points and routing without ML/GPU dependencies."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from mlflow_destination import destination
from project_objective import load_objective_factory


class RoutingTests(unittest.TestCase):
    def env(self, **extra):
        return {'CI': 'true', 'CI_PROJECT_PATH': 'wp21/framework',
                'CI_COMMIT_BRANCH': 'main', 'CI_PIPELINE_ID': '42', **extra}

    def test_branches_do_not_share_experiments(self):
        names = {destination(self.env(CI_COMMIT_BRANCH=b))[0]
                 for b in ['feature/a', 'feature-a', 'Feature-a', 'a%2Fb', 'a/b']}
        self.assertEqual(len(names), 5)

    def test_experiment_is_stable_between_runs(self):
        first = destination(self.env())
        second = destination(self.env(CI_PIPELINE_ID='43'))
        self.assertEqual(first[0], second[0])
        self.assertNotEqual(first[1], second[1])

    def test_merge_request_routes_to_source(self):
        name, _, tags = destination(self.env(
            CI_MERGE_REQUEST_SOURCE_BRANCH_NAME='feature',
            CI_MERGE_REQUEST_SOURCE_PROJECT_PATH='fork/framework'))
        self.assertIn('fork%2Fframework/branches/feature', name)
        self.assertEqual(tags['gitlab.ref'], 'feature')

    def test_tag_does_not_collide_with_branch(self):
        branch = destination(self.env())[0]
        tag = destination(self.env(CI_COMMIT_BRANCH='', CI_COMMIT_TAG='main'))[0]
        self.assertNotEqual(branch, tag)

    def test_ci_requires_source_ref(self):
        with self.assertRaises(ValueError):
            destination(self.env(CI_COMMIT_BRANCH=''))

    def test_local_explicit_experiment(self):
        self.assertEqual(destination({'MLFLOW_EXPERIMENT_NAME': 'manual'})[0], 'manual')


class ObjectiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'objective.py').write_text(
            'from types import SimpleNamespace\n'
            'def make_objective(ds, config):\n'
            '    return SimpleNamespace(name="custom_score", dataset=ds)\n')
        self.meta = {'objective': 'custom_score', 'direction': 'maximize',
                     'objective_factory': 'objective.py:make_objective'}

    def test_custom_metric_receives_validation_data(self):
        callback = load_objective_factory(self.root, self.meta)('validation', {})
        self.assertEqual(callback.dataset, 'validation')

    def test_config_only_factory_receives_no_validation_dataset(self):
        (self.root / 'objective.py').write_text(
            'from types import SimpleNamespace\n'
            'def make_objective(config):\n'
            '    return SimpleNamespace(name="custom_score", config=config)\n')
        config = {'inputs': {'jets': {}}}
        callback = load_objective_factory(self.root, self.meta)(object(), config)
        self.assertIs(callback.config, config)

    def test_type_error_from_user_factory_is_not_retried(self):
        (self.root / 'objective.py').write_text(
            'calls = 0\n'
            'def make_objective(config):\n'
            '    global calls\n'
            '    calls += 1\n'
            '    raise TypeError("user calculation failed")\n')
        factory = load_objective_factory(self.root, self.meta)
        with self.assertRaisesRegex(TypeError, 'user calculation failed'):
            factory(None, {})
        self.assertEqual(sys.modules['wp21_project_objective'].calls, 1)

    def test_invalid_objective_signature_is_rejected(self):
        (self.root / 'objective.py').write_text('def make_objective(): pass\n')
        with self.assertRaisesRegex(ValueError, 'Objective factory must accept'):
            load_objective_factory(self.root, self.meta)

    def test_metric_name_must_match_tuner(self):
        factory = load_objective_factory(self.root, {**self.meta, 'objective': 'typo'})
        with self.assertRaises(ValueError):
            factory(None, {})

    def test_required_settings(self):
        for key in ['objective', 'objective_factory', 'direction']:
            with self.subTest(key=key), self.assertRaises(ValueError):
                load_objective_factory(self.root, {k:v for k,v in self.meta.items() if k != key})

    def test_factory_must_be_callable_and_inside_project(self):
        for value in ['objective.py:missing', '../outside.py:factory']:
            with self.subTest(value=value), self.assertRaises(ValueError):
                load_objective_factory(self.root, {**self.meta, 'objective_factory': value})


if __name__ == '__main__':
    unittest.main()
