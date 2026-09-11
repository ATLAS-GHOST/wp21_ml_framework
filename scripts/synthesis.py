"""Build a conversion bundle using its adapter, then update the same MLflow run."""
import argparse
import json
import os
from pathlib import Path

from hardware import adapter, validate_manifest
from run_records import environment, metrics, publish_params, read_params, write_params


def execute(bundle, run_id, client):
    bundle = Path(bundle)
    manifest = json.loads((bundle / 'manifest.json').read_text())
    build_dir = validate_manifest(bundle, manifest, run_id)
    backend = adapter('synthesis_backends', manifest['synthesis_backend'])
    client.set_tag(run_id, 'pipeline.status', 'synthesizing')
    try:
        results = backend.synthesize(build_dir, manifest.get('settings', {}))
        metrics(results)
        params_path = bundle / 'params.yml'
        params = read_params(params_path)
        params['data']['synthesis'] = results
        write_params(params_path, params)
        environment(bundle / 'synthesis-environment.json')
        client.log_artifacts(run_id, str(build_dir), artifact_path='synthesis')
        client.log_artifact(run_id, str(bundle / 'synthesis-environment.json'))
        # Replace the canonical run-root YAML; keep the conversion snapshot intact.
        publish_params(client, run_id, params_path, step=1)
        client.set_tag(run_id, 'pipeline.status', 'succeeded')
        client.set_terminated(run_id, status='FINISHED')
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
    args = parser.parse_args()
    execute(Path(args.bundle), os.environ['MLFLOW_RUN_ID'], MlflowClient())


if __name__ == '__main__':
    main()
