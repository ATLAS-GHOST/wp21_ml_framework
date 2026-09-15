# WP21 ML Framework

WP21 ML Framework runs a user project through training/optimization, MLflow
publication, hardware conversion and synthesis. It also provides optional local
container launchers. Start with **Add your project to the pipeline** below for CI;
use [Run the CI scripts locally](#run-the-ci-scripts-locally-step-by-step) for
manual execution or **How to use (standalone)** for interactive container setup.

A project can use WP21 ML Utils and WP21 Train locally without this repository.
The [dummy project guide](project/README.md) explains its model, dataset and
objective contracts. This README explains how to connect those pieces to CI.

## Where to make a change

| You want to change… | Edit here | Responsibility |
| --- | --- | --- |
| Architecture, layer parameters, training loss or model search space | Your project's `model.yml` | User project |
| File formats, dataset splits, features, targets or preprocessing | Your project's `dataset.py` | User project |
| Optimization score, class selection or metric calculation | Your project's `objective.py` | User project |
| Dataset paths, factory references, trial count, objective direction or hardware target | Your project's `params.yml` | User project |
| Which project/version an algorithm branch runs | Framework `.gitmodules` and committed `project/` submodule pointer | Framework branch |
| MLflow access | Framework fork's GitLab CI/CD variables | CI configuration |
| Job ordering, runner tags, artifact transfer or publication | Framework `ci/` and `scripts/` | Infrastructure |
| Reusable trainers, search algorithms or objective APIs | `wp21_train` package repository | Library |
| Installed package versions or tool binaries | Docker builder and published images | Runtime environment |

`scripts/project_dataset.py` and `scripts/project_objective.py` load and validate
user-provided components. They do not read NPZ data or calculate jet-tagging AUC.
Those implementations live in `project/dataset.py` and `project/objective.py`.
You should not need to edit the shared loaders to change your model or data.

## Add your project to the pipeline

1. **Prepare a user project.** Start from the dummy project and keep `model.yml`,
   `params.yml`, `dataset.py`, `objective.py` and declared dataset inputs in your
   repository. Edit the model, data reader and objective together so their input
   names, feature shapes, target encoding and output names agree.
2. **Configure training.** Set `meta.model_config`, `meta.dataset_factory`,
   `meta.data_paths`, `meta.objective_factory`, `meta.objective`, `meta.direction`
   and `meta.env_name`. The supplied entry points are `dataset.py:NpzDataset` and
   `objective.py:make_objective`. Search settings belong in params.yml; ML Utils
   architecture search specifications belong in model.yml. See the
   [project configuration example](project/README.md#organize-paramsyml).
3. **Check the runtime.** The published training image must contain compatible
   WP21 Train, ML Utils, TensorFlow/HGQ and all project-specific imports. The
   environment named by `meta.env_name` must exist. Updating the training-library
   submodule alone does not update the package installed in CI.
4. **Connect the project.** In your framework algorithm branch, replace the
   `project` submodule URL with your repository and pin the desired commit.
   Publish that project commit before pushing the framework pointer. Use the
   commands below from a checkout with no uncommitted project changes.
5. **Configure services and hardware.** Set MLflow variables in the framework
   fork, grant its job token read access to the project repository, and select
   a supported FPGA target in `meta.conversion`. The runner needs the appropriate
   vendor tools and licenses. See Runtime configuration below.
6. **Push the framework branch.** CI checks out the pinned project, trains and
   publishes the winner, then runs conversion, synthesis and final publication.
   A project-only push does not update that pinned commit. Both hardware paths
   are currently enabled; Alkaid is (In-Development), not an optional switch in
   params.yml. Disabling that path requires an infrastructure CI change.

Example submodule update from the framework root (replace both placeholders):

```bash
git submodule update --init project
git submodule set-url project https://gitlab.cern.ch/YOUR_GROUP/YOUR_PROJECT.git
git submodule sync -- project
git -C project fetch origin
git -C project checkout YOUR_PUBLISHED_PROJECT_COMMIT
git add .gitmodules project
git commit -m "Use the configured ML project revision"
git push
```

For subsequent revisions of the same project, fetch and check out the new
published commit in project/, then commit and push only the updated gitlink.
`git submodule update` checks out the recorded commit, not automatically the
latest project branch. The optional `.gitmodules` branch setting does not change
that behavior.

## Current assumptions and limits

| Area | Current contract |
| --- | --- |
| Model entry point | ML Utils `model.yml`; this CI runner does not automatically route arbitrary `.keras` or Torch models to the new WP21 Train adapters |
| Dataset construction | `factory(project_dir: Path, meta: dict, model_config: dict)` returns a callable yielding unbatched `(train_ds, val_ds)` |
| Data formats | Project-defined; only the dummy reader assumes NPZ `X`/`y` and one input/output |
| Objective construction | `make_objective(resolved_config)` loads project evaluation data and returns a fresh legacy-compatible callback whose name matches `meta.objective` |
| Resolved configuration | Concrete ML Utils model configuration for that trial; it is not the full params.yml metadata |
| Additional datasets/settings | The project objective reads its own YAML and evaluation datasets; arbitrary YAML kwargs are not injected automatically |
| Quantization | HGQ-compatible model layers, callbacks and `get_train_array()` tracing inputs must agree; the dummy model enables HGQ |
| Hardware | Supported layers and serialization are required; successful training alone does not guarantee conversion. Alkaid expects the HGQ2 path and remains (In-Development) |
| Input availability | Files must be present in the checkout or accessible from the CI runner; a developer's local absolute path is not automatically mounted |
| Reproduction | Declare input files under `meta.data_paths`; retain preprocessing state and dependencies. External services and undeclared inputs are not automatically captured |
| Evaluation | Validation drives selection; the current runner does not automatically evaluate the test split |

The framework currently uses the legacy MLUtilsTrainer/ObjectiveTuner callback
integration. The newer WP21 Train interfaces support broader standalone use,
but installing that library does not migrate this pipeline automatically. One-argument project factories receive resolved_config and own their evaluation
data. Existing two-argument factories still receive `(valid_ds, resolved_config)`
through the compatibility adapter. The underlying WP21 Train callback API is
unchanged; YAML settings are read explicitly by project code.

To check training locally in a compatible image, from the framework root run
`python scripts/train_v2.py` after activating the configured environment. This
executes training and writes out/; it does not itself perform MLflow publication
or hardware conversion. For simpler project-only training, use the dummy
project's standalone example.

## CI pipeline

`pipeline_v2` is intended to merge into `dev`. Algorithm branches are created
from `dev` and point their `project/` submodule at their own ML project. Commit
and push a new submodule pointer in the framework branch to execute its pipeline;
a push to the project repository alone does not update the framework pointer.
The current CI also runs on other framework changes.

```text
setup → train → mlflow-post
                 ├→ hls4ml-stage → synthesis-stage → mlflow-hls4ml-final
                 └→ alkaid-stage → alkaid-synthesis-stage → mlflow-alkaid-final
                    (In-Development)
```

- **setup** fetches the project at its pinned commit using the GitLab job token.
- **train** uses `model.yml`, `params.yml` and the project objective callback to
  tune/select/finalize a model. It writes the selected trial/epoch metrics into
  `out/params.yml.data`, plus the winner, trial histories and reproduction archive.
- **mlflow-post** creates a run in the branch's experiment and uploads these
  outputs. Every numeric field of `params.yml.data` becomes an MLflow metric.
- **hls4ml** creates a linked child run, downloads the winner and parameters from
  the parent training run and dispatches the hls4ml adapter. The supplied adapter generates a Vitis HLS
  project with `graph.write()`; it does not compile or synthesize the hardware.
  It records a manifest and passes the portable `conversion/` directory onward.
- **synthesis** selects the manifest's adapter, builds the generated project and
  adds resources to the bundle's `params.yml.data.synthesis`. It saves the build
  outputs and completion record as GitLab artifacts.
- **mlflow-final** uploads completed build outputs (reports, logs, VHDL and Verilog
  when generated), replaces the matching child run's `params.yml`, logs its
  updated metrics and marks the child finished.
- **alkaid (In-Development)** runs alongside hls4ml. It creates its own child run, traces the same
  HGQ2 winner, generates pipelined RTL candidates, selects one using surrogate
  constraints and passes its build directory to the independent Vivado job.
  Vivado runs out-of-context synthesis, placement and routing using Alkaid's
  generated script; resources, timing slack, reports and RTL go to the Alkaid child.

Nested metric keys use `/`, for example `synthesis/LUT` and
`synthesis/latency_cycles`. Metric updates retain MLflow history; the latest values
reflect the updated YAML. `data` is reserved for finite numeric metrics; put
configuration and textual metadata in `meta`. The project source YAML stays
unchanged. The `pipeline.status` tag distinguishes conversion/synthesis pending,
running, success and failure. A failed synthesis retains the uploaded model and
attempts to upload partial logs; GitLab also retains its build directory.

### Project contract and generic infrastructure

See [the project guide](project/README.md) for the model schema and objective API.
The infrastructure does not hardcode an algorithm, input name, class count or
objective. Each project must provide a dataset class selected by
`meta.dataset_factory: dataset.py:NpzDataset`. The example class reads NPZ arrays
`X` and `y`; storage formats and preprocessing belong to the project. Existing
factory functions with the same constructor arguments remain supported. See
[the dataset adapter contract](project/README.md#dataset-adapter-contract).
Projects supply the architecture and custom callbacks; the installed
ML Utils/Keras libraries must support their layers. Custom Keras classes must be
registered/importable in the conversion environment via
`meta.conversion.custom_objects_modules`.

Training currently supports the ML Utils/Keras trainer, not arbitrary training
libraries. The hardware paths are hls4ml → Vitis and Alkaid → Vivado (In-Development).
Neither supports every trainable Keras model. A new hardware backend requires an infrastructure
adapter and a runner image containing its tools.

`meta.conversion` configures conversion, for example:

```yaml
conversion:
  adapter: hls4ml
  backend: Vitis
  part: xcu250-figd2104-2L-e
  clock_period: 5
  io_type: io_parallel
  precision: ap_fixed<16,6>
```

`precision` is an optional accumulator/result override. `hls_config` can override
hls4ml configuration sections; unspecified configuration comes from the model.
Target device and algorithm choices belong in the project YAML.

Conversion adapters live in `scripts/converters/` and implement
`convert(model_path, bundle_dir, options)`. They write their build inputs inside
the bundle and return `synthesis_backend`, relative `build_dir`, and `settings`.
The dispatcher adds `schema_version: 1`, the exact MLflow `run_id`, and converter
name to `manifest.json`. Build paths must stay inside the bundle.

Synthesis adapters live in `scripts/synthesis_backends/` and implement
`synthesize(build_dir, settings) -> dict` of finite numeric metrics. They must
raise on failure and leave output files/logs under `build_dir`. The synthesis runner handles validation and local YAML updates; the final
publisher handles completed artifact upload and MLflow metrics. It imports
neither hls4ml nor TensorFlow. Another converter can target the same synthesis
adapter, or introduce another adapter without changing the runner. The current
conversion jobs explicitly select `hls4ml` or `alkaid` and both belong to the
`conversion` stage. The synthesis jobs receive only their matching conversion
artifacts and child run IDs; neither waits for the other backend.

### Alkaid settings (In-Development)

Keep the HGQ2 winner and training objective unchanged. `meta.alkaid` controls only
hardware generation; it inherits `part` and `clock_period` from `meta.conversion`
unless overridden:

```yaml
alkaid:
  flavor: vhdl
  latency_cutoffs: [3, 5, 8]
  minimize: estimated_latency_ns
  # max_comb_delay_ns: 5  # defaults to clock_period (default 5 ns)
  # max_lut: 20000
```

Alkaid generates a candidate for each cutoff, filters by estimated combinational
delay and optional LUT budget, then minimizes the selected estimate. Supported
objectives are `estimated_latency_ns`, `estimated_lut` and
`estimated_register_bits`. No eligible candidate fails the Alkaid path; it does
not silently relax constraints. The search does not retrain or change model
weights. `surrogate_search.json` records candidates and selection, and their RTL
and ALIR remain in `conversion/candidates/`. Selected estimates are written to
`params.yml.data.surrogate` and published with `surrogate/` metric names.

Surrogate values are estimates, not measured synthesis results. Vivado metrics
are published under `synthesis/`; `worst_setup_slack_ns` may be negative when
constraints are unmet. Alkaid's `BRAM_primitives` counts RAMB primitives and is not
the same unit as Vitis's BRAM_18K resource. Vitis HLS estimates and Vivado
post-route counts are different reporting stages and should not be treated as
an identical measurement. Generated-code numerical equivalence still requires
validation on the target model/data before relying on a result.

The adapter targets the released [Alkaid 0.8.1](https://pypi.org/project/alkaid/0.8.1/)
API. Its [RTL documentation](https://calad0i.github.io/alkaid/getting_started.html)
explains the HGQ2 frontend and generated Vivado scripts. This integration is still under development. Alkaid remains a required parallel path: a failure is visible
in pipeline status, while `needs` allows the independent hls4ml path to finish.

### Artifacts and reproduction

The published winner remains in a parent training run. Each backend has a linked
child run in the same experiment, tagged with `pipeline.backend` and
`pipeline.source_run`. Download all artifacts from the desired backend child:

```text
params.yml                    # Canonical winner + synthesis metrics
winner.keras                  # Exact selected model
winner.yml                    # Resolved model configuration
trials.json                   # Sampled parameters, scores and histories
reproduce.tar.gz               # Sources, input data, versions, hashes
conversion/                   # Pre-synthesis project, manifest, configs, environment
synthesis/                    # Built design, reports, RTL, tool version and logs
synthesis-environment.json
```

Extract `reproduce.tar.gz` to recover project data/configuration/callbacks,
framework scripts, training-package sources, CI definitions, winner artifacts,
package versions, source commits and SHA-256 checksums. Installed `wp21_train`
and `wp21_ml_utils` sources are captured under `installed_packages/`; the training
submodule does not determine the CI package version. The snapshot contains the
actual working files, not just pointers to repositories. Dataset paths in its
project YAML are made portable. Original search configuration remains available;
`winner.yml` contains the resolved architecture.

To rerun training, use the recorded image/package versions and activate `test_env`.
Execute `python scripts/train_v2.py` from the extracted `reproduce/` directory.
The image supplies both WP21 libraries and their dependencies; the archived
installed sources provide a record of the exact code used. To repeat
synthesis without retraining, use the downloaded conversion bundle and its
manifest with the matching backend tools. The package does not embed container
images, proprietary tool binaries/licenses or external Python wheels. Bitwise
retraining also depends on deterministic kernels, seeds and matching hardware;
this archive preserves the exact selected model and inputs, not a guarantee of
identical stochastic retraining on another machine.

Training artifacts expire in GitLab after two days; conversion/synthesis artifacts
expire after seven days. MLflow artifact retention is controlled by its server.
The default runner does not evaluate the test split.

### Runtime configuration

`MLFLOW_TRACKING_USERNAME` defaults to `$GITLAB_USER_EMAIL`, the email of the user
who triggered the pipeline. This uses your CERN email when that is the email
associated with your GitLab account. A GitLab CI/CD variable with the same name
can override this default; remove an existing override to use the triggering user.
The password must be valid for that username on the MLflow API. This mapping does
not create an MLflow account or grant access.

Set `MLFLOW_TRACKING_URI` and the server-supported username/password pair
(`MLFLOW_TRACKING_USERNAME`, `MLFLOW_TRACKING_PASSWORD`) or bearer token
(`MLFLOW_TRACKING_TOKEN`) in GitLab CI variables. The shared experiment prefix is
`MLFLOW_EXPERIMENT_PREFIX` (default `wp21_ml_framework`); each source repository
and branch gets its own experiment and each execution its own run ID. The
tracking service must allow artifact replacement for `params.yml`. No endpoint
or account has been provisioned by this migration.

Training, initial winner publication and conversion use the `train_v2` image and Conda environment
named by `meta.env_name` (`test_env` in the example). Training, initial publication and
hls4ml use native image packages. Only the Alkaid conversion job installs packages:
it creates `.alkaid-venv` with access to the image's packages, then installs
`alkaid==0.8.1` and `numpy>=1.26.4,<2` there. This accommodates Alkaid's NumPy
requirement without upgrading the shared image or other jobs. The exact installed
versions are captured in the conversion environment artifact. There is no training
submodule checkout during CI.
Build and publish the updated `train_v2` image before running these projects.
Conversion additionally requires hls4ml and model-layer registrations. Both synthesis jobs use the existing FPGA image, with a three-hour timeout each;
Alkaid additionally requires the Vivado executable/license in that image.
Synthesis requires Python, PyYAML, MLflow and the synthesis tool, but not
TensorFlow or hls4ml. Final publication uses the same CPU image and requires
Python, PyYAML, MLflow and tracking/artifact-store access. Images and runner tags live in `ci/_shared.yml`. The image determines the
`wp21_train` and `wp21_ml_utils` versions; installed versions are recorded per
stage. GitLab job-token read access to the project submodule is required.

Publish project changes before committing its new gitlink in the framework.
The standalone `docker/`, `apptainer/`, `setup.sh` and root `config.yml` workflows
remain available. Root `config.yml` configures the launcher; project `params.yml`
configures the pipeline.

### Shared synthesis interface

Both conversion paths already call `scripts/synthesis.py --bundle <directory>`.
The bundle's `manifest.json` selects `synthesis_backend` (`vitis` or `vivado`),
`build_dir`, settings and the owning MLflow run. The common runner validates the
bundle, dispatches `synthesize(build_dir, settings)` and records numeric results
in the local params.yml. CI passes `--defer-publish` so the final publisher
uploads completed artifacts and metrics. Tool commands remain in small
backend adapters because Vitis HLS and Vivado consume different build inputs.

CI currently has two jobs in the same `synthesis` stage. These can share a hidden
job template containing the image, timeout, script and artifacts; each conversion
path then only supplies its `needs` dependency and bundle path. Keeping separate
job instances preserves parallel execution, independent failures and the correct
conversion-specific MLflow dotenv credentials/run ID. A single job downloading
both dotenv reports would need explicit per-bundle run IDs to avoid collisions.
The recommended next step is this shared template, without merging the two runs.

### Final MLflow publication after synthesis

The `mlflow-final` stage publishes completed synthesis results using the shared
`scripts/mlflow_synthesis_publish.py` runner. Each backend has a separate job
that downloads only its own synthesis bundle and child run ID. It uploads the
whole generated build directory under `synthesis/`, including VHD/VHDL/Verilog
files and reports, plus the synthesis environment record. The updated
`params.yml` replaces that child run's root artifact and its numeric values are
logged as metrics. The original trained winner's parent run is preserved.

A completion record and matching manifest run ID are required before publishing.
A child is marked succeeded/FINISHED only after upload completes. Retry the
publication job to retry uploads without rerunning synthesis. Failed synthesis
keeps partial logs in MLflow and GitLab artifacts, but does not execute its final
publisher. Each backend can publish after its own synthesis succeeds without
waiting for the other path; Alkaid remains (In-Development).

## Run the CI scripts locally, step by step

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
The scripts use your working files, including uncommitted edits.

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

## How to use (standalone)

This configures local container mounts and shell aliases; it does not configure
the CI jobs. Launcher config.yml and project/params.yml serve different purposes.

In order to develop within the WP2.1 framework please use the following instructions:

```
git clone <ml-framework-url>.git
git submodule update --init --recursive
source setup.sh <config-file>.yml #Produces all the paths for developments in addition to aliases for executing the containers

#The file config.yml is an example of how this configuration should look like, however if it's the first time just do the following
source setup.sh

#Executing the container
arun #Launches the apptainer wrapper (looks for container in eos!, otherwise look below)
drun #Executes container
dshell #Launches the container in a dynamic environment (ie. you get a bash terminal)

#Interactive container
cd /workspace #Where the code and the sample exists
env_name #Set's conda environment (base_env, tf_v2, tf_v3, pytorch, xgboost) supported
jl #In Apptainer you get an alias with the Jupyter Lab running on the defined port

##Optional cleanup
source setup.sh "" cleanup #Will unset all the environment variables

##Optional forcefully not using the GPU (if available)
arun --no-gpu
drun --no-gpu

```

### Kubeflow support for NGT WP1.1 cluster

New support has been added to include kubeflow integration required for the Next-Generation Trigger cluster. The user should be using the same configuration file and only enable the following option

```
KUBEFLOW_FILE: "yes"

#This can be done automatically during generation
```

Including the kubeflow file option will generate a dedicated .yaml file with the following naming convention:

```
<ENV_NAME>_kubeflow.yaml
```

to utilize this file the following extra aliases will be created within the wp21_ml_framework environment

1. `krun`: Launches the kubeflow session in the cluster machine
2. `kstatus`: Checks the status of the launched container to see if it's running
3. `kstop`: Kills the launched container
4. `kerror`: Checks in case of errors what the issues were
5. `kconnect`: Direct ssh link into the running container
6. `kforward`: Forwards the JUPYTER_PORT into your local machine

***NOTE*** Kubeflow support assumes the following:

1. All the required steps to setup access to the NGT WP1.1 cluster have been taken [instructions](https://ngt.docs.cern.ch/getting-started/)
2. Source code must be accessible on EOS rather than only on the local machine but rather in eos as this is how it's mounted within WP1.1 resources
3. **Important** Once inside the conda environment please execute: *enable_gpu* which will allow the code to gain GPU access

## Container Filesystem

```
/workspace #Main working folder
/workspace/samples #Folder with the data sample used, either mounted or copied from /eos
/workspace/workDir #Folder where the ML model files exists and all the development happens
(Optional) /workspace/testDir #Directory with mounted test tools that can be used by the user

```

### Docker vs Apptainer on EOS paths

When using the docker container if the file is not copied in the container then you cannot mount FUSE based paths. The container launcher will report a warning to mention that the EOS path cannot be mounted. On the contrary apptainer doesn't have this constraint so please use the apptainer wrapper for that.

## Container environment

The container creates a fixed environment and detects automatically whether the host machine has an NVIDIA GPU for training purposes. After that sets some of the configuration parameters and alias for execution

1. Exported variables

   a. `ENV_NAME`: A user provided name for the current configuration (ie. You can provide the name of the algorithm you develop)

   b. `CONT_NAME`: Select one of the containers supported by the WP2.1 developers (harbor, conifer, base)

   c. `CONT_LOC`: Checks where to fetch the container from. Currently harbor and cvmfs are used but also you can use local images (use custom if custom image is going to be used)

   d. `SAMPLE_PATH`: Define the path where the sample leaves (if the sample exists in the WP2.1 eos path don't write the first /)

   e. `SAMPLE_NAME`: Name the sample which needs to be copied or mounted (if empty the whole directory will be taken)

   f. `SAMPLE_EOS`: If [yes] selected then the /eos path for the WP2.1 project will be added automatically and the sample will be copied within the container (**CAUTION**: That can explode the container size when running)

   g. `PROJECT_FOLDER`: Define the path towards the folder where your project exists (local path) (This folder is mounted into the container)

   h. `PROJECT_NAME`: Folder name where your ML code exists (basically `$PROJECT_FOLDER/$PROJECT_NAME` is the mounted folder)

   i. `TEST_FOLDER`: Extra space for testing tools or Vivado (optional)

   j. `TEST_PACKAGE`: Test folder name (`$TEST_FOLDER/$TEST_PACKAGE` mounted if provided)

   k. `KRB_ACCOUNT`: Kerberos for authentication if the sample has to be copied from /eos (when sample not available to be mounted)

   l. `KRB_PASSWORD`: File that contains the password for the automatic /eos authentication (if not provided the kinit will fail and then the user has to copy the file from /eos manually after launching the container)

   m. `KUBEFLOW_FILE`: Generates dedicated KUBEFLOW FILE for the NextGen WP1.1 cluster.

   n. `JUPYTER_PORT`: Port in which the Jupyter Notebook within the container will execute.

   Trailing slashes are optional for `PROJECT_FOLDER`, `SAMPLE_PATH`, and
   `TEST_FOLDER` when using `setup.sh`, including configurations loaded from YAML.
   For example, `PROJECT_FOLDER=/home/ixiotidi/Development` (with or without a
   final `/`) and `PROJECT_NAME=MyProject` mount
   `/home/ixiotidi/Development/MyProject`. Supply the child folder name separately.

2. Alias

   a. `drun`: Executes the docker container (if the user has access to launch docker containers)

   b. `dshell`: Executes the docker container in interactive mode

   c. `arun`: Launches the Apptainer-Wrapper (if /eos available it looks in the /eos/project/a/atlas-ngt-wp21/apptainer_containers path)

   d. `abuild`: Builds a SIF using the Docker builder submodule; see Building Apptainer images below.


### Building Apptainer images

The framework's generated environment sources `docker/common/abuild.sh` from
its Docker builder submodule. Initialize/update that submodule before running
`source setup.sh`. Re-run setup after updating to replace any older `abuild`
function in your shell. The builder uses the selected `CONT_NAME` by default;
`--image` can explicitly select a registry image.

```bash
abuild --sif-file "$PWD/$CONT_NAME.sif" --force
```

The builder requires Python 3.9+, Apptainer, and Skopeo when a definition needs
to be generated. It builds directly at the requested output path and verifies
the output size and modification time. Its implementation now belongs to
Docker builder; `arun` and `ashell` remain framework launch commands.


## Repository components

- `project/`: the pinned user-project submodule consumed by CI.
- `wp21_train/`: library checkout for development; CI uses image-installed code.
- `docker/`: Docker builder, image definitions and the shared abuild command.
- `apptainer/`: retained wrapper checkout; abuild is provided by Docker builder.

## Developers

Maintained by the ATLAS NextGen WP2.1 team. Contact the team by
[email](mailto:altas-ngt-wp21@cern.ch). See the linked component repositories
for their maintainers and detailed development instructions.
