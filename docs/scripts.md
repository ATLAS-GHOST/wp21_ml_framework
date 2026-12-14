# Pipeline script reference

Run scripts from the framework root in the appropriate environment. The
[local execution guide](local-execution.md) provides the complete command order.
These are shared infrastructure interfaces: changing algorithms, dataset formats
or objective calculations normally requires changes only in project/.

| Script | Inputs | Outputs and assumptions |
| --- | --- | --- |
| `scripts/train_v2.py` | Fixed sibling project/ directory, its params.yml/model.yml and factories; compatible installed WP21 libraries | Trains/selects/finalizes through MLUtilsTrainer and ObjectiveTuner. Writes winner files, metrics, trial history and infrastructure archive under out/. No automatic backend routing or Conda activation. Reads project Git provenance before training. |
| `scripts/project_dataset.py` | `meta.dataset_factory`, project directory, meta and model dictionary | Imports and constructs the user dataset. Requires a callable returning train/validation datasets. Does not read NPZ files itself. |
| `scripts/project_objective.py` | Objective entry point, name and direction | Loads project Python callables and adapts one-argument or legacy two-argument objective factories. Validates the callback name. Does not compute the metric or inject arbitrary YAML kwargs. |
| `scripts/run_records.py` | Selected trial, result dictionaries and repository paths | Reads/writes params.yml, extracts numeric metrics, records project SHA, publishes its tag and creates an infrastructure/runtime archive. Project source and data are excluded. |
| `scripts/mlflow_destination.py` | GitLab provenance variables or explicit local experiment name | Determines experiment/run names. Does not provision accounts or credentials. |
| `scripts/ml_flow_publish.py` | Complete out/ winner artifacts; MLflow URI/authentication | Creates the parent run and writes mlflow.env. Each invocation publishes a new run. |
| `scripts/convert.py` | Parent MLFLOW_RUN_ID, or `--debug --input-dir out`; backend and bundle path | Default mode downloads the winner from MLflow and creates a child run. Debug mode reads local winner files, refuses an existing bundle and writes manifest.json without run.env or MLflow access. Does not retrain or synthesize. |
| `scripts/hardware.py` | Adapter names and bundle manifests | Loads adapters and checks run identity/build-directory boundaries. |
| `scripts/converters/hls4ml.py` | Selected Keras model and conversion options | Writes a Vitis HLS build project; layers must be supported by installed conversion libraries. |
| `scripts/converters/da4ml.py` | Saved HGQ2/Keras model, da4ml options | Writes RTL and a Vivado project using da4ml 0.5.2; no fitting or synthesis. |
| `scripts/converters/alkaid.py` | HGQ2 model and Alkaid options | Enabled by default; produces/selects candidate hardware using surrogate estimates. In-Development. |
| `scripts/runtime-libraries.sh` | An active Conda environment | Restores active-environment CUDA paths, preloads its C++ runtime for TensorFlow/SQLite compatibility, and provides reversible enable/disable helpers. CI uses this with the current Harbor image. |
| `scripts/ci_config.py` | Project params.yml | Exports project-selected environment names for CI. |
| `scripts/synthesis_tcl.py` | Conversion bundle and vendor tools | Runs Tcl synthesis without MLflow/ML packages; emits JSON metrics for final publication. |
| `scripts/synthesis.py` | Conversion bundle and vendor tools; `--debug` for local operation | Default mode builds and publishes to MLflow. Debug mode delegates to synthesis_tcl.py and writes local results without MLflow. Pass the same bundle path used for conversion. CI uses synthesis_tcl.py directly. |
| `scripts/synthesis_backends/vitis.py` | Vitis HLS build project | Executes Vitis, reads resource/latency reports and requires generated VHDL. |
| `scripts/synthesis_backends/vivado.py` | da4ml/Alkaid-generated Vivado project | Executes implementation and extracts resource/timing results. In-Development integration. |
| `scripts/mlflow_synthesis_publish.py` | Completed bundle (child ID from manifest); optional --bundles and --parent-run-id | Uploads hardware files/reports, updated params.yml and numeric metrics; records project SHA as a tag. Can retry publication without rebuilding. Aggregate mode copies separate backend bundles to the parent and merges synthesis-results.json into each params.yml and records complete/partial status (explicit Alkaid skips are accepted). |

## Settings versus code changes

To load a different file format, edit the project dataset class. To evaluate a
new metric or additional populations, edit the project objective factory/class.
The factory can load its own configuration and data. Shared loaders enforce
calling conventions rather than a particular model or population.

Change framework code when adding a common input interface, a new conversion
backend or publication behavior. Conversion adapters implement
`convert(model_path, bundle_dir, options)` and return a manifest description.
Synthesis adapters implement `synthesize(build_dir, settings)` and return finite
numeric metrics, leaving hardware files and logs in build_dir.

## Output parameter contract

`data` holds numeric winner/synthesis metrics plus the reserved
`project_commit_sha` string. Only that explicitly named SHA field is excluded
from numeric metric logging; other nonnumeric result values remain errors.
Configuration belongs in `meta`. Conversion and synthesis preserve the SHA when
updating their child run parameters. The source project YAML is not overwritten.

CI records the committed gitlink from the triggering framework revision.
An artifact-only project directory must not be queried with ordinary Git HEAD
lookup: Git could return the enclosing framework's commit instead. Local runs
prefer the project repository's own HEAD; neither method records dirty edits.

[Back to the framework guide](../README.md)
