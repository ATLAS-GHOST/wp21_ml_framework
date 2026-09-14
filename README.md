# WP21_ML_framework

The current repository is the main repo for developments within the WP2.1 NGT project. The repository aims to provide a common platform for the different tools that are developed so that users don't have to worry about fetching different repositories to get the pipeline to work. In addition the repository is now including the infrastructure to automatically optimize trigger algorithms provided by the user. An example of how to use this infrastructure is provided in the dev. branch and also outlines below.

## What is currently provided

```
.
├── apptainer
├── docker
├── wp21_train
└── project

```

1. Docker

This is a reference to the docker-builder container that builds the containers stored in the [registry](https://registry.cern.ch/harbor/projects/3736/repositories). The containers are also distributed via the CVMFS and also support GPU integration into the training process. Please see the relevant README for which containers are supported and how potentially new ones can be generated.

2. Apptainer (Current README requires update)

The apptainer-wrapper container provides an interface where users can launch the docker container. The user has two options either to launch the docker container directly or use the apptainer wrapper so that they can mount the development folder and all the tool dependencies (ie. Vitis). For more information please look into the relevant README file.

3. WP21_Train

This Python package supplies training, hyperparameter tuning, callbacks,
model selection/finalization and metadata utilities. CI uses the version already installed in the image’s `test_env` environment. For standalone work,
a custom checkout can also be mounted through `TEST_FOLDER`.

4. Project

This is a dummy sub-modules provided by the developers of the NGT WP2.1 pipeline. The use can simply include as a sub-modules their own git repository. The only important thing is to ensure that the sub-modules is added under the folder project

## How to use (standalone)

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
cd /worskpace #Where the code and the sample exists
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
<PROJECT_NAME>_kubeflow.yaml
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
2. Source code cannot leave in local machine but rather in eos as this is how it's mounted within WP1.1 resources
3. **Important** Once inside the conda environment please execute: *enable_gpu* which will allow the code to gain GPU access

## Container Filesystem

```
/workspace #Main working folder
/workspace/samples #Folder with the data sample used, either mounted or copied from /eos
/workspace/workDir #Folder where the ML model files exists and all the development happens
(Optional) /workspace/testDir #Directory with mounted test tools that can be used by the user

```

### Docker vs Apptainer on EOS paths

When using the docker container if the file is not copied in the container then you cannot mount FUSE based paths. The contianer will through a critical warning to mention that the EOS path cannot be mounted. On the contrary apptainer doesn't have this constraint so please use the apptainer wrapper for that. 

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
   
   d. `(Developers) abuild`: Uses the .def file from the apptainer submodules and builds the apptainer image locally in the current folder (assumes that the user has cloned the submodules as well)

### Building Apptainers (Developers only!)

In order to build the propoer apptainer wrapper for the different docker containers maintained by WP2.1 please follow the commands below.

```
source setup.sh <config>.yml #Container will be pulled based on mention in the configuration
abuild --tmp-dir <path-to-tmp-dir> --sif-dir <path-for-sif-file> --cache-dir <path-to-cache-dir> #All three are optional and if not provided the $(pwd) path is used
```

After completing those the .sif file will be generated in the folder indicated by the --sif-file (or $(pwd)). If the .sif file exists in the project folder this sif file is used. If a version of the sif file is present in eos then this version is picked automatically (priority to local).

## CI pipeline

`pipeline_v2` is intended to merge into `dev`. Algorithm branches are created
from `dev` and point their `project/` submodule at their own ML project. Commit
and push a new submodule pointer in the framework branch to execute its pipeline;
a push to the project repository alone does not update the framework pointer.
The current CI also runs on other framework changes.

```text
setup → train → mlflow-post ┬→ hls4ml-stage → synthesis-stage (Vitis)
                            └→ alkaid-stage → alkaid-synthesis-stage (Vivado)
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
raise on failure and leave output files/logs under `build_dir`. The generic runner
handles validation, artifact upload, YAML updates and MLflow metrics. It imports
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
explains the HGQ2 frontend and generated Vivado scripts. This first integration
has unit/contract coverage; real model conversion and FPGA implementation must
be verified in CI. Alkaid remains a required parallel path: a failure is visible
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

Training/publication/conversion use the `train_v2` image and Conda environment
named by `meta.env_name` (`test_env` in the example). Training, publication and
hls4ml use native image packages. Only the Alkaid conversion job installs packages:
it creates `.alkaid-venv` with access to the image's packages, then installs
`alkaid==0.8.1` and `numpy>=1.26.4,<2` there. This accommodates Alkaid's NumPy
requirement without upgrading the shared image or other jobs. The exact installed
versions are captured in the conversion environment artifact. There is no training
submodule checkout during CI.
Build and publish the updated `train_v2` image before running these projects.
Conversion additionally requires hls4ml and model-layer registrations. Both synthesis jobs use the existing FPGA image, with a five-hour timeout each;
Alkaid additionally requires the Vivado executable/license in that image.
it requires Python, PyYAML, MLflow and the synthesis tool, but not TensorFlow or
hls4ml. Images and runner tags live in `ci/_shared.yml`. The image determines the
`wp21_train` and `wp21_ml_utils` versions; installed versions are recorded per
stage. GitLab job-token read access to the project submodule is required.

Publish project changes before committing its new gitlink in the framework.
The standalone `docker/`, `apptainer/`, `setup.sh` and root `config.yml` workflows
remain available. Root `config.yml` configures the launcher; project `params.yml`
configures the pipeline.

Run infrastructure checks with:

```bash
python -m unittest discover -s tests -v
```

## Developers

The sub-modules are all maintained by the ATLAS NextGen WP2.1 team. For contact please send us an [email](mailto:altas-ngt-wp21@cern.ch)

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
