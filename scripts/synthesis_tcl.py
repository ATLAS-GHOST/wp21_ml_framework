"""Run generated Tcl builds in the vendor image without ML packages or MLflow.

Reads a conversion manifest and emits JSON metrics/completion records. The final
publication job merges metrics into params.yml and uploads RTL and reports.
"""
import argparse
import json
import math
import platform
from pathlib import Path

from hardware import adapter, validate_manifest


def execute(bundle):
    """Synthesize one bundle, or preserve an explicit project-configured skip."""
    bundle = Path(bundle)
    if (bundle / 'skipped.json').is_file():
        print('Conversion was disabled; synthesis skipped.')
        return
    manifest = json.loads((bundle / 'manifest.json').read_text())
    build    = validate_manifest(bundle, manifest, manifest['run_id'])
    receipt  = bundle / 'synthesis-complete.json'
    receipt.unlink(missing_ok=True)
    backend  = adapter('synthesis_backends', manifest['synthesis_backend'])
    print(f'Synthesizing {manifest["synthesis_backend"]}: {build}', flush=True)
    try:
        results = backend.synthesize(build, manifest.get('settings', {}))
    except Exception as error:
        print(f'Synthesis failed: {error}', flush=True)
        log_path = build / 'synthesis.log'
        if log_path.is_file():
            from collections import deque
            with log_path.open(errors='replace') as stream:
                print(''.join(deque(stream, maxlen=100)), flush=True)
        else:
            print('No vendor log was produced; check tool discovery and startup settings.', flush=True)
        raise
    if any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in results.values()):
        raise ValueError('Synthesis metrics must be finite numbers')
    (bundle / 'synthesis-results.json').write_text(json.dumps(results, indent=2))
    (bundle / 'synthesis-environment.json').write_text(json.dumps({
        'python': platform.python_version(), 'platform': platform.platform()}, indent=2))
    receipt.write_text(json.dumps({'run_id': manifest['run_id'], 'schema_version': 1}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True)
    execute(parser.parse_args().bundle)
