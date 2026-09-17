# Workspace commands and containers

Initialize the Docker-builder submodule, then source setup in **Bash**:

```bash
git submodule update --init docker
source /path/to/wp21_ml_framework/setup.sh /path/to/config.yml
wp21 help
wp21 check
wp21 shell docker --no-gpu
```

The host needs Python 3.9+ and PyYAML (`python3 -m pip install PyYAML`). Without
a config argument, setup prompts for all original inputs, including the optional
test directory/package, Kerberos account/password-file path and Jupyter port.
Kubeflow namespace, secrets and GPU-count prompts appear only after answering
**yes** to KUBEFLOW_FILE. With **no**, none of those fields are prompted or saved.
Image/SIF/EOS overrides are advanced YAML settings, not interactive questions.
Enter keeps the displayed default or leaves an optional field blank.
The default saved filename is `<ENV_NAME>_YYYY-MM-DD.yml`, for example
`jetSeeding_2026-09-17.yml`; you can enter a different filename. Existing files
are never overwritten. Host/user metadata is saved alongside the exports.
Setup prepares commands; it never builds an image, launches a container or
submits a cluster workload. The image defaults to
`registry.cern.ch/atlas-ngt-wp21/ml_dev:latest`.

## Configuration

The existing `exports` mapping is retained. For local development:

```yaml
exports:
  ENV_NAME: my-project
  CONT_NAME: ml_dev
  CONT_LOC: harbor
  PROJECT_FOLDER: /home/user/Development
  PROJECT_NAME: MyProject
  SAMPLE_PATH: /home/user/datasets
  SAMPLE_NAME: train.npz
  SAMPLE_EOS: "no"
  TEST_FOLDER: ""
  TEST_PACKAGE: ""
  KRB_ACCOUNT: ""
  KRB_PASSWORD: ""
  KUBEFLOW_FILE: "no"
  JUPYTER_PORT: 8888
  WP21_GPU: auto
```

Replace the paths with your own. Relative local paths are resolved against the
configuration file's directory; trailing slashes are optional and spaces are
preserved. `$HOME` and host environment variables expand in paths. Unknown
settings are rejected to catch typos. Metadata is informational.

| Setting | Meaning |
| --- | --- |
| `ENV_NAME` | Workspace label and basis of the Kubeflow Pod name; not a Conda environment |
| `CONT_NAME`, `CONT_LOC` | Image name and `harbor`, `custom` (full OCI reference), or `cvmfs` (Apptainer only) |
| `REGISTRY_IMAGE_PATH` | Optional explicit OCI image/tag/digest override for local runs/builds |
| `PROJECT_FOLDER`, `PROJECT_NAME` | Joined project path → `/workspace/workDir`, writable |
| `SAMPLE_PATH`, `SAMPLE_NAME` | Joined dataset path → `/workspace/samples/<name>`, read-only in local runtimes; empty name mounts the directory |
| `SAMPLE_EOS` | `yes` fetches the sample through EOS at startup instead of binding it |
| `TEST_FOLDER`, `TEST_PACKAGE` | Optional development package → `/workspace/testDir`, writable |
| `KRB_ACCOUNT`, `KRB_PASSWORD` | CERN account and optional **password-file path** → `/secrets/password.pass`; not a literal password |
| `JUPYTER_PORT` | Notebook port, forwarded to image startup as `JPORT`; Docker binds the host port on 127.0.0.1 |
| `WP21_GPU` | `auto`, `yes`, or `no`; a leading `--no-gpu` overrides a local run |
| `WP21_SIF_FILE` | Optional explicit local/shared SIF build and run path |
| `EOS_PATH`, `EOS_MGM_URL` | EOS directory/service used by the tools; these settings do not mount EOS |
| `KUBEFLOW_FILE` | `yes` enables the NGT Pod commands and generates a manifest |
| `KUBEFLOW_NAMESPACE` | Optional kubectl namespace; otherwise the current context's namespace |
| `KUBEFLOW_KRB_SECRET` | Existing Kubernetes Secret containing the `password.pass` key; required when a local password file is configured for Kubeflow |
| `KUBEFLOW_IMAGE_PULL_SECRET` | Optional existing Secret allowing the cluster to pull the Harbor image |
| `KUBEFLOW_GPU_COUNT` | Requested NVIDIA GPUs; defaults to 1, or 0 with WP21_GPU=no |

