import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from convert import execute
from converters.alkaid import select_candidate
from run_records import write_params
from synthesis_backends.vivado import REPORT_TCL


class AlkaidTests(unittest.TestCase):
    def test_surrogate_selection_applies_constraints_before_ranking(self):
        candidates = [dict(index=i, metrics=dict(estimated_latency_ns=lat,
                      estimated_lut=lut, estimated_comb_delay_ns=delay,
                      estimated_register_bits=10))
                      for i, lat, lut, delay in [(0, 5, 100, 8), (1, 10, 90, 4), (2, 15, 80, 3)]]
        self.assertEqual(select_candidate(candidates, {})['index'], 1)
        self.assertEqual(select_candidate(candidates, {'minimize': 'estimated_lut'})['index'], 2)
        with self.assertRaises(ValueError):
            select_candidate(candidates, {'max_lut': 1})

    def test_each_backend_has_own_child_run_and_parent_is_not_updated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source'; source.mkdir()
            write_params(source / 'params.yml', {'data': {'auc': 0.9}, 'meta': {
                'conversion': {'adapter': 'hls4ml', 'part': 'device', 'precision': 'fixed'},
                'alkaid': {'latency_cutoffs': [3]}}})
            for name in ['winner.keras', 'winner.yml', 'reproduce.tar.gz', 'trials.json']:
                (source / name).write_text('source')
            client = Mock()
            client.get_run.return_value = SimpleNamespace(info=SimpleNamespace(experiment_id='experiment'),
                                                         data=SimpleNamespace(tags={'gitlab.ref': 'algorithm'}))
            client.create_run.side_effect = [SimpleNamespace(info=SimpleNamespace(run_id='hls-child')),
                                             SimpleNamespace(info=SimpleNamespace(run_id='alkaid-child'))]
            def download(run_id, name, output):
                self.assertEqual(run_id, 'parent')
                return shutil.copy2(source / name, Path(output) / name)
            client.download_artifacts.side_effect = download
            converter = Mock()
            def convert(model, bundle, options):
                (bundle / 'design').mkdir()
                return {'build_dir': 'design', 'synthesis_backend': 'vivado', 'settings': {}}
            converter.convert.side_effect = convert
            with patch('convert.adapter', return_value=converter), patch('convert.environment'):
                execute(client, 'parent', 'hls4ml', root / 'hls4ml')
                execute(client, 'parent', 'alkaid', root / 'alkaid')
            self.assertIn('MLFLOW_RUN_ID=hls-child', (root / 'hls4ml/run.env').read_text())
            self.assertIn('MLFLOW_RUN_ID=alkaid-child', (root / 'alkaid/run.env').read_text())
            for call in client.log_artifact.call_args_list:
                self.assertNotEqual(call.args[0], 'parent')
            for call in client.create_run.call_args_list:
                self.assertEqual(call.kwargs['tags']['mlflow.parentRunId'], 'parent')
            options = converter.convert.call_args.args[2]
            self.assertEqual(options['adapter'], 'alkaid')
            self.assertNotIn('precision', options)

    @unittest.skipUnless(shutil.which('tclsh'), 'tclsh not installed')
    def test_vivado_metrics_tcl_emits_valid_json(self):
        # Exercise quoting/substitution against fake Vivado commands.
        stubs = '''proc source {args} {}
proc get_cells {args} {return {a b}}
proc get_timing_paths {args} {return timing_path}
proc get_property {args} {return -0.25}
'''
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(['tclsh'], input=stubs + REPORT_TCL, text=True, cwd=tmp, check=True)
            metrics = json.loads((Path(tmp) / 'pipeline_metrics.json').read_text())
            self.assertEqual(metrics['LUT'], 2)
            self.assertEqual(metrics['worst_setup_slack_ns'], -0.25)

    def test_ci_synthesis_heads_have_no_cross_dependencies(self):
        import yaml
        root = Path(__file__).resolve().parents[1]
        jobs = yaml.safe_load((root / 'ci/synthesis.yml').read_text())
        for name, backend in [('synthesis-stage', 'hls4ml'), ('alkaid-synthesis-stage', 'alkaid'),
                              ('da4ml-synthesis-stage', 'da4ml')]:
            self.assertEqual([n['job'] for n in jobs[name]['needs']], [backend + '-stage'])
            conversion = yaml.safe_load((root / f'ci/{backend}.yml').read_text())[backend + '-stage']
            self.assertEqual(conversion['variables']['WP21_TASK'], backend)
            if backend == 'alkaid':
                self.assertIn('HGQ2==0.2.0', '\n'.join(conversion['script']))
            else:
                self.assertNotIn('pip install', '\n'.join(conversion['script']))



if __name__ == '__main__':
    unittest.main()
