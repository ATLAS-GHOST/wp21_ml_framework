import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from run_records import metrics, publish_params, read_params, write_params, winner_metrics, snapshot, project_commit
from synthesis import execute
from synthesis_backends.vitis import parse_report


class RecordTests(unittest.TestCase):
    def test_metrics_preserve_names_and_flatten_resource_section(self):
        self.assertEqual(metrics({'score': 0.9, 'synthesis': {'LUT': 42}}),
                         {'score': 0.9, 'synthesis/LUT': 42.0})
        for value in [float('nan'), float('inf'), '42', True, [1]]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                metrics({'bad': value})

    def test_project_sha_is_preserved_as_tag_not_metric(self):
        with tempfile.TemporaryDirectory() as tmp:
            path   = Path(tmp) / 'params.yml'
            params = {'data': {'score': 0.9, 'project_commit_sha': 'a' * 40}, 'meta': {}}
            write_params(path, params)
            client = Mock()
            publish_params(client, 'run', path, step=1)
            self.assertEqual(read_params(path), params)
            client.set_tag.assert_called_once_with('run', 'project.commit_sha', 'a' * 40)
            client.log_metric.assert_called_once_with('run', 'score', 0.9, step=1)
            with self.assertRaises(ValueError):
                metrics({'project_commit_sha': 'not-a-sha'})

    def test_artifact_project_uses_framework_gitlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'project').mkdir()
            response = SimpleNamespace(returncode=0, stdout='160000 commit ' + 'b' * 40 + '\tproject\n')
            with patch('run_records.subprocess.run', return_value=response) as run:
                self.assertEqual(project_commit(root), 'b' * 40)
            self.assertIn('ls-tree', run.call_args.args[0])
            with patch('run_records.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout='')):
                with self.assertRaises(ValueError):
                    project_commit(root)

    def test_ci_uses_pinned_gitlink_even_with_project_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'project').mkdir()
            (root / 'project/.git').write_text('gitdir: unused')
            response = SimpleNamespace(returncode=0, stdout='160000 commit ' + 'c' * 40 + '\tproject\n')
            with patch.dict('os.environ', {'CI': 'true'}), patch('run_records.subprocess.run', return_value=response) as run:
                self.assertEqual(project_commit(root), 'c' * 40)
                self.assertIn('ls-tree', run.call_args.args[0])
            with patch.dict('os.environ', {'CI': 'false'}), patch('run_records.subprocess.run', return_value=SimpleNamespace(returncode=0, stdout='d' * 40)) as run:
                self.assertEqual(project_commit(root), 'd' * 40)
                self.assertIn('rev-parse', run.call_args.args[0])

    def test_winner_metrics_use_retained_weights_epoch(self):
        trial  = SimpleNamespace(best_epoch=0, history={'score': [0.9, 0.5], 'loss': [0.2, 0.8]})
        result = winner_metrics({'trial': 2, 'score': 0.9}, trial, 'score')
        self.assertEqual(result['loss'], 0.2)
        self.assertEqual(result['winner_trial'], 2)
        result = winner_metrics({'trial': 2, 'epoch': 1, 'score': 0.55, 'ebops': 100}, trial, 'score')
        self.assertEqual(result['loss'], 0.8)
        self.assertEqual(result['score'], 0.55)
        self.assertEqual(result['ebops'], 100)

    def test_synthesis_updates_same_run_and_keeps_winner_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp)
            (bundle / 'design').mkdir()
            (bundle / 'manifest.json').write_text(json.dumps({
                'schema_version': 1, 'run_id': 'run-123', 'build_dir': 'design',
                'synthesis_backend': 'other_backend', 'settings': {}}))
            write_params(bundle / 'params.yml', {'data': {'score': 0.95}, 'meta': {}})
            client                          = Mock()
            backend                         = Mock()
            backend.synthesize.return_value = {'LUT': 10, 'latency_cycles': 5}
            with patch('synthesis.adapter', return_value=backend), patch('synthesis.environment'):
                execute(bundle, 'run-123', client)
            params = read_params(bundle / 'params.yml')
            self.assertEqual(params['data'], {'score': 0.95, 'synthesis': {'LUT': 10, 'latency_cycles': 5}})
            client.log_metric.assert_any_call('run-123', 'score', 0.95, step=1)
            client.log_metric.assert_any_call('run-123', 'synthesis/LUT', 10.0, step=1)
            client.log_artifact.assert_any_call('run-123', str(bundle / 'params.yml'))
            client.log_artifacts.assert_called_with('run-123', str(bundle / 'design'), artifact_path='synthesis')
            client.set_tag.assert_any_call('run-123', 'pipeline.status', 'succeeded')
            with self.assertRaises(ValueError):
                execute(bundle, 'wrong-run', Mock())

    def test_deferred_publication_uploads_only_in_final_step(self):
        from mlflow_synthesis_publish import publish
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp)
            (bundle / 'design').mkdir()
            (bundle / 'design/model.vhd').write_text('-- generated RTL')
            (bundle / 'manifest.json').write_text(json.dumps({
                'schema_version': 1, 'run_id': 'child', 'build_dir': 'design',
                'synthesis_backend': 'vitis'}))
            write_params(bundle / 'params.yml', {'data': {'score': 0.95, 'project_commit_sha': 'e' * 40}, 'meta': {}})
            client                          = Mock()
            backend                         = Mock()
            backend.synthesize.return_value = {'LUT': 10}
            with patch('synthesis.adapter', return_value=backend), patch('synthesis.environment'):
                execute(bundle, 'child', client, defer_publish=True)
            client.log_artifacts.assert_not_called()
            client.log_metric.assert_not_called()
            client.set_terminated.assert_not_called()
            publish(bundle, 'child', client)
            client.log_artifacts.assert_called_once_with(
                'child', str(bundle / 'design'), artifact_path='synthesis')
            client.log_artifact.assert_any_call('child', str(bundle / 'params.yml'))
            client.log_metric.assert_any_call('child', 'synthesis/LUT', 10.0, step=1)
            client.set_terminated.assert_called_once_with('child', status='FINISHED')
            self.assertEqual(read_params(bundle / 'params.yml')['data']['project_commit_sha'], 'e' * 40)
            client.set_tag.assert_any_call('child', 'project.commit_sha', 'e' * 40)
            # Publication retry does not invoke the synthesis tool again.
            publish(bundle, 'child', Mock())
            backend.synthesize.assert_called_once()
            with self.assertRaises(ValueError):
                publish(bundle, 'another-child', Mock())
            (bundle / 'synthesis-complete.json').unlink()
            with self.assertRaises(FileNotFoundError):
                publish(bundle, 'child', Mock())

    def test_failed_synthesis_keeps_original_params_and_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp)
            (bundle / 'design').mkdir()
            (bundle / 'manifest.json').write_text(json.dumps({
                'schema_version': 1, 'run_id': 'r', 'build_dir': 'design',
                'synthesis_backend': 'vitis'}))
            write_params(bundle / 'params.yml', {'data': {'score': 1}, 'meta': {}})
            backend                        = Mock()
            backend.synthesize.side_effect = RuntimeError('tool failed')
            client                         = Mock()
            with patch('synthesis.adapter', return_value=backend), self.assertRaises(RuntimeError):
                execute(bundle, 'r', client)
            self.assertEqual(read_params(bundle / 'params.yml')['data'], {'score': 1})
            client.set_tag.assert_any_call('r', 'pipeline.status', 'synthesis_failed')
            client.log_metric.assert_not_called()

    def test_vitis_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'report.xml'
            p.write_text('<Report><AreaEstimates><Resources><LUT>12</LUT><FF>20</FF>'
                         '<DSP>3</DSP><BRAM_18K>1</BRAM_18K></Resources></AreaEstimates>'
                         '<PerformanceEstimates><SummaryOfOverallLatency>'
                         '<Worst-caseLatency>8</Worst-caseLatency></SummaryOfOverallLatency>'
                         '</PerformanceEstimates></Report>')
            self.assertEqual(parse_report(p), {'LUT': 12, 'FF': 20, 'DSP': 3, 'BRAM': 1, 'latency_cycles': 8})

    def test_snapshot_records_project_commit_without_copying_project(self):
        import tarfile
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ['project/data', 'scripts', 'wp21_train', 'ci', 'out']:
                (root / name).mkdir(parents=True)
            (root / '.gitlab-ci.yml').write_text('stages: []')
            (root / 'project/data/train.npz').write_bytes(b'dataset-content')
            (root / 'project/model.yml').write_text('inputs: {}')
            params = {'data': {'project_commit_sha': 'a' * 40}, 'meta': {'data_paths': {'train_path': 'data/train.npz'}, 'model_config': 'model.yml'}}
            write_params(root / 'project/params.yml', params)
            for name in ['winner.yml', 'winner.keras', 'trials.json']:
                (root / 'out' / name).write_text('winner')
            package = root / 'image-package'
            package.mkdir()
            (package / '__init__.py').write_text('# installed package source')
            spec = SimpleNamespace(submodule_search_locations=[str(package)])
            with patch('run_records.importlib.util.find_spec', return_value=spec):
                snapshot(root, root / 'out', params)
            with tarfile.open(root / 'out/reproduce.tar.gz') as archive:
                self.assertIn('reproduce/sha256.json', archive.getnames())
                self.assertIn('reproduce/environment.json', archive.getnames())
                self.assertIn('reproduce/installed_packages/wp21_train/__init__.py', archive.getnames())
                self.assertIn('reproduce/installed_packages/wp21_ml_utils/__init__.py', archive.getnames())
                self.assertNotIn('reproduce/wp21_train', archive.getnames())
                self.assertFalse(any(name.startswith('reproduce/project') for name in archive.getnames()))
                commits = json.load(archive.extractfile('reproduce/commits.json'))
                self.assertEqual(commits['project'], 'a' * 40)
                self.assertIn('reproduce/params.yml', archive.getnames())


