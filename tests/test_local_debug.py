"""Local conversion/synthesis never require MLflow or alter source artifacts."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import convert
import synthesis
import synthesis_tcl
from run_records import write_params


class LocalDebugTests(unittest.TestCase):
    def source(self, root):
        source = root / 'out'
        source.mkdir()
        (source / 'winner.keras').write_text('test model')
        write_params(source / 'params.yml', {'data': {}, 'meta': {
            'conversion': {'part': 'part', 'precision': 'fixed'},
            'alkaid': {'enabled': True, 'latency_cutoffs': [3]}}})
        return source

    def adapter(self):
        mock = Mock()
        def run(model, bundle, options):
            self.assertTrue(Path(model).is_file())
            self.assertEqual(options['adapter'], 'alkaid')
            self.assertNotIn('precision', options)
            (bundle / 'design').mkdir()
            return {'build_dir': 'design', 'synthesis_backend': 'vivado', 'settings': {}}
        mock.convert.side_effect = run
        return mock

    def test_local_conversion_and_synthesis_without_mlflow(self):
        with tempfile.TemporaryDirectory() as folder:
            source = self.source(Path(folder))
            bundle = source / 'conversion/alkaid'
            original = (source / 'params.yml').read_text()
            with patch.dict(sys.modules, {'mlflow': None}), patch.object(convert, 'adapter', return_value=self.adapter()), \
                 patch.object(convert, 'environment'), patch.object(sys, 'argv', ['convert.py', '--debug', '--backend', 'alkaid', '--input-dir', str(source)]):
                convert.main()
            manifest = json.loads((bundle / 'manifest.json').read_text())
            self.assertEqual(manifest['mode'], 'debug')
            self.assertTrue(manifest['run_id'].startswith('local-'))
            self.assertFalse((bundle / 'run.env').exists())
            self.assertEqual((source / 'params.yml').read_text(), original)
            backend = Mock()
            backend.synthesize.return_value = {'LUT': 5}
            with patch.dict(sys.modules, {'mlflow': None}), patch.object(synthesis_tcl, 'adapter', return_value=backend), \
                 patch.object(sys, 'argv', ['synthesis.py', '--debug', '--bundle', str(bundle)]):
                synthesis.main()
            self.assertEqual(json.loads((bundle / 'synthesis-results.json').read_text()), {'LUT': 5})
            self.assertTrue((bundle / 'synthesis-complete.json').is_file())
            with self.assertRaisesRegex(ValueError, 'debug'):
                synthesis.execute(bundle, manifest['run_id'], Mock())

    def test_missing_model_and_existing_bundle_are_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            source = self.source(Path(folder))
            bundle = source / 'conversion/alkaid'
            bundle.mkdir(parents=True)
            (bundle / 'keep').write_text('keep')
            with self.assertRaises(FileExistsError):
                convert.execute_local(source, 'alkaid', bundle)
            self.assertEqual((bundle / 'keep').read_text(), 'keep')
            (source / 'winner.keras').unlink()
            with self.assertRaisesRegex(FileNotFoundError, 'finalized winner'):
                convert.execute_local(source, 'alkaid', source / 'other')
            self.assertFalse((source / 'other').exists())

    def test_disabled_alkaid_skips_both_stages(self):
        with tempfile.TemporaryDirectory() as folder:
            source = self.source(Path(folder))
            write_params(source / 'params.yml', {'data': {}, 'meta': {'alkaid': {'enabled': False}}})
            bundle = source / 'conversion/alkaid'
            with patch.object(convert, 'adapter') as adapter:
                self.assertIsNone(convert.execute_local(source, 'alkaid', bundle))
                adapter.assert_not_called()
            with patch.object(synthesis_tcl, 'adapter') as adapter:
                synthesis_tcl.execute(bundle)
                adapter.assert_not_called()

    def test_synthesis_failure_does_not_leave_success_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            bundle = Path(folder)
            (bundle / 'design').mkdir()
            (bundle / 'manifest.json').write_text(json.dumps({'schema_version': 1, 'run_id': 'local-test',
                'build_dir': 'design', 'synthesis_backend': 'vivado', 'mode': 'debug'}))
            (bundle / 'synthesis-complete.json').write_text('{}')
            backend = Mock()
            backend.synthesize.side_effect = RuntimeError('vendor failure')
            with patch.object(synthesis_tcl, 'adapter', return_value=backend), self.assertRaises(RuntimeError):
                synthesis_tcl.execute(bundle)
            self.assertFalse((bundle / 'synthesis-complete.json').exists())