The normal setup infers the image from CONT_NAME/CONT_LOC; for ml_dev in Harbor
it is `registry.cern.ch/atlas-ngt-wp21/ml_dev:latest`. EOS_PATH defaults to
`/eos/project/a/atlas-ngt-wp21/apptainer_containers` and EOS_MGM_URL defaults to
`root://eosproject.cern.ch`. Neither setting authenticates or mounts EOS.
WP21_SIF_FILE is unnecessary for standard use: the launcher looks for a local
`ml_dev.sif`, then an existing `ml_dev.sif` in the shared EOS directory.
An explicit WP21_SIF_FILE must name a **file**, such as
`/eos/project/a/atlas-ngt-wp21/apptainer_containers/ml_dev.sif`; EOS_PATH names
its directory. Local SIF builds still write to the working directory unless
WP21_SIF_FILE or `--sif-file` requests a different destination.

A session takes a private snapshot of the normalized configuration. Re-source
setup to apply YAML edits. The snapshot and generated Pod YAML are under
`$WP21_SESSION_DIR` and are removed by `wp21 clean`.

## Commands

| Command | Action |
| --- | --- |
| `wp21 build docker [options]` | Docker-builder's `dbuild`: build its checked-out recipe with the selected local tag |
| `wp21 build apptainer [options]` | Docker-builder's `abuild`: derive a SIF from the published OCI image |
| `wp21 make apptainer [options]` | Same Docker-builder `abuild` script as `wp21 build apptainer`; generates/builds the SIF |
| `wp21 run docker [--no-gpu] [--] [command …]` | Docker-builder's `drun`; interactive Bash when no command is given |
| `wp21 run apptainer [--no-gpu] [--] [command …]` | Docker-builder's `arun`; interactive Bash when no command is given |
| `wp21 shell docker|apptainer [--no-gpu]` | Docker-builder's `dshell`/`ashell`: interactive Bash with image startup |
| `wp21 run kubeflow [command …]` | Generate/apply the NGT Pod; defaults to `sleep infinity` for development |
| `wp21 delete docker [image …]` | Remove the configured Docker image, or the explicitly named images/IDs |
| `wp21 delete kubeflow` / `wp21 stop kubeflow` / `kstop` | Delete this configuration's Pod |
| `wp21 status kubeflow` | Show this Pod's status |
| `wp21 logs kubeflow [options]` | Show current container logs |
| `wp21 error kubeflow [options]` / `wp21 errors kubeflow` / `kerror` | Show previous container logs (`kubectl logs --previous`); use `wp21 logs kubeflow` for current logs |
| `wp21 shell kubeflow` / `wp21 connect kubeflow` | Connect using kubectl exec; replaces the old cluster-specific SSH shortcut |
| `wp21 forward kubeflow` | Forward JUPYTER_PORT to the local machine |
| `wp21 check` | Report tools, configured input paths, EOS mount visibility and the selected SIF |
| `wp21 cache docker|apptainer` | Explicit runtime cache cleanup; Docker may prompt before deleting unused images/volumes |
| `wp21 clean` | Clear this shell session and restore pre-existing variables/functions/aliases |
| `wp21 help` | List commands |

The short `abuild`, `dbuild`, `arun`, `drun`, `ashell`, and `dshell` functions
remain available. Their implementation comes from `docker/common/commands.sh`,
not generated copies in setup.py. Builds never publish automatically. In
particular, abuild reads the registry image, not an unpublished local Docker tag.
Without an explicit SIF path, runs prefer a local `<CONT_NAME>.sif`, then an
existing SIF in EOS_PATH or the common WP21 EOS image directory.

```bash
wp21 make apptainer --sif-file "$PWD/ml_dev.sif" --force
```

