"""Alkaid 0.8.1 RTL conversion and bounded surrogate-guided pipelining search."""
import importlib
import json
from pathlib import Path
import shutil


def select_candidate(candidates, options):
    metric = options.get('minimize', 'estimated_latency_ns')
    if metric not in {'estimated_latency_ns', 'estimated_lut', 'estimated_register_bits'}:
        raise ValueError('Unsupported Alkaid surrogate selection metric')
    eligible = [c for c in candidates
                if c['metrics']['estimated_comb_delay_ns'] <= options.get('max_comb_delay_ns', options.get('clock_period', 5))
                and c['metrics']['estimated_lut'] <= options.get('max_lut', float('inf'))]
    if not eligible:
        raise ValueError('No Alkaid candidate satisfies the surrogate constraints')
    return min(eligible, key=lambda c: (c['metrics'][metric], c['metrics']['estimated_lut'], c['index']))


def convert(model_path, bundle, options):
    import keras
    from alkaid.converter import trace_model
    from alkaid.trace import trace
    from alkaid.codegen import RTLModel

    for module in options.get('custom_objects_modules', ['hgq']):
        importlib.import_module(module)
    if not options.get('part'):
        raise ValueError('Alkaid conversion requires a target part')
    clock   = float(options.get('clock_period', 5))
    cutoffs = options.get('latency_cutoffs', [clock])
    if clock <= 0 or not isinstance(cutoffs, list) or not cutoffs or any(float(v) <= 0 for v in cutoffs):
        raise ValueError('Clock and latency_cutoffs must be positive')
    model           = keras.models.load_model(model_path, compile=False)
    inputs, outputs = trace_model(model)
    logic           = trace(inputs, outputs)
    candidates      = []
    for i, cutoff in enumerate(cutoffs):
        target = bundle / 'candidates' / str(i)
        rtl    = RTLModel(logic, target, prj_name='model', flavor=options.get('flavor', 'vhdl'),
                       latency_cutoff=float(cutoff), clock_period=clock, part_name=options['part'])
        rtl.write()
        if rtl.latency is None:
            raise ValueError('Alkaid did not resolve the pipeline latency')
        values = {
            'estimated_lut': float(sum(comb.cost for comb in rtl.fsm.logic.values())),
            'estimated_comb_delay_ns': float(max(comb.latency[1] for comb in rtl.fsm.logic.values())),
            'estimated_register_bits': int(rtl.reg_bits),
            'estimated_latency_ns': float(rtl.latency) * clock,
            'pipeline_latency_cycles': float(rtl.latency),
        }
        candidates.append({'index': i, 'latency_cutoff': cutoff, 'metrics': values})
    selected = select_candidate(candidates, options)
    shutil.copytree(bundle / 'candidates' / str(selected['index']), bundle / 'design')
    (bundle / 'surrogate_search.json').write_text(json.dumps(
        {'candidates': candidates, 'selected': selected['index'], 'options': options}, indent=2))
    return {'synthesis_backend': 'vivado', 'build_dir': 'design',
            'settings': {'top': 'model'}, 'conversion_metrics': selected['metrics']}
