"""Fetch the exact MLflow winner and produce a backend-specific build bundle."""
import json
import os
from pathlib import Path
import shutil

from hardware import adapter, validate_manifest
from run_records import environment, read_params


def main():
    import mlflow
    from mlflow import MlflowClient
    mlflow.set_tracking_uri(os.environ['MLFLOW_TRACKING_URI'])
    run_id = os.environ['MLFLOW_RUN_ID']
    client = MlflowClient()
    bundle = Path('conversion').resolve()
    if bundle.exists():
        shutil.rmtree(bundle)
    bundle.mkdir()
    client.set_tag(run_id, 'pipeline.status', 'converting')
    try:
        model = client.download_artifacts(run_id, 'winner.keras', str(bundle))
        params_path = client.download_artifacts(run_id, 'params.yml', str(bundle))
        client.download_artifacts(run_id, 'winner.yml', str(bundle))
        params = read_params(params_path)
        options = params['meta']['conversion']
        converter = adapter('converters', options['adapter'])
        manifest = converter.convert(model, bundle, options)
        manifest.update(schema_version=1, run_id=run_id, converter=options['adapter'])
        validate_manifest(bundle, manifest, run_id)
        (bundle / 'manifest.json').write_text(json.dumps(manifest, indent=2))
        environment(bundle / 'environment.json')
        client.log_artifacts(run_id, str(bundle), artifact_path='conversion')
        client.set_tag(run_id, 'pipeline.status', 'awaiting_synthesis')
    except Exception:
        client.set_tag(run_id, 'pipeline.status', 'conversion_failed')
        raise


if __name__ == '__main__':
    main()
