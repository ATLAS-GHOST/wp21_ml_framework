"""Convert a saved HGQ2/Keras winner to RTL using da4ml 0.5.2, without fitting.

Options share conversion.part and clock_period; meta.da4ml may set flavor,
inputs_kif (sign/integer/fractional widths) and solver_options. Generated RTL
uses the shared Vivado synthesis adapter. Unsupported layers fail conversion.
"""
import importlib
import math


def convert(model_path, bundle, options):
    """Load a .keras model and write a portable RTL project and build manifest."""
    import keras
    from da4ml.converter import trace_model
    from da4ml.trace import comb_trace
    from da4ml.codegen import RTLModel

    for module in options.get('custom_objects_modules', ['hgq']):
        importlib.import_module(module)
    part   = options.get('part')
    clock  = float(options.get('clock_period', 5))
    flavor = options.get('flavor', 'vhdl')
    if not part or not math.isfinite(clock) or clock <= 0 or flavor not in ('vhdl', 'verilog'):
        raise ValueError('da4ml requires part, a positive clock_period and vhdl/verilog flavor')
    tracing = {}
    if 'inputs_kif' in options:
        kif = options['inputs_kif']
        if not isinstance(kif, (list, tuple)) or len(kif) != 3 or any(type(v) is not int for v in kif):
            raise ValueError('da4ml inputs_kif must contain three integers: sign, integer, fractional widths')
        tracing['inputs_kif'] = tuple(kif)
    if 'solver_options' in options:
        tracing['solver_options'] = options['solver_options']
    model           = keras.models.load_model(model_path, compile=False)
    inputs, outputs = trace_model(model, **tracing)
    logic           = comb_trace(inputs, outputs)
    rtl             = RTLModel(logic, prj_name='model', path=bundle / 'design',
                               flavor=flavor, part_name=part, clock_period=clock)
    rtl.write()
    return {'synthesis_backend': 'vivado', 'build_dir': 'design', 'settings': {'top': 'model'}}
