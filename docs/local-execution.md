# Run the CI scripts locally, step by step

The Python scripts can be run directly without GitLab Runner. Training can run
on its own; publication, conversion and synthesis use MLflow. These commands
perform real training/builds and, where indicated, write to your tracking server.
Use a separate local experiment when exploring a configuration.

Run the commands in Bash, from the **framework repository root** containing
`scripts/` and `project/`. Inside a container, change to the mounted framework
root; the launcher may mount a user project rather than the whole framework.
The training script locates project/ relative to itself and currently has no
`--project` argument. Other scripts also use paths relative to your working
directory. Keep the working directory consistent between steps.

### 1. Prepare the project and environments

For a fresh framework checkout, initialize its pinned project:

```bash
git submodule update --init project
```

Skip that command if you intentionally have a different local project revision
checked out. Review project/params.yml, model.yml, dataset.py and objective.py;
all declared data files must be accessible in your local/container filesystem.
The scripts use your working files, including uncommitted edits, but record
only the project commit SHA. Commit changes first when you need traceability;
project source/data are not copied into output artifacts. A project Git checkout
or committed framework project gitlink is required.

| Step | Required environment |
| --- | --- |
| Train, publish winner, hls4ml conversion | Compatible train_v2 packages and the Conda environment named by meta.env_name |
| Alkaid conversion (In-Development) | Same base environment plus the isolated Alkaid installation below |
| Synthesis | Python, PyYAML, MLflow, Vitis HLS 2024.1 or Vivado, and applicable licenses |
| Final publication | Python, PyYAML, MLflow and tracking/artifact-store access; no GPU or vendor tools required |

Use the images in `ci/_shared.yml` or equivalent local installations. Merely
cloning wp21_train does not install it. If you change containers between steps,
mount the same framework directory so out/, conversion/ and the run-ID files
remain available, and set the MLflow environment variables in each shell.

Activate the training environment before steps 2–4. If Conda is already
initialized, run `conda activate <env_name>`; otherwise, inside the training image:

```bash
LOCAL_ENV=$(awk '$1 == "env_name:" {print $2; exit}' project/params.yml)
test -n "$LOCAL_ENV"
# CONDA_DIR must be the actual installation directory in this environment.
# The CI fallback is /opt/miniforge3; override it if your installation differs.
set +u
source "${CONDA_DIR:-/opt/miniforge3}/etc/profile.d/conda.sh"
conda activate "$LOCAL_ENV"
```

Disabling nounset during activation avoids failures in third-party activation
hooks. You may restore `set -u` afterwards if desired. Execute each subsequent
step only after the previous command succeeds; these instructions do not impose
the CI three-hour job timeouts on local processes.

### 2. Train and select the winner

```bash
python scripts/train_v2.py
```

This uses the configured dataset/objective factories and search settings. It
writes out/params.yml, winner.keras, winner.yml, trials.json and reproduce.tar.gz.
It does not publish to MLflow. You can stop here for local training only.

Repeated training writes to the same out/ directory and clears the temporary
QAT Pareto directory. Keep results you need in a separate directory before
starting another run. The default project enables dynamic HGQ training; use the
project guide if you want a smaller fixed floating-point experiment first.

### 3. Configure MLflow and publish the winner

For explicitly named local experiments, clear inherited GitLab routing variables:

```bash
unset CI CI_MERGE_REQUEST_SOURCE_BRANCH_NAME CI_COMMIT_BRANCH CI_COMMIT_TAG
export MLFLOW_TRACKING_URI='https://YOUR-MLFLOW-SERVER'
export MLFLOW_EXPERIMENT_NAME='wp21_ml_framework/local/YOUR_PROJECT'
```

Replace both values with your server and chosen experiment. The scripts do not
start an MLflow server. The tracking server and its artifact store must both be
reachable, and your account must be allowed to create/write runs and artifacts.

For username/password authentication, obtain the password interactively:

```bash
unset MLFLOW_TRACKING_TOKEN
export MLFLOW_TRACKING_USERNAME='YOUR-CERN-EMAIL'
read -r -s -p 'MLflow password: ' MLFLOW_TRACKING_PASSWORD
printf '\n'
export MLFLOW_TRACKING_PASSWORD
```

If your server supports bearer tokens, set MLFLOW_TRACKING_TOKEN instead and
unset the username/password variables. Local execution does not inherit GitLab
CI variables or default the username to your email. Credentials should not be
written into project YAML, committed scripts or the run-ID files.

