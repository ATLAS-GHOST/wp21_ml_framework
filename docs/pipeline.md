# CI pipeline

`pipeline_v2` is intended to merge into `dev`. Algorithm branches are created
from `dev` and point their `project/` submodule at their own ML project. Commit
and push a new submodule pointer in the framework branch to execute its pipeline;
a push to the project repository alone does not update the framework pointer.
The current CI also runs on other framework changes.

```text
setup → helper checks → train → mlflow-post
                                ├→ hls4ml-stage → synthesis-stage ─────────┐
                                ├→ da4ml-stage → da4ml-synthesis-stage ───┼→ mlflow-final-stage
                                └→ alkaid-stage → alkaid-synthesis-stage ─┘
                                   (In-Development)
```

- **setup** fetches project and Docker-builder at their pinned commits using the GitLab job token.
- **train** uses `model.yml`, `params.yml` and the project objective callback to
  tune/select/finalize a model. It writes the selected trial/epoch metrics into
  `out/params.yml.data`, plus the winner, trial histories and reproduction archive.
- **mlflow-post** creates a run in the branch's experiment and uploads these
  outputs. Every numeric field of `params.yml.data` becomes an MLflow metric.
- **hls4ml** creates a linked child run, downloads the winner and parameters from
  the parent training run and dispatches the hls4ml adapter. The supplied adapter generates a Vitis HLS
  project with `graph.write()`; it does not compile or synthesize the hardware.
  It records a manifest and passes the portable `conversion/` directory onward.
- **da4ml** creates an independent child and writes an RTL/Vivado project from
  the saved winner using da4ml 0.5.2. It does not fit or synthesize the model.
- **synthesis** selects the manifest's adapter, builds the generated project and
  writes `synthesis-results.json`. It saves generated RTL, reports and a
  completion record as GitLab artifacts, without contacting MLflow.
- **mlflow-final** uploads completed build outputs (reports, logs, VHDL and Verilog
  when generated), merges synthesis metrics into `params.yml.data.synthesis`,
  replaces the matching child run's `params.yml`, logs its
  updated metrics and marks the child finished. It also uploads each completed
  bundle under the parent winner run at `backends/hls4ml/`, `backends/da4ml/`
  or `backends/alkaid/`, keeping their params.yml files separate. The parent
  winner artifacts stay at the root. `backend-publication.json` records results.
  Missing/failed backends leave `pipeline.hardware_status=partial`; the final
  job succeeds after uploading the completed backends. Invalid bundle identities
  and actual MLflow upload errors still fail publication. The final job uses
  stage ordering with `when: always`; its `dependencies` list selects artifact
  downloads, not required successful backends.
- **alkaid (In-Development)** runs alongside hls4ml. It creates its own child run, traces the same
  HGQ2 winner, generates pipelined RTL candidates, selects one using surrogate
  constraints and passes its build directory to the independent Vivado job.
  Vivado runs out-of-context synthesis, placement and routing using Alkaid's
  generated script; resources, timing slack, reports and RTL go to the Alkaid child.

Nested metric keys use `/`, for example `synthesis/LUT` and
`synthesis/latency_cycles`. Metric updates retain MLflow history; the latest values
reflect the updated YAML. `data` holds finite numeric metrics plus the reserved `project_commit_sha`
provenance string, logged as the MLflow tag `project.commit_sha`. Put other
configuration and textual metadata in `meta`. The project source YAML stays
unchanged. The `pipeline.status` tag records conversion and publication progress. Offline
synthesis does not update MLflow tags; use GitLab for live synthesis status.
A failed synthesis retains the uploaded model and GitLab build artifacts/logs.
Final publication records the incomplete backend in `backend-publication.json`.

### Project contract and generic infrastructure

See [the project guide](../project/README.md) for the model schema and objective API.
The infrastructure does not hardcode an algorithm, input name, class count or
objective. Each project must provide a dataset class selected by
`meta.dataset_factory: dataset.py:NpzDataset`. The example class reads NPZ arrays
`X` and `y`; storage formats and preprocessing belong to the project. Existing
factory functions with the same constructor arguments remain supported. See
[the dataset adapter contract](../project/docs/datasets.md).
Projects supply the architecture and custom callbacks; the installed
ML Utils/Keras libraries must support their layers. Custom Keras classes must be
registered/importable in the conversion environment via
`meta.conversion.custom_objects_modules`.

Training currently supports the ML Utils/Keras trainer, not arbitrary training
libraries. The hardware paths are hls4ml → Vitis, da4ml → Vivado and Alkaid → Vivado (In-Development).
These converters do not support every trainable Keras model. A new hardware backend requires an infrastructure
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
conversion jobs explicitly select `hls4ml`, `da4ml` or `alkaid` and all belong to the
`conversion` stage. The synthesis jobs receive only their matching conversion
artifacts. Synthesis/publication read each child ID from its manifest, avoiding
dotenv collisions between parallel jobs. No synthesis job waits for another backend.

### da4ml settings

`meta.da4ml` inherits part, clock_period and custom_objects_modules from
meta.conversion. hls4ml precision settings do not leak into this adapter.

