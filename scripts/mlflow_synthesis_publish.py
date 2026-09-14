"""Publish a completed synthesis bundle to its existing MLflow child run."""
import argparse
import json
import os
from pathlib import Path

from hardware import validate_manifest
from run_records import publish_params, read_params


def publish(bundle, run_id, client):
    """Upload generated RTL/reports and final metrics without running synthesis."""
    bundle    = Path(bundle)
    manifest  = json.loads((bundle / 'manifest.json').read_text())
    build_dir = validate_manifest(bundle, manifest, run_id)
    receipt   = json.loads((bundle / 'synthesis-complete.json').read_text())
    if receipt != {'run_id': run_id, 'schema_version': 1}:
        raise ValueError('Synthesis completion record does not match this run')
    params_path = bundle / 'params.yml'
    if 'synthesis' not in read_params(params_path)['data']:
        raise ValueError('Completed bundle requires synthesis metrics')
    client.set_tag(run_id, 'pipeline.status', 'publishing_synthesis')
    try:
        # Includes VHD/VHDL/Verilog, reports and the tool's build project.
        client.log_artifacts(run_id, str(build_dir), artifact_path='synthesis')
        client.log_artifact(run_id, str(bundle / 'synthesis-environment.json'))
        publish_params(client, run_id, params_path, step=1)
        client.set_tag(run_id, 'pipeline.status', 'succeeded')
        client.set_terminated(run_id, status='FINISHED')
    except Exception:
        client.set_tag(run_id, 'pipeline.status', 'synthesis_publication_failed')
        raise


def main():
    import mlflow
    from mlflow import MlflowClient
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True)
    args = parser.parse_args()
    mlflow.set_tracking_uri(os.environ['MLFLOW_TRACKING_URI'])
    publish(args.bundle, os.environ['MLFLOW_RUN_ID'], MlflowClient())


if __name__ == '__main__':
    main()
