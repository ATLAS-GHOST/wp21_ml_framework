# wp21_ml_framework/scripts/train.py
import os
import shutil
import json
import hashlib
from functools import partial
from run_records import read_params, write_params, winner_metrics, snapshot, project_commit
from pathlib import Path
import yaml

from project_objective import load_objective_factory
from wp21_train.savers import yml_adapter
from wp21_train.training.trainers.ml_utils_trainer import MLUtilsTrainer
from wp21_train.training.tuner import ObjectiveTuner
from wp21_train.selection.selector import Selector
from wp21_train.selection.finalizer import MLUtilsFinalizer
from wp21_train.selection.rolling_winner import RollingWinner
from wp21_train.callbacks.training_callbacks import MLUtilsCallbackFactory


def make_worker_trainer(params_file, pareto_root):
    """Rebuild runtime inputs after the subprocess's GPU mask is installed."""
    from pathlib import Path
    import yaml
    import tensorflow as tf
    from project_dataset import load_dataset
    from project_objective import load_objective_factory
    from wp21_train.callbacks.training_callbacks import MLUtilsCallbackFactory
    from wp21_train.training.trainers.ml_utils_trainer import MLUtilsTrainer

    params_file = Path(params_file)
    meta = yaml.safe_load(params_file.read_text())['meta']
    model = yaml.safe_load((params_file.parent / meta['model_config']).read_text())
    for device in tf.config.list_physical_devices('GPU'):
        tf.config.experimental.set_memory_growth(device, True)
    tf.keras.utils.set_random_seed(meta.get('seed', model.get('random_state', 42)))
    if meta.get('deterministic', False):
        tf.config.experimental.enable_op_determinism()
    callbacks = MLUtilsCallbackFactory(
        objective_factory=load_objective_factory(params_file.parent, meta),
        pareto_root=pareto_root,
        freeze_patience=meta.get('freeze_patience', 10),
        freeze_tolerance=meta.get('freeze_tolerance', 0.0),
    )
    return MLUtilsTrainer(params_file, load_dataset(params_file.parent, meta, model),
                          callbacks_factory=callbacks)

# ---------------------------------------------------------
# Locate framework + project (project/ is a sibling of scripts/)
# ---------------------------------------------------------

framework_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
project_dir    = os.path.join(framework_root, "project")

from project_dataset import load_dataset

params_file = os.path.join(project_dir, "params.yml")
project_sha = project_commit(framework_root)

pareto_root = os.path.join(framework_root, "out", "qat_pareto")

# ---------------------------------------------------------
# Read params.yml
# ---------------------------------------------------------

params_adapter             = yml_adapter(os.path.splitext(params_file)[0])
data_section, meta_section = params_adapter.read_data()
meta_cfg                   = meta_section["meta"]
# Recovery validates and restores its working Pareto tree under its own lock.
if meta_cfg.get('state_file') is None:
    shutil.rmtree(pareto_root, ignore_errors=True)
os.makedirs(pareto_root, exist_ok=True)
cuts                       = meta_cfg.get("cuts", {})
make_objective             = load_objective_factory(project_dir, meta_cfg)
with open(Path(project_dir) / meta_cfg["model_config"]) as stream:
    model_cfg = yaml.safe_load(stream)
import tensorflow as tf
for device in tf.config.list_physical_devices('GPU'):
    tf.config.experimental.set_memory_growth(device, True)
tf.keras.utils.set_random_seed(meta_cfg.get("seed", model_cfg.get("random_state", 42)))
if meta_cfg.get('deterministic', False):
    tf.config.experimental.enable_op_determinism()

# ---------------------------------------------------------
# Dataset
# ---------------------------------------------------------

dataset = load_dataset(Path(project_dir), meta_cfg, model_cfg)

# ---------------------------------------------------------
# Project-supplied optimization callback
# ---------------------------------------------------------

callbacks_factory = MLUtilsCallbackFactory(
    objective_factory=make_objective,
    pareto_root=pareto_root,
    freeze_patience=meta_cfg.get("freeze_patience", 10),
    freeze_tolerance=meta_cfg.get("freeze_tolerance", 0.0),
)

# ---------------------------------------------------------
# Trainer / Tuner
# ---------------------------------------------------------

trainer = MLUtilsTrainer(
    params_config=params_file,
    dataset=dataset,
    callbacks_factory=callbacks_factory,
)

# Reject restored experiments whose project code or training entry point changed.
trainer.meta['recovery_identity'] = {
    'project_commit': project_sha,
    'training_script': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    'project_python': {str(path.relative_to(project_dir)): hashlib.sha256(path.read_bytes()).hexdigest()
                       for path in sorted(Path(project_dir).rglob('*.py'))
                       if '.git' not in path.parts and '__pycache__' not in path.parts},
}
quantized  = callbacks_factory.uses_hgq(trainer.model_config)
trace_data = dataset.get_train_array() if quantized else None


def save_current_winner(directory, selected, trials):
    # Rolling exports run alongside workers; keep them off the training GPUs.
    with tf.device('/CPU:0'):
        MLUtilsFinalizer(trainer, directory, trace_data=trace_data).finalize(
            selected, trials, save_archive=False)
    current = read_params(params_file)
    current['data'] = winner_metrics(selected, trials[selected['trial']], meta_cfg['objective'])
    current['data']['project_commit_sha'] = project_sha
    current['meta'].pop('state_file', None)
    current['meta']['model_config'] = 'winner.yml'
    current['meta']['trials'] = 1
    write_params(directory / 'params.yml', current)


rolling_winner = RollingWinner(Path(framework_root) / 'out/current_winner',
                               save_current_winner, quantized=quantized)
tuner = ObjectiveTuner("hat", trainer, pareto_root=pareto_root, cuts=cuts,
                       on_trial_end=rolling_winner,
                       trainer_factory=partial(make_worker_trainer, params_file, pareto_root))

print("\n=== RUN ===")
tuner.run()

# ---------------------------------------------------------
# Select + finalize winner
# ---------------------------------------------------------

quantized = callbacks_factory.uses_hgq(trainer.model_config)
winner    = Selector(direction=trainer.direction).select(
    trials=tuner.trials, pareto_root=pareto_root, cuts=cuts, quantized=quantized,
)
print("\n=== WINNER ===")
print(winner)

finalizer    = MLUtilsFinalizer(
    trainer=trainer,
    output_dir=os.path.join(framework_root, "out"),
    trace_data=trace_data,
)
final_result = finalizer.finalize(winner=winner, trials=tuner.trials)
print("\n=== FINAL MODEL ===")
print(final_result)

print("\nTrain script passed.")
# Record the selected epoch/checkpoint, not the last epoch of another trial.
params                               = read_params(params_file)
params['data']                       = winner_metrics(winner, tuner.trials[winner['trial']], meta_cfg['objective'])
params['data']['project_commit_sha'] = project_sha
params['meta'].pop('state_file', None)
params['meta']['model_config'] = 'winner.yml'
params['meta']['trials'] = 1
write_params(Path(framework_root) / 'out/params.yml', params)
records = [dict(number=i, params=t.params, score=float(t.score.score),
                best_epoch=t.best_epoch,
                history={k: [float(v) for v in values] for k, values in t.history.items()})
           for i, t in enumerate(tuner.trials)]
(Path(framework_root) / 'out/trials.json').write_text(json.dumps(records, indent=2))
snapshot(framework_root, Path(framework_root) / 'out', params)
