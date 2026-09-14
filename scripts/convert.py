"""Fork a published training winner into an independently tracked backend run."""
import argparse
import json
import os
from pathlib import Path
import shutil

from hardware import adapter, validate_manifest
from run_records import environment, publish_params, read_params, write_params


def execute(client, parent_id, name, bundle):
    bundle = Path(bundle).resolve()
    if bundle.exists():
        shutil.rmtree(bundle)
    bundle.mkdir(parents=True)
    parent = client.get_run(parent_id)
    child  = client.create_run(parent.info.experiment_id, tags={
        **{k: v for k, v in parent.data.tags.items() if k.startswith('gitlab.')},
        'mlflow.parentRunId': parent_id, 'mlflow.runName': name,
        'pipeline.backend': name, 'pipeline.source_run': parent_id,
    })
    run_id = child.info.run_id
    client.set_tag(run_id, 'pipeline.status', 'converting')
    try:
        model        = client.download_artifacts(parent_id, 'winner.keras', str(bundle))
        params_path  = client.download_artifacts(parent_id, 'params.yml', str(bundle))
        winner       = client.download_artifacts(parent_id, 'winner.yml', str(bundle))
        reproduction = [client.download_artifacts(parent_id, name, str(bundle))
                        for name in ['reproduce.tar.gz', 'trials.json']]
        params       = read_params(params_path)
        options      = dict(params['meta']['conversion'])
        if name == 'alkaid':
            # Share target/clock only. hls4ml precision overrides are not Alkaid settings.
            options = {k: options[k] for k in ('part', 'clock_period') if k in options}
            options.update(params['meta'].get('alkaid', {}))
        options['adapter'] = name
        manifest           = adapter('converters', name).convert(model, bundle, options)
        manifest.update(schema_version=1, run_id=run_id, source_run_id=parent_id, converter=name)
        validate_manifest(bundle, manifest, run_id)
        params['meta']['conversion']    = options
        params['meta']['source_run_id'] = parent_id
        if manifest.get('conversion_metrics'):
            params['data']['surrogate'] = manifest['conversion_metrics']
        write_params(params_path, params)
        (bundle / 'manifest.json').write_text(json.dumps(manifest, indent=2))
        environment(bundle / 'environment.json')
        for path in [model, winner, *reproduction]:
            client.log_artifact(run_id, str(path))
        publish_params(client, run_id, params_path, step=0)
        client.log_artifacts(run_id, str(bundle), artifact_path='conversion')
        client.set_tag(run_id, 'pipeline.status', 'awaiting_synthesis')
        (bundle / 'run.env').write_text(f'MLFLOW_RUN_ID={run_id}\n')
        return run_id
    except Exception:
        client.set_tag(run_id, 'pipeline.status', 'conversion_failed')
        client.set_terminated(run_id, status='FAILED')
        raise


def main():
    import mlflow
    from mlflow import MlflowClient
    parser = argparse.ArgumentParser()
    parser.add_argument('--backend', choices=['hls4ml', 'alkaid'], default='hls4ml')
    parser.add_argument('--bundle', default='conversion')
    args = parser.parse_args()
    mlflow.set_tracking_uri(os.environ['MLFLOW_TRACKING_URI'])
    execute(MlflowClient(), os.environ['MLFLOW_RUN_ID'], args.backend, args.bundle)


if __name__ == '__main__':
    main()
