"""Profile mappings and prompts; no cluster access required."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.kubeflow_profiles import MODELS, SELECTOR_KEYS, allocation, resources, prompt_resources
from scripts.workspace import DEFAULTS, kubeflow_manifest, normalize


class ProfileTests(unittest.TestCase):
    def values(self, device='nvidia', model='h100-nvl', count='1'):
        return dict(DEFAULTS, PROJECT_FOLDER='/eos/project/code', KUBEFLOW_FILE='yes',
                    KUBEFLOW_DEVICE=device, KUBEFLOW_MODEL=model, KUBEFLOW_GPU_COUNT=count,
                    KUBEFLOW_SELECTOR_KEY='example.org/model')

    def test_nvl_slices_request_one_device_and_exact_profile_resources(self):
        for fraction, resource, cpu, ram in [('0.5', 'nvidia.com/mig-3g.47gb', '11', '90G'),
                                              ('0.25', 'nvidia.com/mig-1g.12gb', '3', '25G')]:
            with self.subTest(fraction=fraction):
                manifest = kubeflow_manifest(self.values(count=fraction))
                spec = manifest['spec']
                limits = spec['containers'][0]['resources']['limits']
                self.assertEqual(limits, {'cpu': cpu, 'memory': ram, resource: 1})
                self.assertEqual(spec['nodeSelector'], {'example.org/model': 'NVIDIA-H100-NVL'})

    def test_all_models_and_cpu_profiles(self):
        for device, models in MODELS.items():
            for model, (label, cpu, memory, disk) in models.items():
                with self.subTest(device=device, model=model):
                    placement, requested = resources(self.values(device, model))
                    self.assertEqual(placement['nodeSelector']['example.org/model'], label)
                    self.assertEqual(requested['limits']['cpu'], str(cpu))
                    self.assertEqual(requested['limits']['memory'], f'{memory}G')
                    self.assertEqual(requested['limits'], requested['requests'])
                    self.assertNotIn('ephemeral-storage', requested['limits'])
                    if device == 'cpu':
                        self.assertEqual(len(requested['limits']), 2)
                    else:
                        self.assertEqual(requested['limits'][device + '.com/gpu'], 1)

    def test_multiple_whole_gpus_scale_host_resources(self):
        _, requested = resources(self.values('amd', 'mi300x', '2'))
        self.assertEqual(requested['limits'], {'cpu': '30', 'memory': '360G', 'amd.com/gpu': 2})

    def test_invalid_allocations_rejected(self):
        for count in ['0', '-1', '0.1', '1.5', 'nan', 'inf', 'garbage']:
            with self.subTest(count=count), self.assertRaises(ValueError):
                resources(self.values(count=count))
        with self.assertRaises(ValueError):
            resources(self.values('amd', 'mi300x', '0.5'))
        placement, _ = resources(dict(self.values(), KUBEFLOW_SELECTOR_KEY=''))
        self.assertEqual(placement['nodeSelector'], {'nvidia.com/gpu.product': 'NVIDIA-H100-NVL'})

    def test_yaml_numeric_fraction_is_supported(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'config.yml'
            path.write_text('exports:\n  KUBEFLOW_FILE: yes\n  KUBEFLOW_DEVICE: nvidia\n'
                            '  KUBEFLOW_MODEL: h100-nvl\n  KUBEFLOW_GPU_COUNT: 0.5\n'
                            '  KUBEFLOW_SELECTOR_KEY: example.org/model\n')
            self.assertEqual(normalize(path)['KUBEFLOW_GPU_COUNT'], '0.5')

    def test_prompt_cpu_does_not_ask_gpu_count(self):
        asked = []
        answers = {'KUBEFLOW_DEVICE': 'cpu', 'KUBEFLOW_MODEL': 'high-frequency-small',
                   'KUBEFLOW_SELECTOR_KEY': 'example.org/model'}
        def answer(prompt):
            key = prompt.split(' — ')[0]
            asked.append(key)
            return answers.get(key, '')
        values = dict(DEFAULTS)
        with patch('builtins.input', side_effect=answer):
            prompt_resources(values)
        self.assertNotIn('KUBEFLOW_GPU_COUNT', asked)
        self.assertEqual(values['KUBEFLOW_GPU_COUNT'], '0')
        self.assertEqual(allocation(values)[1:4], (4, 48, 64))

    def test_prompt_vendor_switch_discards_incompatible_fraction(self):
        values = self.values(count='0.5')
        answers = iter(['amd', 'mi300x', '', ''])
        with patch('builtins.input', side_effect=lambda _: next(answers)):
            prompt_resources(values)
        self.assertEqual(values['KUBEFLOW_GPU_COUNT'], '1')
        self.assertEqual(values['KUBEFLOW_SELECTOR_KEY'], 'amd.com/gpu.product-name')

    def test_confirmed_cluster_examples_and_yaml_structure(self):
        import yaml
        cases = [('nvidia', 'h100-nvl', '0.25', 'NVIDIA-H100-NVL', 'nvidia.com/mig-1g.12gb'),
                 ('amd', 'w7900', '1', 'AMD_Radeon_PRO_W7900', 'amd.com/gpu'),
                 ('cpu', 'high-core', '0', 'HIGHCORE-384', None)]
        for device, model, count, label, resource in cases:
            with self.subTest(device=device):
                values = self.values(device, model, count)
                values.pop('KUBEFLOW_SELECTOR_KEY')
                pod = yaml.safe_load(yaml.safe_dump(kubeflow_manifest(values)))
                self.assertEqual(pod['spec']['nodeSelector'], {SELECTOR_KEYS[device]: label})
                container = pod['spec']['containers'][0]
                self.assertNotIn('nodeSelector', container)
                self.assertNotIn('resources', pod['spec'])
                if resource:
                    self.assertEqual(container['resources']['limits'][resource], 1)
                    self.assertEqual(container['resources']['requests'][resource], 1)
                else:
                    self.assertEqual(set(container['resources']['limits']), {'cpu', 'memory'})