Publish the outputs of step 2, then load the generated **parent** run ID:

```bash
python scripts/ml_flow_publish.py
set -a
source mlflow.env
set +a
export WINNER_RUN_ID="$MLFLOW_RUN_ID"
```

Each publication creates a new training run. mlflow.env contains only its run
ID; it is the local equivalent of GitLab's dotenv handoff. `set -a` exports that
value so Python subprocesses can read it.

To start from an existing published winner instead, skip training/publication
and set `WINNER_RUN_ID` to that parent run's ID. It must contain all five expected
artifacts: params.yml, winner.yml, winner.keras, trials.json and reproduce.tar.gz.

### 4. Convert the published winner with hls4ml

In the training environment, pass the parent run ID to conversion:

```bash
export MLFLOW_RUN_ID="$WINNER_RUN_ID"
python scripts/convert.py --backend hls4ml --bundle conversion/hls4ml
```

Conversion downloads the winner and configuration from MLflow, creates a new
backend child run, writes the build project and records its ID in
conversion/hls4ml/run.env. It does not retrain or synthesize. Changes made only
to local project/params.yml after publication do not change this downloaded
configuration.

The conversion command replaces its chosen local bundle directory on each run
and creates a new child run. To retain an earlier bundle, choose a new --bundle
path and use that same path for the following steps.

### 5. Synthesize the hls4ml build project

Switch to an environment with the FPGA tools if necessary. Restore your MLflow
connection/authentication variables and return to the same framework directory.
Initialize the vendor environment so vitis_hls is on PATH; the adapter also
recognizes /opt/Xilinx/Vitis_HLS/2024.1/bin/vitis_hls.

Load the **child** ID before running synthesis:

```bash
set -a
source conversion/hls4ml/run.env
set +a
python scripts/synthesis.py --bundle conversion/hls4ml --defer-publish
```

This builds the design and updates the bundle's params.yml with synthesis
metrics. --defer-publish matches CI: completed results are uploaded in step 6.
Synthesis still needs MLflow access for status updates and partial failure logs.
The bundle manifest must match MLFLOW_RUN_ID; passing the parent ID is an error.

### 6. Publish completed hardware files and metrics

```bash
set -a
source conversion/hls4ml/run.env
set +a
python scripts/mlflow_synthesis_publish.py --bundle conversion/hls4ml
```

This uploads generated hardware files/reports under synthesis/, the environment
record, and the updated root params.yml and metrics to the same child run. It
marks the child finished. A completed synthesis bundle is required. If upload
fails, retry this command without rerunning conversion or synthesis.

### 7. Optional local Alkaid path (In-Development)

Return to the training environment. Start conversion from the **winner parent**,
not the hls4ml child. If using a new shell, reload the parent from mlflow.env or
set WINNER_RUN_ID explicitly before these commands:

```bash
python -m venv --system-site-packages .alkaid-venv
.alkaid-venv/bin/python -m pip install 'numpy>=1.26.4,<2' 'alkaid==0.8.1'
export MLFLOW_RUN_ID="$WINNER_RUN_ID"
.alkaid-venv/bin/python scripts/convert.py --backend alkaid --bundle conversion/alkaid
```

Use an HGQ2 winner supported by Alkaid. Next, in the FPGA environment with Vivado
on PATH and the same MLflow variables set:

```bash
set -a
source conversion/alkaid/run.env
set +a
python scripts/synthesis.py --bundle conversion/alkaid --defer-publish
python scripts/mlflow_synthesis_publish.py --bundle conversion/alkaid
```

This produces a separate Alkaid child run. Running hls4ml locally does not
require running Alkaid; the manual commands select which path you execute.

### Resuming a local run

| What you already have | Where to resume |
| --- | --- |
| Complete out/ winner artifacts | Step 3: publish them |
| Published training winner | Set WINNER_RUN_ID, then step 4 or 7 |
| Successful conversion bundle and its run.env | Step 5 for that bundle, using its child ID |
| Successful synthesis bundle including synthesis-complete.json | Step 6 for that bundle |

When changing shells, reload connection credentials and the appropriate run.env;
MLFLOW_RUN_ID is not persisted globally. If downloading a conversion snapshot
from MLflow, its child ID can be obtained from manifest.json: the uploaded
conversion snapshot precedes creation of the local run.env file. Set
MLFLOW_RUN_ID to that child ID explicitly before synthesis. Keep the full bundle
structure and matching scripts/tool versions.


[Back to the framework guide](../README.md)
