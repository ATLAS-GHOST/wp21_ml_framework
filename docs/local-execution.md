# Run the pipeline scripts locally

Run from the framework root, with project/ checked out at the intended commit
and its data accessible. Scripts read that fixed project directory. They do not
launch containers or activate Conda automatically. In the ml_dev container,
source `/etc/profile.d/wp21-environments.sh` in noninteractive Bash first.

The image uses the published WP21 Train version, not your local checkout.
Check the [release limitations](pipeline.md#runtime-configuration) before using
the development project's latest features. The training script does not require
MLflow; later steps do.

## 1. Train and select the winner

```bash
wp21_service activate train-env
python scripts/train_v2.py
```

This produces out/winner.keras, winner.yml, params.yml, trials.json and
reproduce.tar.gz. Stop here for a training-only run.

## 2. Publish the winner

Set MLFLOW_TRACKING_URI and the authentication variables your server accepts
(MLFLOW_TRACKING_USERNAME/MLFLOW_TRACKING_PASSWORD or MLFLOW_TRACKING_TOKEN).
For a non-CI run set MLFLOW_EXPERIMENT_NAME to your experiment. Supply credentials
through your shell/secret manager, not source-controlled files.

```bash
wp21_service activate mlflow-env
python scripts/ml_flow_publish.py
set -a
source mlflow.env
set +a
export WINNER_RUN_ID="$MLFLOW_RUN_ID"
```

Each invocation creates a new parent run. Retain WINNER_RUN_ID to publish or
convert against that same winner.

## 3. Convert with the desired backend

```bash
wp21_service activate hls4ml-env
export MLFLOW_RUN_ID="$WINNER_RUN_ID"
python scripts/convert.py --backend hls4ml --bundle conversion/hls4ml

wp21_service activate da4ml-env
export MLFLOW_RUN_ID="$WINNER_RUN_ID"
python scripts/convert.py --backend da4ml --bundle conversion/da4ml

# Alkaid (In-Development): requires a compatible HGQ plugin/package stack.
wp21_service activate alkaid-env
export MLFLOW_RUN_ID="$WINNER_RUN_ID"
python scripts/convert.py --backend alkaid --bundle conversion/alkaid
```

Run only the backend(s) you want locally. Each command downloads the saved model
from MLflow, creates its own child and writes a bundle. It does not retrain.
Conversion replaces the selected bundle directory; use a different path to keep
an earlier attempt. Configure hardware options in project params.yml before
training/publication, as conversion reads the published params.yml.

## 4. Synthesize a converted design

Mount/install the matching vendor tools and licences. Source their settings.sh
if needed. Use the publication environment for the controller; generated designs
are built by external Vitis/Vivado commands.

```bash
wp21_service activate mlflow-env
# source /your/vendor/settings64.sh
python scripts/synthesis.py --bundle conversion/hls4ml --defer-publish
python scripts/synthesis.py --bundle conversion/da4ml --defer-publish
python scripts/synthesis.py --bundle conversion/alkaid --defer-publish
```

Only run commands for completed conversions. The child ID is read from
manifest.json, so do not source competing child run.env files. Synthesis writes
updated params.yml, tool reports, RTL and synthesis-complete.json. MLflow access
is still required for status updates and failure logs.

## 5. Publish final files

To publish one completed child (without rebuilding):

```bash
wp21_service activate mlflow-env
python scripts/mlflow_synthesis_publish.py --bundle conversion/hls4ml
```

To collect all three on the winner, as CI does:

```bash
python scripts/mlflow_synthesis_publish.py \
  --bundles conversion/hls4ml conversion/alkaid conversion/da4ml \
  --parent-run-id "$WINNER_RUN_ID"
```

The child receives synthesis files and its updated params.yml/metrics. The
aggregate command also collects each completed bundle at backends/<backend>/
on the parent, alongside the original winner. It uploads available completed
backends even if another failed, then reports a partial status and exits nonzero.
Retry publication after resolving the failed backend; no retraining is needed.

For reproduction, restore the recorded framework/project commits, image and
external data. The archive does not contain a project or dataset copy. Models
and completed manifests can be reused to resume at the corresponding step.

[Back to the framework guide](../README.md)
