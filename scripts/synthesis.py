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
    import mlflow
    from mlflow import MlflowClient
    mlflow.set_tracking_uri(os.environ['MLFLOW_TRACKING_URI'])
    parser = argparse.ArgumentParser()
    parser.add_argument('--bundle', default='conversion')
    parser.add_argument('--defer-publish', action='store_true')
    args = parser.parse_args()
    bundle = Path(args.bundle)
    run_id = json.loads((bundle / 'manifest.json').read_text())['run_id']
    execute(bundle, run_id, MlflowClient(), args.defer_publish)


if __name__ == '__main__':
    main()
