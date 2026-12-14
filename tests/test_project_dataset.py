"""Project dataset entry points are independent of the storage format."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from project_dataset import load_dataset


class ProjectDatasetTests(unittest.TestCase):
    def test_class_receives_configuration_and_returns_reusable_dataset(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'dataset.py').write_text('''
class Dataset:
    def __init__(self, project_dir, meta, model_config):
        self.arguments = project_dir, meta, model_config
    def __call__(self):
        return 'training', 'validation'
    def get_train_array(self):
        return [[1, 2]]
''')
            meta = {'dataset_factory': 'dataset.py:Dataset'}
            model = {'inputs': {'features': {}}}
            dataset = load_dataset(root, meta, model)
            self.assertEqual(dataset.arguments, (root.resolve(), meta, model))
            self.assertEqual(dataset(), ('training', 'validation'))
            self.assertEqual(dataset(), ('training', 'validation'))
            self.assertEqual(dataset.get_train_array(), [[1, 2]])

    def test_legacy_factory_is_supported(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / 'dataset.py').write_text(
                "def make(project_dir, meta, model_config):\n    return lambda: ('train', 'val')\n")
            dataset = load_dataset(directory, {'dataset_factory': 'dataset.py:make'}, {})
            self.assertEqual(dataset(), ('train', 'val'))

    def test_missing_entry_point_fails_with_migration_hint(self):
        with self.assertRaisesRegex(ValueError, 'meta.dataset_factory'):
            load_dataset('.', {}, {})

    def test_noncallable_dataset_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / 'dataset.py').write_text(
                'def make(*args):\n    return object()\n')
            with self.assertRaisesRegex(TypeError, 'unbatched'):
                load_dataset(directory, {'dataset_factory': 'dataset.py:make'}, {})

    def test_entry_point_must_be_inside_project(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, 'inside project'):
                load_dataset(directory, {'dataset_factory': '../dataset.py:Dataset'}, {})
