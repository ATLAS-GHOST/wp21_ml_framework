"""Fork a published training winner into an independently tracked backend run."""
import argparse
import json
import os
from pathlib import Path
import shutil

from hardware import adapter, validate_manifest
from run_records import environment, publish_params, read_params, write_params, project_commit


def execute(client, parent_id, name, bundle):
    bundle = Path(bundle).resolve()
    if bundle.exists():
        shutil.rmtree(bundle)
    bundle.mkdir(parents=True)
    params_path = client.download_artifacts(parent_id, 'params.yml', str(bundle))
    params      = read_params(params_path)
    enabled = params['meta'].get('alkaid', {}).get('enabled', True)
    if name == 'alkaid' and not isinstance(enabled, bool):
        raise ValueError('meta.alkaid.enabled must be a YAML boolean')
    if name == 'alkaid' and not enabled:
        (bundle / 'skipped.json').write_text(json.dumps({
            'source_run_id': parent_id, 'converter': name,
            'reason': 'Alkaid is disabled in meta.alkaid.enabled (In-Development)'}))
        print('Alkaid disabled by project configuration; conversion skipped.')
        return None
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
        winner       = client.download_artifacts(parent_id, 'winner.yml', str(bundle))
        reproduction = [client.download_artifacts(parent_id, name, str(bundle))
                        for name in ['reproduce.tar.gz', 'trials.json']]
        reference    = params['meta'].get('custom_objects_factory')
        if reference is not None:
            try:
                from wp21_train.training.custom_objects import register_custom_objects
            except ImportError as error:
                raise RuntimeError('custom_objects_factory requires a published WP21 Train release '
                                   'with custom-object registration; the image must include that release') from error
            root = Path(__file__).resolve().parents[1]
            if project_commit(root) != params['data'].get('project_commit_sha'):
                raise ValueError('Custom objects require the project revision used to train this winner')
            register_custom_objects(reference, root / 'project')
        options = dict(params['meta']['conversion'])
        if name in ('alkaid', 'da4ml'):
            # Backend settings are isolated; hls4ml precision is not an RTL option.
            options = {k: options[k] for k in ('part', 'clock_period', 'custom_objects_modules') if k in options}
            options.update(params['meta'].get(name, {}))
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
    parser.add_argument('--backend', choices=['hls4ml', 'alkaid', 'da4ml'], default='hls4ml')
    parser.add_argument('--bundle', default='conversion')
    args = parser.parse_args()
    mlflow.set_tracking_uri(os.environ['MLFLOW_TRACKING_URI'])
    execute(MlflowClient(), os.environ['MLFLOW_RUN_ID'], args.backend, args.bundle)


if __name__ == '__main__':
    main()