if __name__ == '__main__':
    unittest.main()

class ConversionTests(unittest.TestCase):
    def test_conversion_writes_project_without_running_build(self):
        from converters.hls4ml import convert
        hls                                            = Mock()
        hls.utils.config_from_keras_model.return_value = {'LayerName': {}}
        graph                                          = hls.converters.convert_from_keras_model.return_value
        tf                                             = Mock()
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules, {'hls4ml': hls, 'tensorflow': tf}):
            result = convert('winner.keras', Path(tmp),
                             {'part': 'test-fpga', 'custom_objects_modules': []})
        graph.write.assert_called_once()
        graph.build.assert_not_called()
        graph.compile.assert_not_called()
        self.assertEqual(result['synthesis_backend'], 'vitis')
        self.assertEqual(result['build_dir'], 'design')


class CustomObjectConversionTests(unittest.TestCase):
    def test_registration_precedes_conversion_and_requires_matching_project(self):
        import convert
        for matching in (True, False):
            with self.subTest(matching=matching), tempfile.TemporaryDirectory() as tmp:
                order                                 = []
                register                              = Mock(side_effect=lambda *args: order.append('register'))
                backend                               = Mock()
                backend.convert.side_effect           = lambda *args: (order.append('convert') or {})
                client                                = Mock()
                client.get_run.return_value           = SimpleNamespace(
                    info=SimpleNamespace(experiment_id='experiment'), data=SimpleNamespace(tags={}))
                client.create_run.return_value        = SimpleNamespace(info=SimpleNamespace(run_id='child'))
                client.download_artifacts.side_effect = lambda parent, name, folder: str(Path(folder) / name)
                params                                = {'data': {'project_commit_sha': 'a' * 40},
                          'meta': {'conversion': {}, 'custom_objects_factory': 'custom.py:objects'}}
                module                                = SimpleNamespace(register_custom_objects=register)
                with patch.dict(sys.modules, {'wp21_train.training.custom_objects': module}), \
                     patch('convert.read_params', return_value=params), \
                     patch('convert.project_commit', return_value=('a' if matching else 'b') * 40), \
                     patch('convert.adapter', return_value=backend), \
                     patch('convert.validate_manifest'), patch('convert.publish_params'), \
                     patch('convert.environment'):
                    if matching:
                        convert.execute(client, 'parent', 'hls4ml', Path(tmp) / 'bundle')
                        self.assertEqual(order, ['register', 'convert'])
                        self.assertEqual(register.call_args.args[0], 'custom.py:objects')
                    else:
                        with self.assertRaisesRegex(ValueError, 'project revision'):
                            convert.execute(client, 'parent', 'hls4ml', Path(tmp) / 'bundle')
                        self.assertEqual(order, [])
                        client.set_terminated.assert_called_once_with('child', status='FAILED')
