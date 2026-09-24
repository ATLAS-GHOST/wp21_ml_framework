"""CERN NGT flavor values supplied from the available-flavors table.

Selector keys are cluster-specific and must be supplied explicitly. GPU fractions
are user-facing profile aliases, never fractional Kubernetes device requests.
"""
from decimal import Decimal, InvalidOperation

# model: (node label value, CPU cores, host RAM GB, local disk GB)
MODELS = {
    'nvidia': {
        'h100-nvl': ('NVIDIA-H100-NVL', 23, 180, 450),
        'h100-sxm': ('NVIDIA-H100-80GB-HBM3', 15, 240, 450),
        'l40s': ('NVIDIA-L40S', 31, 360, 380),
        'rtx6000': ('NVIDIA-RTX-PRO-6000-Blackwell-Server-Edition', 22, 150, 250),
    },
    'amd': {
        'mi300x': ('AMD_Instinct_MI300X_OAM', 15, 180, 170),
        'w7900': ('AMD_Radeon_PRO_W7900', 31, 180, 380),
    },
    'cpu': {
        'high-core': ('HIGHCORE-384', 382, 1460, 1000),
        'high-frequency': ('HIGHFREQUENCY-3.8', 62, 750, 1000),
        'high-frequency-small': ('HIGHFREQUENCY-3.8-4c', 4, 48, 64),
        'high-memory': ('MEMORY-INTENSIVE', 95, 730, 1500),
        'cpu-intensive': ('CPU-INTENSIVE', 190, 1460, 5000),
    },
}
PROFILE_KEYS = {'KUBEFLOW_DEVICE', 'KUBEFLOW_MODEL', 'KUBEFLOW_SELECTOR_KEY'}


def allocation(values):
    """Resolve a flavor without guessing the cluster's node-label key."""
    device = values.get('KUBEFLOW_DEVICE', '')
    model  = values.get('KUBEFLOW_MODEL', '')
    if device not in MODELS or model not in MODELS[device]:
        raise ValueError('Choose a supported KUBEFLOW_DEVICE and KUBEFLOW_MODEL')
    label, cpu, memory, disk = MODELS[device][model]
    resource, count = None, 0
    if device != 'cpu':
        try:
            amount = Decimal(str(values.get('KUBEFLOW_GPU_COUNT') or '1'))
        except InvalidOperation as error:
            raise ValueError('GPU allocation must be a positive number') from error
        if not amount.is_finite() or amount <= 0:
            raise ValueError('GPU allocation must be a positive finite number')
        if device == 'nvidia' and model == 'h100-nvl' and amount in (Decimal('0.5'), Decimal('0.25')):
            if amount == Decimal('0.5'):
                resource, cpu, memory, disk = 'nvidia.com/mig-3g.47gb', 11, 90, 225
            else:
                resource, cpu, memory, disk = 'nvidia.com/mig-1g.12gb', 3, 25, 60
            count = 1
        else:
            if amount != amount.to_integral_value():
                raise ValueError('Only H100 NVL supports 0.5 (47 GB) or 0.25 (12 GB); otherwise use whole GPUs')
            count = int(amount)
            resource = 'nvidia.com/gpu' if device == 'nvidia' else 'amd.com/gpu'
            cpu, memory, disk = cpu * count, memory * count, disk * count
    return label, cpu, memory, disk, resource, count


def resources(values):
    label, cpu, memory, _, resource, count = allocation(values)
    key = values.get('KUBEFLOW_SELECTOR_KEY', '').strip()
    if not key or any(character.isspace() for character in key):
        raise ValueError('Set KUBEFLOW_SELECTOR_KEY to the node-label key documented by your cluster')
    limits = {'cpu': str(cpu), 'memory': f'{memory}G'}
    if resource:
        limits[resource] = count
    return {'nodeSelector': {key: label}}, {'requests': dict(limits), 'limits': limits}


def choose(key, description, choices, default):
    while True:
        value = input(f'{key} — {description} ({", ".join(choices)}) [{default}]: ').strip().lower() or default
        if value in choices:
            return value
        print('Choose one of: ' + ', '.join(choices))


def prompt_resources(values):
    device = choose('KUBEFLOW_DEVICE', 'Compute hardware', MODELS,
                    values.get('KUBEFLOW_DEVICE') or ('cpu' if values.get('WP21_GPU') == 'no' else 'nvidia'))
    choices = MODELS[device]
    default = values.get('KUBEFLOW_MODEL')
    model = choose('KUBEFLOW_MODEL', 'CPU profile' if device == 'cpu' else 'GPU model', choices,
                   default if default in choices else next(iter(choices)))
    values.update(KUBEFLOW_DEVICE=device, KUBEFLOW_MODEL=model)
    if device == 'cpu':
        values['KUBEFLOW_GPU_COUNT'] = '0'
    else:
        default = values.get('KUBEFLOW_GPU_COUNT') or '1'
        try:
            allocation(dict(values, KUBEFLOW_GPU_COUNT=default))
        except ValueError:
            default = '1'
        while True:
            hint = 'whole GPUs' if model != 'h100-nvl' else '1 = 94 GB, 0.5 = 47 GB, 0.25 = 12 GB; or whole GPUs'
            value = input(f'KUBEFLOW_GPU_COUNT — Allocation ({hint}) [{default}]: ').strip() or default
            try:
                allocation(dict(values, KUBEFLOW_GPU_COUNT=value))
            except ValueError as error:
                print(error)
                continue
            values['KUBEFLOW_GPU_COUNT'] = value
            break
    key = values.get('KUBEFLOW_SELECTOR_KEY', '')
    while True:
        key = input(f'KUBEFLOW_SELECTOR_KEY — Cluster node-label key [{key}]: ').strip() or key
        values['KUBEFLOW_SELECTOR_KEY'] = key
        try:
            resources(values)
        except ValueError as error:
            print(error)
            continue
        break
    label, cpu, memory, disk, resource, count = allocation(values)
    print(f'Selected {label}: {cpu} CPU cores, {memory} GB host RAM, {disk} GB listed disk.')
    print(f'Device request: {resource}: {count}' if resource else 'CPU only; no GPU requested.')
    print('Disk is informational; no storage volume is provisioned.')