This calls `docker/common/abuild.sh`, which uses an existing apptainer.def or
generates a definition with Docker-builder's build_def.py before building the
SIF. Python, Apptainer and (for definition generation) skopeo are host tools.
The old apptainer-wrapper submodule is no longer used by setup or the launchers;
it remains listed in .gitmodules until repository cleanup. Retiring that wrapper
repository does not remove the need for the Apptainer executable to build/run SIFs.

Inside the container, use `wp21_service activate train-env`,
`wp21_service list envs`, `wp21_service list gpu`, `wp21_service info`, and
`wp21_service check`. See the [Docker-builder command reference](../docker/README.md).
`wp21` is the host workspace interface; `wp21_service` is the image interface.

## Kubeflow parity and CERN mounts

Docker, Apptainer and Kubeflow derive image selection, dataset/project/test
paths and runtime variables from Docker-builder's shared launch settings.
The NGT Pod keeps the `mount-eos` and `mount-cvmfs` labels and requires the
cluster's existing mount injection. Configured source paths must be accessible
under `/eos` or `/cvmfs`; a host's `/home/user/...` cannot be reused remotely.

The Pod links those shared paths to the same `/workspace/...` targets **before**
executing `/usr/local/bin/entrypoint.sh`. Arguments are passed through to that
entrypoint, just as Docker passes its command. It does not source entrypoint.sh
or patch CUDA paths. It has no hardcoded GPU model/node selector. The manifest
uses the [Kubernetes command/args contract](https://kubernetes.io/docs/tasks/inject-data-application/define-command-argument-container/).
NGT storage uses its mounted filesystem ACLs; local read-only dataset bind flags
cannot be reproduced by a symlink. Cluster credentials, admission configuration,
GPU availability and licences still need to be supplied by the cluster.

Inspect before submitting:

```bash
cat "$WP21_SESSION_DIR/kubeflow.yaml"
kubectl apply --dry-run=server -f "$WP21_SESSION_DIR/kubeflow.yaml"
wp21 run kubeflow
wp21 status kubeflow
wp21 shell kubeflow
```

Changing a running Pod's immutable settings may require `wp21 delete kubeflow`
followed by `wp21 run kubeflow`. A setup/check command never submits anything.
Pin `REGISTRY_IMAGE_PATH` to a digest and build the SIF from that digest when
exact image equivalence across machines is required; `latest` can move.

## Checks and switching configurations

`wp21 check` does not install software, authenticate or write to EOS. Missing
input paths or a missing SIF return a nonzero status even if Docker alone could
run. Tool availability is reported per runtime; a missing optional runtime is
not a failure. Remote EOS samples that are not mounted locally are reported as
not visible. Cluster permissions and GPU driver compatibility cannot be proved
by a local path check.

```bash
wp21 clean
source setup.sh another-config.yml
```

Cleanup runs in the current shell, restores prior values (including PATH if it
was already set; setup does not modify it), removes the session-owned commands
and deletes the private snapshot/manifest. It does not delete projects, datasets,
images or running containers/Pods. Delete a remote Pod before cleaning if needed.
Re-sourcing setup automatically cleans the previous wp21 session first.

[Back to the framework guide](../README.md)

### Interactive sessions and Docker image removal

`wp21 run docker` and `wp21 run apptainer` open an interactive Bash shell with
the welcome banner and command list. `wp21 shell docker` and
`wp21 shell apptainer` do the same. Providing a command instead runs that command:

```bash
wp21 run docker --no-gpu
# Inside the container:
wp21_service activate train-env
exit
# Back on the host:
wp21 run docker --no-gpu python /workspace/workDir/example.py
wp21 delete docker                  # Remove the configured local image
wp21 delete docker my-image:old     # Or select another local image/tag/ID
```

Image removal uses `docker image rm`, without forcing removal or pruning other
images. Docker reports any containers that prevent removal. This does not delete
the registry image or a SIF file. `wp21 clean` only clears the shell configuration.

The model environments contain the shared data/development tools, including
Awkward, Uproot, pandas, PyArrow, Click, Graphviz and ONNX/QONNX. Activate a named
environment to use them; Conda base and `mlflow-env` remain minimal. Changes to
packages or the welcome banner require rebuilding and using the updated image
(and regenerating the SIF for Apptainer).
