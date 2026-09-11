# wp21_ml_framework/scripts/train.py
import os
import shutil
import json
from run_records import read_params, write_params, winner_metrics, snapshot
from pathlib import Path
import yaml

from project_objective import load_objective_factory
from wp21_train.savers import yml_adapter
from wp21_train.training.trainers.ml_utils_trainer import MLUtilsTrainer
from wp21_train.training.tuner import ObjectiveTuner
from wp21_train.selection.selector import Selector
from wp21_train.selection.finalizer import MLUtilsFinalizer
from wp21_train.callbacks.training_callbacks import MLUtilsCallbackFactory

# ---------------------------------------------------------
# Locate framework + project (project/ is a sibling of scripts/)
# ---------------------------------------------------------

framework_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
project_dir = os.path.join(framework_root, "project")

from npz_dataset import NpzDataset

params_file = os.path.join(project_dir, "params.yml")

pareto_root = os.path.join(framework_root, "out", "qat_pareto")
shutil.rmtree(pareto_root, ignore_errors=True)
os.makedirs(pareto_root, exist_ok=True)

# ---------------------------------------------------------
# Read params.yml
# ---------------------------------------------------------

params_adapter = yml_adapter(os.path.splitext(params_file)[0])
data_section, meta_section = params_adapter.read_data()
meta_cfg = meta_section["meta"]
cuts = meta_cfg.get("cuts", {})
data_paths = {
    key: str(Path(project_dir) / value)
    for key, value in meta_cfg["data_paths"].items()
}
make_objective = load_objective_factory(project_dir, meta_cfg)
with open(Path(project_dir) / meta_cfg["model_config"]) as stream:
    model_cfg = yaml.safe_load(stream)
input_name = next(iter(model_cfg["inputs"]))
import tensorflow as tf
tf.keras.utils.set_random_seed(meta_cfg.get("seed", model_cfg.get("random_state", 42)))

# ---------------------------------------------------------
# Dataset
# ---------------------------------------------------------

if meta_cfg.get("dataset_factory"):
    from project_objective import load_project_callable
    dataset = load_project_callable(project_dir, meta_cfg["dataset_factory"])(
        Path(project_dir), meta_cfg, model_cfg
    )
else:
    if len(model_cfg["inputs"]) != 1 or len(model_cfg["outputs"]) != 1:
        raise ValueError("Multiple inputs/outputs require meta.dataset_factory")
    dataset = NpzDataset(
        train_path=data_paths["train_path"],
        val_path=data_paths["val_path"],
        test_path=data_paths.get("test_path"),
        input_name=input_name,
        seed=meta_cfg.get("seed", 42),
    )

# ---------------------------------------------------------
# Project-supplied optimization callback
# ---------------------------------------------------------

callbacks_factory = MLUtilsCallbackFactory(
    objective_factory=make_objective,
    pareto_root=pareto_root,
)

# ---------------------------------------------------------
# Trainer / Tuner
# ---------------------------------------------------------

trainer = MLUtilsTrainer(
    params_config=params_file,
    dataset=dataset,
    callbacks_factory=callbacks_factory,
)

tuner = ObjectiveTuner("hat", trainer, pareto_root=pareto_root, cuts=cuts)

print("\n=== RUN ===")
tuner.run()

# ---------------------------------------------------------
# Select + finalize winner
# ---------------------------------------------------------

quantized = callbacks_factory.uses_hgq(trainer.resolved_config)
winner = Selector(direction=trainer.direction).select(
    trials=tuner.trials, pareto_root=pareto_root, cuts=cuts, quantized=quantized,
)
print("\n=== WINNER ===")
print(winner)

finalizer = MLUtilsFinalizer(
    trainer=trainer,
    output_dir=os.path.join(framework_root, "out"),
    trace_data=dataset.get_train_array() if quantized else None,
)
final_result = finalizer.finalize(winner=winner, trials=tuner.trials)
print("\n=== FINAL MODEL ===")
print(final_result)

print("\nTrain script passed.")
# Record the selected epoch/checkpoint, not the last epoch of another trial.
params = read_params(params_file)
params['data'] = winner_metrics(winner, tuner.trials[winner['trial']], meta_cfg['objective'])
write_params(Path(framework_root) / 'out/params.yml', params)
records = [dict(number=i, params=t.params, score=float(t.score.score),
                best_epoch=t.best_epoch,
                history={k: [float(v) for v in values] for k, values in t.history.items()})
           for i, t in enumerate(tuner.trials)]
(Path(framework_root) / 'out/trials.json').write_text(json.dumps(records, indent=2))
snapshot(framework_root, Path(framework_root) / 'out', params)
