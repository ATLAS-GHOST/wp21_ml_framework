"""Translate a Keras winner into a portable Vitis HLS project; do not synthesize."""

def convert(model_path, bundle, options):
    import importlib
    import hls4ml
    import yaml
    from tensorflow import keras
    for module in options.get('custom_objects_modules', ['hgq']):
        importlib.import_module(module)
    model     = keras.models.load_model(model_path, compile=False)
    config    = hls4ml.utils.config_from_keras_model(model, granularity='name')
    precision = options.get('precision')
    if precision:
        for layer in config['LayerName'].values():
            if isinstance(layer.get('Precision'), dict):
                layer['Precision']['accum'] = precision
                if 'result' in layer['Precision']:
                    layer['Precision']['result'] = precision
    if 'part' not in options:
        raise ValueError('meta.conversion.part is required')
    backend = options.get('backend', 'Vitis')
    if backend != 'Vitis':
        raise ValueError('The supplied hls4ml adapter currently supports Vitis only')
    # Users may supply supported hls4ml settings without editing the runner.
    config.update(options.get('hls_config', {}))
    graph = hls4ml.converters.convert_from_keras_model(
        model, hls_config=config, backend=backend, part=options['part'],
        clock_period=options.get('clock_period', 5),
        io_type=options.get('io_type', 'io_parallel'),
        project_name='model', output_dir=str(bundle / 'design'))
    graph.write()
    (bundle / 'hls_config.yml').write_text(yaml.safe_dump(config, sort_keys=False))
    return {'synthesis_backend': 'vitis', 'build_dir': 'design',
            'settings': {'top': 'model'}}