```yaml
meta:
  conversion:
    part: xcu250-figd2104-2L-e
    clock_period: 5
  da4ml:
    flavor: vhdl
    # inputs_kif: [1, 2, 6]  # optional sign/integer/fractional widths
    # solver_options: {}    # forwarded to da4ml.trace_model
```

The adapter uses trace_model → comb_trace → RTLModel.write. It targets da4ml
0.5.2 from the image and delegates the generated build_vivado_prj.tcl to the
same Vivado synthesis adapter as Alkaid. Input widths must reflect the model's
quantization; these are not latency units. No extra optimization/retraining
loop is introduced by this conversion stage.

### Alkaid settings (In-Development)

Keep the HGQ2 winner and training objective unchanged. `meta.alkaid` controls only
hardware generation; it inherits `part` and `clock_period` from `meta.conversion`
unless overridden:

```yaml
alkaid:
  flavor: vhdl
  enabled: true             # default; false explicitly skips this backend
  latency_cutoffs: [3, 5, 8] # ns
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
and ALIR remain in `conversion/alkaid/candidates/`. Selected estimates are written to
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
reproduce.tar.gz               # Infrastructure/runtime sources, versions, hashes
conversion/                   # Pre-synthesis project, manifest, configs, environment
synthesis/                    # Built design, reports, RTL, tool version and logs
synthesis-environment.json
```

The archive contains framework scripts, CI definitions, installed WP21 package
sources, winner artifacts, output params.yml, environment versions and checksums.
It does **not** contain project source or dataset copies. The project is identified
by `data.project_commit_sha` in output params.yml and by commits.json in the
archive. Installed package sources describe the image's actual Python code;
they are not automatically activated when extracting the archive.

To rerun, use a framework checkout with the recorded infrastructure version,
check out the recorded project commit under project/, restore access to its data
and activate the matching runtime environment. Then follow the
[local execution guide](local-execution.md). Extracting the archive alone no
longer supplies a runnable project. Original project paths are not rewritten:
external data locations may need to be restored on the new machine. Retain data
versions and fitted preprocessing state separately.

To repeat synthesis without training, use the saved conversion bundle and the
matching child run ID and vendor tools. The selected model itself is retained
as winner.keras. A commit SHA does not capture uncommitted edits or changes to
external datasets, and matching source/inputs alone does not guarantee bitwise
retraining across hardware. Container images and proprietary tools/licenses are
not embedded in the archive.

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

Training, conversion and publication use `registry.cern.ch/atlas-ngt-wp21/ml_dev:latest`.
The project chooses environments in `params.yml`:

```yaml
meta:
  env_name: train-env
  environments:
    mlflow: mlflow-env
    hls4ml: hls4ml-env
    da4ml: da4ml-env
    alkaid: alkaid-env
  alkaid:
    enabled: true
```

Setup fetches the project and uses the image's built-in `mlflow-env` only to
parse this configuration. It exports the selected names through a dotenv
artifact. Training activates `env_name`; checks/publication activate
`environments.mlflow`; each converter activates its corresponding environment.
These commands use `wp21_service activate`. Immediately afterwards, CI sources
`scripts/runtime-libraries.sh` and calls `wp21_runtime_enable`. It prepends the
active environment's `lib`, its installed NVIDIA runtime directories and any
available `/usr/local/cuda` library directories, retaining runner-provided paths.
It also preloads that environment's `libstdc++.so.6` before Python starts. This
prevents TensorFlow loading an older system C++ runtime that later breaks
SQLite/ICU imports in Optuna. This repository-side fix works with the existing
Harbor image; it does not apply to the separate vendor synthesis image.

These changes do not expose GPU devices: the GPU runner still supplies those.
Docker uses `--gpus all`, and Apptainer uses `--nv`. No job installs or requires a
specific version of WP21 Train or ML Utils; it uses the packages in Harbor.

