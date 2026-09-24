"""Build a conversion bundle using its adapter, then update the same MLflow run."""
import argparse
import json
import os
from pathlib import Path

from hardware import adapter, validate_manifest
from run_records import environment, metrics, read_params, write_params


def execute(bundle, run_id, client, defer_publish=False):
    bundle    = Path(bundle)
    manifest  = json.loads((bundle / 'manifest.json').read_text())
    if manifest.get('mode') == 'debug':
        raise ValueError('Local debug bundles require synthesis --debug; no MLflow publication is allowed')
    build_dir = validate_manifest(bundle, manifest, run_id)
    receipt   = bundle / 'synthesis-complete.json'
    receipt.unlink(missing_ok=True)
    backend = adapter('synthesis_backends', manifest['synthesis_backend'])
    client.set_tag(run_id, 'pipeline.status', 'synthesizing')
    try:
        results = backend.synthesize(build_dir, manifest.get('settings', {}))
        metrics(results)
        params_path                 = bundle / 'params.yml'
        params                      = read_params(params_path)
        params['data']['synthesis'] = results
        write_params(params_path, params)
        environment(bundle / 'synthesis-environment.json')
        receipt.write_text(json.dumps({'run_id': run_id, 'schema_version': 1}))
        if defer_publish:
            client.set_tag(run_id, 'pipeline.status', 'synthesis_complete')
        else:
            # Preserve direct callers; CI publishes in its final stage.
            from mlflow_synthesis_publish import publish
            publish(bundle, run_id, client)
    except Exception:
        client.set_tag(run_id, 'pipeline.status', 'synthesis_failed')
        client.set_terminated(run_id, status='FAILED')
        # Partial build reports/logs remain downloadable when the tool fails.
        client.log_artifacts(run_id, str(build_dir), artifact_path='synthesis')
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bundle')
    parser.add_argument('--debug', action='store_true', help='Run vendor tools locally without MLflow')
    parser.add_argument('--backend', choices=['hls4ml', 'alkaid', 'da4ml'], default='hls4ml',
                        help='Select default debug bundle out/conversion/<backend>')
    parser.add_argument('--defer-publish', action='store_true')
    args = parser.parse_args()
    bundle = Path(args.bundle or (f'out/conversion/{args.backend}' if args.debug else 'conversion'))
    if args.debug:
        if args.defer_publish:
            parser.error('--defer-publish is not applicable to --debug')
        from synthesis_tcl import execute as execute_local
        execute_local(bundle)
        return
    import mlflow
    from mlflow import MlflowClient
    mlflow.set_tracking_uri(os.environ['MLFLOW_TRACKING_URI'])
    run_id = json.loads((bundle / 'manifest.json').read_text())['run_id']
    execute(bundle, run_id, MlflowClient(), args.defer_publish)


if __name__ == '__main__':
    main()
