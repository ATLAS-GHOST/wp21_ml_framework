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
  adds resources to the bundle's `params.yml.data.synthesis`. It saves the build
  outputs and completion record as GitLab artifacts.
- **mlflow-final** uploads completed build outputs (reports, logs, VHDL and Verilog
  when generated), replaces the matching child run's `params.yml`, logs its
  updated metrics and marks the child finished. It also uploads each completed
  bundle under the parent winner run at `backends/hls4ml/`, `backends/da4ml/`
  or `backends/alkaid/`, keeping their params.yml files separate. The parent
  winner artifacts stay at the root. `backend-publication.json` records results.
  Missing/failed backends leave `pipeline.hardware_status=partial` and a failed
  final job; completed backends are still uploaded.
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
unchanged. The `pipeline.status` tag distinguishes conversion/synthesis pending,
running, success and failure. A failed synthesis retains the uploaded model and
attempts to upload partial logs; GitLab also retains its build directory.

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

All jobs use `registry.cern.ch/atlas-ngt-wp21/ml_dev:latest`. Environment
selection is fixed per task in ci/ and no longer reads meta.env_name:

| Task | Environment |
| --- | --- |
| Training | train-env |
| hls4ml conversion | hls4ml-env |
| da4ml conversion | da4ml-env |
| Alkaid conversion | alkaid-env |
| Setup, helper checks, publication, synthesis controller | mlflow-env |

No CI job installs Alkaid or builds WP21 Train from source. WP21 Train is the
image's pinned PyPI 0.9.0 release. The current development project uses features
not in that release (external HGQ2 YAML, length_range and the new custom-object
hook). Publish a compatible WP21 Train release and update the image pin before
using those features unchanged. CI does not silently substitute the checkout.

Alkaid 0.8.1 expects an HGQ plugin absent from HGQ2 0.1.8, which ML Utils 0.1.0
pins. Thus this pinned stack cannot yet convert an HGQ winner through Alkaid;
a coordinated upstream package upgrade is required. Its failure is reported
while completed hls4ml/da4ml results can still be published.

Training retains the cern-nextgen-nvidia runner tag. CPU jobs use
cern-nextgen-cpu. Synthesis runners must additionally expose working Vitis HLS
and Vivado installations/licences: they are not included in ml_dev. Set
SYNTHESIS_SETTINGS to a mounted vendor settings.sh when necessary; otherwise
the tools must be on PATH or at the supported /opt/Xilinx/2024.1 locations in
the adapters. Both training and synthesis have three-hour timeouts. Configure
runner tags/mounts in ci/_shared.yml for your infrastructure.

Push the updated Docker-builder submodule revision before pushing the framework
gitlink. Setup fetches it for local launcher helper tests; runtime commands come
from the published image. The setup job uses CI_JOB_TOKEN, so private project
and Docker-builder repositories must allow the framework's job token.

[Back to the framework guide](../README.md)
