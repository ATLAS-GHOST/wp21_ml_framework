"""Publish a completed synthesis bundle to its existing MLflow child run."""
import argparse
import json
import os
from pathlib import Path

from hardware import validate_manifest
from run_records import publish_params, read_params, write_params


def publish(bundle, run_id, client):
    """Upload generated RTL/reports and final metrics without running synthesis."""
    bundle    = Path(bundle)
    manifest  = json.loads((bundle / 'manifest.json').read_text())
    build_dir = validate_manifest(bundle, manifest, run_id)
    receipt   = json.loads((bundle / 'synthesis-complete.json').read_text())
    if receipt != {'run_id': run_id, 'schema_version': 1}:
        raise ValueError('Synthesis completion record does not match this run')
    params_path = bundle / 'params.yml'
    results_path = bundle / 'synthesis-results.json'
    if results_path.is_file():
        params = read_params(params_path)
        params['data']['synthesis'] = json.loads(results_path.read_text())
        write_params(params_path, params)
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
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--bundle')
    group.add_argument('--bundles', nargs='+')
    parser.add_argument('--parent-run-id')
    args = parser.parse_args()
    mlflow.set_tracking_uri(os.environ['MLFLOW_TRACKING_URI'])
    if args.bundles:
        if not args.parent_run_id:
            parser.error('--bundles requires --parent-run-id')
        publish_all(args.bundles, args.parent_run_id, MlflowClient())
    else:
        manifest = json.loads((Path(args.bundle) / 'manifest.json').read_text())
        publish(args.bundle, manifest['run_id'], MlflowClient())


def publish_all(bundles, parent_id, client):
    """Publish completed children and collect their artifacts on the winner run.

    Child identities come from manifests, not competing dotenv variables. A
    failed/missing backend does not prevent publishing the others, but produces
    a partial status. Only invalid bundles or publication errors fail this job.
    The winner stays on the parent.
    """
    results = {}
    for folder in bundles:
        bundle = Path(folder)
        name   = bundle.name
        try:
            if name not in ('hls4ml', 'alkaid', 'da4ml') or name in results:
                raise ValueError('Expected a unique bundle for each known backend')
            skipped = bundle / 'skipped.json'
            if skipped.is_file():
                record = json.loads(skipped.read_text())
                if name != 'alkaid' or record.get('source_run_id') != parent_id or record.get('converter') != name:
                    raise ValueError('Skipped bundle belongs to another winner/backend')
                results[name] = {'status': 'skipped', 'reason': record['reason']}
                client.set_tag(parent_id, f'pipeline.{name}.status', 'skipped')
                continue
            if not (bundle / 'manifest.json').is_file():
                results[name] = {'status': 'unavailable', 'reason': 'Conversion did not produce a manifest'}
                client.set_tag(parent_id, f'pipeline.{name}.status', 'unavailable')
                continue
            manifest = json.loads((bundle / 'manifest.json').read_text())
            if manifest.get('source_run_id') != parent_id or manifest.get('converter') != name:
                raise ValueError('Bundle does not belong to this winner/backend')
            if not (bundle / 'synthesis-complete.json').is_file():
                results[name] = {'status': 'incomplete', 'reason': 'Synthesis did not complete'}
                client.set_tag(parent_id, f'pipeline.{name}.status', 'incomplete')
                continue
            run_id = manifest['run_id']
            publish(bundle, run_id, client)
            # Each backend keeps its own params.yml, winner and generated RTL.
            client.log_artifacts(parent_id, str(bundle), artifact_path=f'backends/{name}')
            client.set_tag(parent_id, f'pipeline.{name}.run_id', run_id)
            results[name] = {'status': 'published', 'run_id': run_id}
        except Exception as error:
            results[name] = {'status': 'failed', 'error': str(error)}
    complete = set(results) == {'hls4ml', 'alkaid', 'da4ml'} and all(
        value['status'] in ('published', 'skipped') for value in results.values())
    client.log_dict(parent_id, results, 'backend-publication.json')
    client.set_tag(parent_id, 'pipeline.hardware_status', 'complete' if complete else 'partial')
    if any(value['status'] == 'failed' for value in results.values()):
        raise RuntimeError(f'Hardware publication errors: {results}')


if __name__ == '__main__':
    main()
