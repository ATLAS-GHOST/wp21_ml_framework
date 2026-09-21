"""Exercise da4ml conversion contracts and multi-backend artifact publication."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from converters.da4ml import convert
from mlflow_synthesis_publish import publish_all
from run_records import write_params


class ThreeBackendTests(unittest.TestCase):
    """Check conversion stays separate from synthesis and publication preserves identity."""

    def test_da4ml_writes_rtl_without_fitting_or_synthesis(self):
        keras     = Mock()
        converter = Mock()
        trace     = Mock()
        codegen   = Mock()
        converter.trace_model.return_value = ('inputs', 'outputs')
        with tempfile.TemporaryDirectory() as folder, patch.dict(sys.modules, {
                'keras': keras, 'da4ml.converter': converter, 'da4ml.trace': trace, 'da4ml.codegen': codegen}):
            manifest = convert('winner.keras', Path(folder),
                               {'part': 'device', 'custom_objects_modules': [], 'inputs_kif': [1, 2, 6]})
            converter.trace_model.assert_called_once_with(keras.models.load_model.return_value, inputs_kif=(1, 2, 6))
            trace.comb_trace.assert_called_once_with('inputs', 'outputs')
            codegen.RTLModel.return_value.write.assert_called_once()
            keras.models.load_model.return_value.fit.assert_not_called()
            self.assertEqual(manifest['synthesis_backend'], 'vivado')
            self.assertEqual(codegen.RTLModel.call_args.kwargs['path'], Path(folder) / 'design')

    def bundle(self, root, name, parent='winner', complete=True):
        """Create a small completed bundle with distinguishable backend metrics."""
        folder = root / name
        folder.mkdir()
        (folder / 'design').mkdir()
        (folder / 'design/model.vhd').write_text('-- RTL')
        (folder / 'manifest.json').write_text(json.dumps(dict(schema_version=1, run_id=name + '-child',
              source_run_id=parent, converter=name, build_dir='design', synthesis_backend='vivado')))
        (folder / 'synthesis-environment.json').write_text('{}')
        write_params(folder / 'params.yml', {'meta': {}, 'data': {'winner_score': 0.98, 'synthesis': {'LUT': len(name)}}})
        if complete:
            (folder / 'synthesis-complete.json').write_text(json.dumps({'run_id': name + '-child', 'schema_version': 1}))
        return folder

    def test_all_models_and_separate_params_collected_on_winner(self):
        with tempfile.TemporaryDirectory() as folder:
            bundles = [self.bundle(Path(folder), name) for name in ('hls4ml', 'alkaid', 'da4ml')]
            client  = Mock()
            publish_all(bundles, 'winner', client)
            for bundle in bundles:
                client.log_artifacts.assert_any_call('winner', str(bundle), artifact_path='backends/' + bundle.name)
                client.log_artifact.assert_any_call(bundle.name + '-child', str(bundle / 'params.yml'))
            client.set_tag.assert_any_call('winner', 'pipeline.hardware_status', 'complete')
            self.assertFalse(any(call.args[:2] == ('winner', str(bundles[0] / 'params.yml'))
                                 for call in client.log_artifact.call_args_list))

    def test_incomplete_backend_does_not_prevent_other_publications(self):
        with tempfile.TemporaryDirectory() as folder:
            bundles = [self.bundle(Path(folder), name, complete=name != 'alkaid')
                       for name in ('hls4ml', 'alkaid', 'da4ml')]
            client = Mock()
            publish_all(bundles, 'winner', client)
            client.log_artifacts.assert_any_call('winner', str(bundles[2]), artifact_path='backends/da4ml')
            client.set_tag.assert_any_call('winner', 'pipeline.hardware_status', 'partial')
            self.assertFalse(any(call.kwargs.get('artifact_path') == 'backends/alkaid'
                                 for call in client.log_artifacts.call_args_list))

    def test_any_subset_of_completed_backends_can_be_published(self):
        from itertools import combinations
        names = ('hls4ml', 'alkaid', 'da4ml')
        for count in range(4):
            for available in combinations(names, count):
                with self.subTest(available=available), tempfile.TemporaryDirectory() as folder:
                    root    = Path(folder)
                    bundles = [self.bundle(root, name) if name in available else root / name for name in names]
                    client  = Mock()
                    publish_all(bundles, 'winner', client)
                    published = client.log_dict.call_args.args[1]
                    self.assertEqual({name for name, value in published.items()
                                      if value['status'] == 'published'}, set(available))

    def test_upload_error_fails_publication_but_other_backends_are_attempted(self):
        with tempfile.TemporaryDirectory() as folder:
            bundles = [self.bundle(Path(folder), name) for name in ('hls4ml', 'alkaid', 'da4ml')]
            client  = Mock()
            def upload(run_id, *args, **kwargs):
                if run_id == 'hls4ml-child':
                    raise RuntimeError('Upload failed')
            client.log_artifacts.side_effect = upload
            with self.assertRaisesRegex(RuntimeError, 'publication errors'):
                publish_all(bundles, 'winner', client)
            client.log_artifacts.assert_any_call('winner', str(bundles[2]), artifact_path='backends/da4ml')

    def test_failed_synthesis_prints_vendor_log_and_removes_completion(self):
        import io
        from contextlib import redirect_stdout
        from synthesis_tcl import execute
        with tempfile.TemporaryDirectory() as folder:
            bundle  = self.bundle(Path(folder), 'hls4ml')
            backend = Mock()
            backend.synthesize.side_effect = RuntimeError('Vendor command failed')
            (bundle / 'design/synthesis.log').write_text('ERROR: license unavailable\n')
            output = io.StringIO()
            with patch('synthesis_tcl.adapter', return_value=backend), redirect_stdout(output):
                with self.assertRaisesRegex(RuntimeError, 'Vendor command failed'):
                    execute(bundle)
            self.assertIn('ERROR: license unavailable', output.getvalue())
            self.assertFalse((bundle / 'synthesis-complete.json').exists())

    def test_foreign_winner_bundle_is_rejected_before_publication(self):
        with tempfile.TemporaryDirectory() as folder:
            bundle = self.bundle(Path(folder), 'da4ml', parent='other')
            client = Mock()
            with self.assertRaises(RuntimeError):
                publish_all([bundle], 'winner', client)
            client.log_artifacts.assert_not_called()

    def test_ci_routes_environments_and_preserves_parent_run_identity(self):
        jobs = {}
        for path in (ROOT / 'ci').glob('*.yml'):
            jobs.update(yaml.safe_load(path.read_text()))
        self.assertEqual(jobs['.common-ml-dev']['image'], 'registry.cern.ch/atlas-ngt-wp21/ml_dev:latest')
        for name, environment in [('train-stage', 'train-env'), ('mlflow-post-stage', 'mlflow-env'),
                                  ('mlflow-final-stage', 'mlflow-env')]:
            self.assertEqual(jobs[name]['variables']['WP21_TASK'], environment.removesuffix('-env'))
        for backend in ('hls4ml', 'alkaid', 'da4ml'):
            job = jobs[backend + '-stage']
            self.assertEqual(job['variables']['WP21_TASK'], backend)
            self.assertNotIn('reports', job['artifacts'])
        final = jobs['mlflow-final-stage']
        self.assertEqual(final['when'], 'always')
        self.assertNotIn('needs', final)
        self.assertEqual(len(final['dependencies']), 5)
        for job in jobs.values():
            for field in ('script', 'before_script'):
                if field in job:
                    self.assertTrue(all(isinstance(command, str) for command in job[field]))