Alkaid runs by default, including when `meta.alkaid.enabled` is omitted.
`alkaid-env` loads the saved HGQ2 `.keras` winner, traces it with Alkaid's Keras
frontend and HGQ handlers, and generates RTL plus a Vivado Tcl project. The
separate synthesis job builds that project. No model is retrained.
See the [upstream HGQ2 example](https://calad0i.github.io/alkaid/getting_started.html#hgq2-keras3-integration)
and [plugin interface](https://calad0i.github.io/alkaid/plugin.html).
The environment must contain handlers for the layers used by the model;
unsupported operations produce a visible conversion error, not a silent skip.
The Alkaid CI job installs HGQ2 0.2.0 into a job-local `.alkaid-runtime`
directory and prepends it to `PYTHONPATH`. This supplies the `alkaid_keras`
plugin missing from HGQ2 0.1.8 in the current image. Installation uses
`--no-deps`: the current alkaid-env already contains Keras 3.15.1 and
quantizers 1.2.2. Training, ML Utils and the other conversion environments
keep their image-provided packages. A future image must preserve compatible
Alkaid runtime dependencies; this overlay is a temporary conversion-only fix.

If a project deliberately does not want Alkaid, set `meta.alkaid.enabled: false`
before training/publication. Conversion then emits a skip record, synthesis does
no work, and final publication reports `skipped` for that backend. The config is
read from the winner's published params.yml; editing the local project afterwards
does not change an existing MLflow run. Alkaid remains labelled In-Development
because the full integration is still being established, not because it is off.

Synthesis uses `registry.cern.ch/ngt/lxplus-like:9-hls4ml-vivado2024` on
`cern-nextgen-highfrequency-3.8-4c`, restoring the previous vendor image/runner.
It loads the image's shell initialization and optional `SYNTHESIS_SETTINGS`.
`scripts/synthesis_tcl.py` runs the generated Vitis/Vivado Tcl builds and writes
JSON metrics and a completion record. It needs no Conda activation, WP21
packages, YAML package or MLflow connection. The final job in `mlflow-env`
merges those metrics into each backend's `params.yml`, then publishes the
updated configuration and hardware artifacts to MLflow.
Training and synthesis retain three-hour timeouts.

Push the updated Docker-builder submodule revision before pushing the framework
gitlink. Setup fetches it for local launcher helper tests; runtime commands come
from the published image. The setup job uses CI_JOB_TOKEN, so private project
and Docker-builder repositories must allow the framework's job token.

[Back to the framework guide](../README.md)

### Diagnosing synthesis failures

Each synthesis job runs `scripts/synthesis_tcl.py` in the vendor image. A harmless
nonzero return from interactive `.bashrc` initialization no longer prevents it
from starting. Explicit `SYNTHESIS_SETTINGS` failures still stop the job. Tool
failures print the last 100 lines of `design/synthesis.log` in the CI log; the
full log remains in the job's `conversion/<backend>/` artifacts. Shell errors
also report their line number. `201 Created` during artifact upload means the
upload succeeded; inspect the preceding script output for the build failure.
The final publisher only treats a bundle as completed when its synthesis
completion record exists and matches the child run.

## Local conversion and synthesis debugging

The default commands retain MLflow tracking and artifact downloads. Add
`--debug` to use finalized training outputs on disk without importing or
contacting MLflow. From the framework root, for example:

```bash
wp21_service activate alkaid-env
python scripts/convert.py --backend alkaid --debug
```

This reads `out/winner.keras` and `out/params.yml`. If present, `winner.yml`,
`trials.json` and `reproduce.tar.gz` are copied as provenance. A checkpoint-only
or failed training run without a finalized winner cannot be converted this way.
The backend settings still come from `params.yml`, including Alkaid's enabled
flag, target device and search constraints. Custom-object registration retains
the project-commit check used by the tracked flow.

The result is written to `out/conversion/alkaid/`. Local bundles use a `local-`
identifier and `mode: debug`; no MLflow run or `run.env` is created. An existing
bundle is never deleted or overwritten. Choose another output for a repeat:

```bash
python scripts/convert.py --backend alkaid --debug \
  --input-dir out --bundle out/conversion/alkaid-run2
```

Then, in a shell/container with the required vendor tools available:

```bash
python scripts/synthesis.py --debug --backend alkaid
# Or use an explicit conversion bundle:
python scripts/synthesis.py --debug --bundle out/conversion/alkaid-run2
```

Use `--backend hls4ml` or `--backend da4ml` for the other local bundle defaults,
and select their conversion environment. `--input-dir` is a conversion option;
for synthesis of a nondefault location, supply `--bundle`.

Debug synthesis executes the same vendor backend as CI and writes
`synthesis-results.json`, `synthesis-environment.json` and
`synthesis-complete.json` in the bundle. Vendor logs remain in its build
subdirectory. The Vivado backend runs synthesis and implementation; debug mode
is not a dry run. It does not publish results to MLflow. A debug bundle is
rejected by the tracked `synthesis.py` mode to avoid accidental publication.

`synthesis_tcl.py --bundle <directory>` also remains available as the existing
MLflow-free vendor runner used by CI. `--defer-publish` is not applicable to
`synthesis.py --debug`. Debug mode changes artifact storage/tracking only; it
does not bypass model validation, conversion constraints or training NaNs.


## Run submitter and shared MLflow accounts

Authentication and run attribution are independent. Configure the common account
with `MLFLOW_TRACKING_USERNAME` and `MLFLOW_TRACKING_PASSWORD` in the GitLab
project running the pipeline (or use the token accepted by your server).
The project variable overrides the YAML default based on `GITLAB_USER_EMAIL`.
Do not commit credentials to the repository.

Winner publication records `pipeline.submitted_by` and `mlflow.user` using:

- CI: `GITLAB_USER_LOGIN`, the pipeline initiator (or the user starting a manual
  job). Missing CI identity is recorded as `unknown`, not the runner account.
- Local execution: Python's `getpass.getuser()`, the execution environment's
  username. Inside a container this may be the container user, not the host user.

`pipeline.submitter_source` is `gitlab` or `local`. Conversion child runs inherit
these tags from the winner, including when another user launches conversion.
The tags describe the submitter; they do not change authentication or permissions.
Existing GitLab project/branch routing remains unchanged, so different projects
remain separated even when they use the same service account.

In MLflow, filter runs by `tags.pipeline.submitted_by = 'alice'`.
