# Run the pipeline scripts locally

Run from the framework root, with project/ checked out at the intended commit
and its data accessible. Scripts read that fixed project directory. They do not
launch containers or activate Conda automatically. In the ml_dev container,
source `/etc/profile.d/wp21-environments.sh` in noninteractive Bash first.

The scripts use the WP21 packages already installed in the published image.
Training and offline Tcl synthesis do not require MLflow; publication and
conversion do. Start in `ml_dev`, then read the environment choices from your
project (the initial `mlflow-env` activation only supplies YAML parsing):

```bash
wp21_service activate mlflow-env
mkdir -p out
python scripts/ci_config.py project/params.yml > out/pipeline.env
set -a
source out/pipeline.env
set +a
```

The examples below use those exported names. For their YAML definition, see
[runtime configuration](pipeline.md#runtime-configuration).

For an existing image without the new activation hooks, run the following after
activating a model environment and before launching Python:

```bash
source scripts/runtime-libraries.sh
wp21_runtime_enable
```

Repeat `wp21_runtime_enable` after switching environments; it replaces its previous
paths rather than accumulating environment libraries. `wp21_runtime_disable`
restores the original variables. Newly built images apply this automatically for
built-in environments through Conda activation/deactivation hooks. `enable_gpu`
is also available after sourcing the helper; it configures libraries, not devices.

## 1. Train and select the winner

```bash
wp21_service activate "$WP21_TRAIN_ENV"
source scripts/runtime-libraries.sh
wp21_runtime_enable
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
wp21_service activate "$WP21_MLFLOW_ENV"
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
wp21_service activate "$WP21_HLS4ML_ENV"
export MLFLOW_RUN_ID="$WINNER_RUN_ID"
python scripts/convert.py --backend hls4ml --bundle conversion/hls4ml

wp21_service activate "$WP21_DA4ML_ENV"
export MLFLOW_RUN_ID="$WINNER_RUN_ID"
python scripts/convert.py --backend da4ml --bundle conversion/da4ml

# Alkaid (In-Development): requires a compatible HGQ plugin/package stack.
wp21_service activate "$WP21_ALKAID_ENV"
export MLFLOW_RUN_ID="$WINNER_RUN_ID"
python scripts/convert.py --backend alkaid --bundle conversion/alkaid
```

Run only the backend(s) you want locally. Each command downloads the saved model
from MLflow, creates its own child and writes a bundle. It does not retrain.
Conversion replaces the selected bundle directory; use a different path to keep
an earlier attempt. Configure hardware options in project params.yml before
training/publication, as conversion reads the published params.yml.

## 4. Synthesize a converted design

Run this step in the NGT vendor-tools image
`registry.cern.ch/ngt/lxplus-like:9-hls4ml-vivado2024`, with the same framework
workspace and `conversion/` bundles available. CI uses the
`cern-nextgen-highfrequency-3.8-4c` runner for this image. Locally you need the
corresponding vendor installation/licence access; `ml_dev` does not supply it.

```bash
# In the vendor-tools container, from the framework root:
source ~/.bashrc
# source /your/vendor/settings64.sh   # if not already initialized by the image
python3 scripts/synthesis_tcl.py --bundle conversion/hls4ml
python3 scripts/synthesis_tcl.py --bundle conversion/da4ml
python3 scripts/synthesis_tcl.py --bundle conversion/alkaid
```

This runs the generated Tcl builds without Conda activation or MLflow. It writes
`synthesis-results.json`, `synthesis-environment.json`, the generated RTL/reports,
and `synthesis-complete.json`. It does not yet update params.yml. Only completed
conversions can be synthesized; an explicitly disabled Alkaid bundle is skipped.

The older `scripts/synthesis.py` remains available to existing online callers,
but the commands above match the current CI separation.

## 5. Publish final files

Return to the `ml_dev` container with the same bundles. Restore the environment
names from `out/pipeline.env` and your MLflow authentication if this is a new
shell. Also restore `WINNER_RUN_ID` from the original `mlflow.env` when aggregating.
To publish one completed child (without rebuilding):

```bash
wp21_service activate "$WP21_MLFLOW_ENV"
python scripts/mlflow_synthesis_publish.py --bundle conversion/hls4ml
```

To collect all three on the winner, as CI does:

```bash
python scripts/mlflow_synthesis_publish.py \
  --bundles conversion/hls4ml conversion/alkaid conversion/da4ml \
  --parent-run-id "$WINNER_RUN_ID"
```

The publisher merges JSON synthesis results into each child's params.yml, then
uploads that file, its numeric metrics and synthesis artifacts. The
aggregate command also collects each completed bundle at backends/<backend>/
on the parent, alongside the original winner. It uploads available completed
backends even if another failed, then reports a partial status and exits nonzero.
An explicitly disabled Alkaid backend is recorded as skipped and does not fail
publication. All enabled backends are required. Retry publication after resolving the failed backend; no retraining is needed.

For reproduction, restore the recorded framework/project commits, image and
external data. The archive does not contain a project or dataset copy. Models
and completed manifests can be reused to resume at the corresponding step.

[Back to the framework guide](../README.md)
