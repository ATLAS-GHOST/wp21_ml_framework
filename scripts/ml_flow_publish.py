"""Publish a winner and its reproduction inputs to a branch-specific MLflow run."""
import os
from pathlib import Path

from mlflow_destination import destination
from run_records import publish_params


def main():
    import mlflow
    from mlflow import MlflowClient
    mlflow.set_tracking_uri(os.environ['MLFLOW_TRACKING_URI'])
    experiment, run_name, tags = destination(os.environ)
    if not experiment:
        raise ValueError('Set MLFLOW_EXPERIMENT_NAME for local publication')
    exp    = mlflow.set_experiment(experiment)
    client = MlflowClient()
    files  = [Path('out') / name for name in
             ['params.yml', 'winner.yml', 'winner.keras', 'trials.json', 'reproduce.tar.gz']]
    for path in files:
        if not path.is_file():
            raise FileNotFoundError(path)
    with mlflow.start_run(experiment_id=exp.experiment_id, run_name=run_name, tags=tags) as run:
        run_id = run.info.run_id
        client.set_tag(run_id, 'pipeline.status', 'winner_published')
        for path in files[1:]:
            client.log_artifact(run_id, str(path))
        publish_params(client, run_id, files[0], step=0)
        # Structured handoff; no parsing stdout for identity.
        Path('mlflow.env').write_text(f'MLFLOW_RUN_ID={run_id}\n')
        print(f'Published winner to run {run_id}')


if __name__ == '__main__':
    main()
