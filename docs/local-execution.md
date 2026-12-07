# Run the pipeline standalone

Run from the framework root, with project/ checked out at the intended commit
and its data accessible. Scripts read that fixed project directory. They do not
launch containers or activate Conda automatically. In the ml_dev container,
source `/etc/profile.d/wp21-environments.sh` in noninteractive Bash first.

The scripts use the WP21 packages already installed in the published image.
Training and conversion/synthesis with `--debug` do not require MLflow.
Without `--debug`, conversion uses MLflow; publication always requires it. Start in `ml_dev`, then read the environment choices from your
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

## Standalone workflow without MLflow

Follow the environment setup above, then run the steps below. No GitLab pipeline
or MLflow credentials are needed. The project must still have a Git commit for
provenance, and its dataset must be accessible inside the container.

### Train

```bash
wp21_service activate "$WP21_TRAIN_ENV"
source scripts/runtime-libraries.sh
wp21_runtime_enable
python scripts/train_v2.py
```

Training writes the selected model to `out/winner.keras` and its configuration
to `out/params.yml`. Conversion needs both files. If training fails to select a
winner, resolve that failure first. Training clears `out/qat_pareto`; preserve
any previous results you need before retraining.

### Recover after an interrupted scan

With WP21 Train 0.14.0 and the updated training script, `out/current_winner/`
contains the best completed eligible model and its params. Use that directory
as `--input-dir` in debug conversion to recover without completing the scan.
The current trial cannot be resumed from this bundle. On a normal completion,
continue using the finalized files in `out/` as below.

### Convert

Choose one or more backends. Each uses the same finalized winner:

```bash
wp21_service activate "$WP21_HLS4ML_ENV"
wp21_runtime_enable
python scripts/convert.py --backend hls4ml --debug --bundle conversion/hls4ml

wp21_service activate "$WP21_DA4ML_ENV"
wp21_runtime_enable
python scripts/convert.py --backend da4ml --debug --bundle conversion/da4ml

# Alkaid is in development and needs a compatible HGQ plugin/package stack.
wp21_service activate "$WP21_ALKAID_ENV"
wp21_runtime_enable
python scripts/convert.py --backend alkaid --debug --bundle conversion/alkaid
```

`--debug` reads `out/` by default; use `--input-dir PATH` for another finalized
training directory. Options come from that directory's `params.yml`, not later
edits to `project/params.yml`. To test changed conversion settings, copy the
winner files to a separate input directory and edit its `params.yml`.

Each successful conversion writes `manifest.json` and the generated project
inside its bundle. Debug conversion refuses an existing bundle: use a fresh
name such as `conversion/da4ml-run2` for another attempt. A failed conversion
can leave an incomplete directory; it is not ready for synthesis.

### Synthesize

Use a shell with the vendor tools and licences available, such as the NGT image
`registry.cern.ch/ngt/lxplus-like:9-hls4ml-vivado2024`. Mount the same workspace
and run from its root. The `ml_dev` image alone does not supply these tools.
Initialize the vendor environment if needed, then run only completed backends:

```bash
python3 scripts/synthesis.py --backend hls4ml --debug --bundle conversion/hls4ml
python3 scripts/synthesis.py --backend da4ml --debug --bundle conversion/da4ml
python3 scripts/synthesis.py --backend alkaid --debug --bundle conversion/alkaid
```

**Use the same `--bundle` path for conversion and synthesis.** Without an
explicit path, debug conversion defaults to `<input-dir>/conversion/<backend>`
and debug synthesis defaults to `out/conversion/<backend>`. Thus a conversion
saved to `conversion/da4ml` requires that explicit path during synthesis too.

Debug mode runs real vendor builds; it is not a dry run. The Vivado backend
runs synthesis and implementation. Successful builds write
`synthesis-results.json`, `synthesis-environment.json` and
`synthesis-complete.json` inside the bundle, alongside the design and reports.
Nothing is uploaded to MLflow. Preserve or copy the bundle to keep the results.

For detailed options, see [conversion and synthesis debugging](pipeline.md#local-conversion-and-synthesis-debugging).

## Local workflow with MLflow

Use the following alternative when you want to publish a winner and track its
hardware results. Debug bundles are local artifacts, not MLflow child runs;
start a new tracked conversion from a published winner for this workflow.

### 1. Train and select the winner

```bash
wp21_service activate "$WP21_TRAIN_ENV"
source scripts/runtime-libraries.sh
wp21_runtime_enable
python scripts/train_v2.py
```

This produces out/winner.keras, winner.yml, params.yml, trials.json and
reproduce.tar.gz. Stop here for a training-only run.

### 2. Publish the winner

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

### 3. Convert with the desired backend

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

### 4. Synthesize a converted design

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

The commands above match the current CI separation. `scripts/synthesis.py`
also supports tracked builds; its `--debug` route is documented in the
[standalone workflow](#standalone-workflow-without-mlflow).

### 5. Publish final files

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

## Resume an interrupted training search

In `project/params.yml`, add these fields to your existing `meta` mapping:

```yaml
meta:
  state_file: ../out/search_state/state.json
  seed: 42
  deterministic: true
```

Run `python scripts/train_v2.py` in `train-env`. Run the same command after a
crash: completed trials are restored and an interrupted trial restarts from epoch
zero with the same configuration. Keep the entire `out/search_state/` folder on
persistent storage. Omit `state_file` for a fresh search without checkpoints; use
a different folder for a new checkpointed experiment. `trials` remains the total
budget across restarts. Use the updated WP21 Train package and framework together.

The train CI job includes `out/` as an artifact even on failure, with two-day
retention. Download/extract a previous job's artifacts into the framework root
before restarting. CI Retry does not automatically restore the previous job's
artifacts, and an abruptly lost runner may not upload them.

The WP21 Train **Winner recovery and stopping** guide in the documentation sidebar
explains every recovery file, compatibility checks, logging interaction and the
winner's epoch/seed metadata. Exact trained weights are in `winner.keras`;
retraining `winner.yml` is a new run, not a guarantee of identical weights.


Local MLflow publication also records the execution username, independently of
server credentials. See [run submitter and shared MLflow accounts](pipeline.md#run-submitter-and-shared-mlflow-accounts)
for CI attribution, container behavior and filtering runs by user.
