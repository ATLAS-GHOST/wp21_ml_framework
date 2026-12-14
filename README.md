# WP21 ML Framework

This repository is a **development workspace and automated execution framework**
for WP21 ML projects. You develop your model in your own Git repository, checked
out here as the `project/` submodule. WP21 ML Utils constructs the model and
WP21 Train trains/optimizes it. The framework supplies container launchers and
CI scripts for publication, conversion and synthesis.

Start with local development below. Opt into CI when your project is ready;
using the workspace does not require publishing every experiment to MLflow.

CI uses the published `ml_dev` image for training, conversion and MLflow.
The project selects environments through `meta.env_name` and `meta.environments`
in `params.yml`. Synthesis uses the NGT hls4ml/Vivado image and runs the generated
Tcl builds; the final MLflow job uploads their results. No framework job installs
or pins WP21 Train or ML Utils. All three conversion paths run by default,
including Alkaid (In-Development); see [runtime configuration](docs/pipeline.md#runtime-configuration).

## Run the pipeline standalone

Follow the [standalone walkthrough](docs/local-execution.md#standalone-workflow-without-mlflow)
to train, convert with hls4ml/da4ml/Alkaid, and synthesize without GitLab CI or
MLflow. Conversion and synthesis use `--debug`; pass the same `--bundle` path
to both commands. Conversion runs in the matching ML environment, while
synthesis needs vendor tools and licences.

For tracked results, use the [local MLflow workflow](docs/local-execution.md#local-workflow-with-mlflow).
For Docker, Apptainer or Kubeflow setup, start with the
[container guide](docs/containers.md).

## Download the workspace

Clone your framework fork, then initialize its components:

```bash
git clone https://gitlab.cern.ch/ixiotidi/wp21_ml_framework.git
cd wp21_ml_framework
git submodule update --init --recursive
```

The URL above is this framework fork; replace it with your fork URL when working
in your own repository. Check out your intended framework branch before
initializing submodules. Use a branch containing these pipeline scripts.

```text
wp21_ml_framework/
├── project/       # Your independent Git repository: model, data and objective
├── scripts/       # Shared execution scripts
├── ci/            # GitLab job definitions
├── docker/        # Container builder and abuild command
├── wp21_train/    # Optional library checkout for development
└── out/           # Generated training results
```

For local containers, run `source setup.sh config.yml`, then `wp21 help` and
`wp21 check`. Run `wp21 version` to see the checkout’s branch, full commit ID
and whether HEAD matches canonical upstream `optunaImpl`, even when using a fork.
Use `wp21 version --local` offline; see [version checks](docs/containers.md#framework-checkout-version)
for status meanings and local-change reporting. Use `wp21 shell docker` or `wp21 shell apptainer`; `wp21 clean`
restores the shell before switching configurations.
See [container setup and commands](docs/containers.md) for Docker, Apptainer,
mount paths and Kubeflow. Launcher configuration is separate from project
params.yml. CI uses packages installed in its images, not automatically the
wp21_train checkout.

## Develop your project in this workspace

1. **Create your project repository.** Fork the
   [dummy jet-tagger](https://gitlab.cern.ch/atlas-nextgen-wp21/dummy_ml_prj)
   or copy its files into a repository you own. Follow the
   [project step-by-step guide](project/README.md).
2. **Connect it as project/.** From the framework root, use the commands below
   to change the submodule URL and check out your published project revision.
   Start with a clean project working tree; preserve any local work first.
3. **Edit your model inside project/.** Write model.yml, adapt dataset.py and
   objective.py, and configure params.yml. These files belong to your project
   repository, not the framework. Use a fixed model first, then add search or HGQ.
4. **Run locally.** Activate a compatible training environment and execute
   `python scripts/train_v2.py` from the framework root. This runs training and
   selection only. See [local script execution](docs/local-execution.md) for
   environment setup and the optional publication/conversion steps.
5. **Publish project changes.** Commit and push from project/, then commit and
   push the updated project gitlink in the framework branch. CI runs the pinned
   revision; it does not follow the latest project commit automatically.

Initial connection, using your own URL and published commit:

```bash
git submodule set-url project https://gitlab.cern.ch/YOUR_GROUP/YOUR_PROJECT.git
git submodule sync -- project
git -C project fetch origin
git -C project checkout YOUR_PUBLISHED_PROJECT_COMMIT
```

To begin editing from that revision, create a project branch with
`git -C project switch -c my-model`. When ready, commit the specific files you
changed and publish both repository updates:

```bash
git -C project add model.yml hgq2.yml params.yml dataset.py objective.py
git -C project commit -m "Configure my model and data"
git -C project push -u origin my-model
git add .gitmodules project
git commit -m "Run the published project revision"
git push
```

Include any additional dataset/source files your project needs in its commit.
On later updates, commit and push the project first, then commit its new pointer
in the framework. A push to the project repository alone does not trigger a
framework update. Local runs can use working edits, but the recorded SHA cannot
represent uncommitted changes; use committed inputs for traceable results.

## What your project must contain

| File/component | Purpose and reference |
| --- | --- |
| `model.yml` | ML Utils architecture, inputs, outputs, loss, training and search specifications: [model reference](project/docs/model.md) |
| `custom_layers.py` (optional) | Project-owned custom layers/models, registered through `meta.custom_objects_factory`: [custom model instructions](project/docs/model.md#custom-python-layersmodels) |
| `hgq2.yml` | Optional HGQ2 settings referenced by `model.yml`: [HGQ2 configuration](project/docs/hgq2.md) |
| `params.yml` | Model/data paths, entry points, search settings and objective name/direction: [parameter reference](project/docs/parameters.md) |
| `dataset.py` or configured dataset module | Project-owned file reading and preprocessing: [dataset contract](project/docs/datasets.md) |
| `objective.py` | Project-owned callback construction and scoring: [objective examples](project/docs/objectives.md) |
| Declared dataset inputs | Accessible files with shapes/labels matching the model; retain externally stored datasets separately |

The supplied project is a jet tagger with 16 features and five output classes;
those dimensions are not imposed by the framework. The current training runner
uses ML Utils YAML and its legacy tuner/callback interface. It does not
automatically route arbitrary Torch or saved Keras models to other trainers.

The recommended objective factory accepts `resolved_config`, the trial's
concrete model dictionary, and loads its own evaluation data. Existing factories
requiring `(valid_ds, resolved_config)` remain supported. Dataset factories
receive `(project_dir, meta, model_config)` and return a callable producing
unbatched training/validation datasets. See the linked references for exact
contracts, custom constructor arguments and caching.

## Enable automated execution

Configure the training image/environment, MLflow access and project job-token
permissions in the framework fork. Set the hardware target in project params.yml.
See [runtime configuration](docs/pipeline.md#runtime-configuration) for the exact
variables and tools. A local filesystem path is not automatically available to
a CI runner; every dataset must be accessible there.

```text
setup → helper checks → train → MLflow winner
                                ├→ hls4ml → Vitis synthesis ──┐
                                ├→ da4ml  → Vivado synthesis ├→ final MLflow collection
                                └→ Alkaid → Vivado synthesis ┘
                                   (In-Development)
```

The three paths are independent. Final publication collects completed designs
and each backend's params.yml under the winner run's `backends/<name>/` and
updates their linked child runs. A failed backend produces a partial status and
the final job uploads whichever backends completed. Failed conversion/synthesis
jobs remain failed; missing results alone do not fail publication.
Successful model training does not guarantee that
its layers are supported by a hardware converter. The
[pipeline reference](docs/pipeline.md) describes images, conversion options,
MLflow child runs and artifact handling.

## Results and project provenance

Training writes winner.keras, winner.yml, trials.json, params.yml and an
infrastructure/runtime archive in out/. **It does not copy the project source or
datasets into that archive.** Output params.yml includes:

```yaml
data:
  project_commit_sha: "0123456789abcdef0123456789abcdef01234567"
  # Numeric winner metrics are recorded alongside this field.
```

The SHA above is illustrative. In CI the script reads the project gitlink from
the triggering framework commit, even when project/ arrives as an artifact
without Git metadata. Local execution uses the project checkout's commit when
available. Other result values remain numeric; this explicit provenance field
is uploaded to MLflow as the `project.commit_sha` tag, not as a metric.

To reproduce a run, check out that project commit and make its original datasets
available. Keep source commits, external data versions and preprocessing state.
The SHA does not capture dirty working files or modified external datasets.
See [artifacts and reproduction](docs/pipeline.md#artifacts-and-reproduction).

## Shared scripts: when to change them

Users normally edit project/ files. Framework scripts load those components,
manage results and dispatch tools; they should only change when the shared
interface or infrastructure behavior changes. See the
[script reference](docs/scripts.md) for each script's inputs, outputs, assumptions
and ownership, and [local execution guide](docs/local-execution.md) for commands.

| Change | Repository/configuration |
| --- | --- |
| Model, data, objective and search settings | Your project repository |
| Reusable trainer/optimization API | WP21 Train |
| Script interfaces, job order, publication and hardware adapters | WP21 ML Framework |
| Package/tool versions | Docker builder and runtime images |
| Credentials and runner access | Framework fork's GitLab settings |

## Developers

Maintained by the ATLAS NextGen WP2.1 team. Contact the team by
[email](mailto:altas-ngt-wp21@cern.ch). Component repositories list their own
maintainers and usage instructions.

### Update the active launcher configuration

After sourcing `setup.sh`, run:

```bash
wp21 update config
```

The editor loads the original configuration file and displays its existing
values. Press Enter to retain a value or type `!clear` to empty an optional
field. It validates the edited configuration before overwriting that same file,
preserves metadata and refreshes the active session and generated Kubeflow
manifest. YAML formatting/comments are rewritten. EOF or Ctrl-C cancels before
saving. This does not restart or modify an already running container or Pod;
new settings apply to subsequent launch commands.

### Kubeflow hardware selection

Interactive setup and `wp21 update config` offer CPU, NVIDIA or AMD hardware,
then a model/profile and GPU allocation when relevant. H100 NVL uses `1` for
94 GB, `0.5` for a 47 GB MIG slice, and `0.25` for a 12 GB MIG slice. These are
profile shortcuts: `0.25` does not mean a quarter of 94 GB. Other GPU models
require whole GPU counts. Kubernetes receives an integer device count.

Available NVIDIA models: `h100-nvl`, `h100-sxm`, `l40s`, `rtx6000`.
AMD models: `mi300x`, `w7900`. CPU profiles: `high-core`, `high-frequency`,
`high-frequency-small`, `high-memory`, `cpu-intensive`.

The catalog follows the supplied [CERN NGT flavor table](https://ngt.docs.cern.ch/#available-flavors).
CPU and host memory requests/limits are omitted. The table capacities are
informational; only GPU resources and the selected node label are emitted.
No volume or ephemeral-storage
reservation is created. Multiple GPUs must be available on the same node.

Selector keys are automatic: NVIDIA uses `nvidia.com/gpu.product`, AMD uses
`amd.com/gpu.product-name`, and CPU uses `node/type`, following the supplied
CERN examples. `KUBEFLOW_SELECTOR_KEY` is an optional YAML override for other
clusters. Interactive setup/update replaces it with the correct CERN key for
the selected device, including when switching vendors.

For example, these exports select an H100 NVL 47 GB slice:

```yaml
KUBEFLOW_DEVICE: nvidia
KUBEFLOW_MODEL: h100-nvl
KUBEFLOW_GPU_COUNT: 0.5
KUBEFLOW_SELECTOR_KEY: nvidia.com/gpu.product # Optional; inferred from device
```

This generates `nvidia.com/mig-3g.47gb: 1` with no CPU/memory requests or limits,
and selector value `NVIDIA-H100-NVL`. Existing configurations without
`KUBEFLOW_DEVICE` retain their original whole-NVIDIA-GPU behaviour until edited.
Hardware selection does not change the container image or its installed ML
backend; selecting AMD does not install a ROCm-enabled runtime.
