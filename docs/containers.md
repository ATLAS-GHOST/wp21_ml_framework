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
Kubeflow namespace, secrets and hardware-selection prompts appear after answering
**yes** to KUBEFLOW_FILE. Choose CPU, NVIDIA or AMD, then a model/profile and GPU
allocation where applicable. Image/SIF/EOS overrides can be supplied in YAML;
`wp21 update config` also offers advanced launcher settings.
Enter keeps the displayed default or leaves an optional field blank.
The default saved filename is `<ENV_NAME>_YYYY-MM-DD.yml`, for example
`jetSeeding_2026-09-17.yml`; you can enter a different filename. Initial setup never overwrites existing files;
`wp21 update config` explicitly edits the active configuration in place. Host/user metadata is saved alongside the exports.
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
| `KUBEFLOW_DEVICE` | `cpu`, `nvidia` or `amd`; enables the flavor catalog below |
| `KUBEFLOW_MODEL` | GPU model or CPU profile from the catalog |
| `KUBEFLOW_GPU_COUNT` | Whole GPU count; H100 NVL also accepts `0.5` or `0.25`; CPU selection sets 0 |
| `KUBEFLOW_SELECTOR_KEY` | Optional override; the CERN key is inferred from CPU/NVIDIA/AMD |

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
setup to apply manual YAML edits, or use `wp21 update config` to edit and refresh
the active session together. The snapshot and generated Pod YAML are under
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
| `wp21 run kubeflow [--lifetime 10h] [command …]` | Generate/apply the NGT Pod; defaults to `sleep infinity` for development |
| `wp21 delete docker [image …]` | Remove the configured Docker image, or the explicitly named images/IDs |
| `wp21 delete kubeflow` / `wp21 stop kubeflow` / `kstop` | Delete this configuration's Pod |
| `wp21 status kubeflow` | Show this Pod's status |
| `wp21 logs kubeflow [options]` | Show current container logs |
| `wp21 error kubeflow [options]` / `wp21 errors kubeflow` / `kerror` | Show previous container logs (`kubectl logs --previous`); use `wp21 logs kubeflow` for current logs |
| `wp21 shell kubeflow` / `wp21 connect kubeflow` | Connect using kubectl exec; replaces the old cluster-specific SSH shortcut |
| `wp21 forward kubeflow` | Forward JUPYTER_PORT to the local machine |
| `wp21 update config` | Edit the original YAML, validate, save and refresh this session |
| `wp21 version [--local]` | Show local branch/commit, working-tree changes and compare HEAD with canonical upstream `optunaImpl`; `--local` skips network access |
| `wp21 check` | Report tools, configured input paths, EOS mount visibility and the selected SIF |
| `wp21 cache docker|apptainer` | Explicit runtime cache cleanup; Docker may prompt before deleting unused images/volumes |
| `wp21 clean` | Clear this shell session and restore pre-existing variables/functions/aliases |
| `wp21 help` | List commands |

The short `abuild`, `dbuild`, `arun`, `drun`, `ashell`, and `dshell` functions
remain available. Their implementation comes from `docker/common/commands.sh`,
not generated copies in setup.py. Builds never publish automatically. In
particular, abuild reads the registry image, not an unpublished local Docker tag.
Without an explicit SIF path, runs prefer an existing `<CONT_NAME>.sif` in
EOS_PATH (default `/eos/project/a/atlas-ngt-wp21/apptainer_containers`), then
fall back to the current working directory. Selection is checked at every launch.
Set `WP21_SIF_FILE` to override this order; explicit CVMFS selection is unchanged.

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

## Edit an existing configuration

```bash
source setup.sh /path/to/my-config.yml
wp21 update config
```

Current values are displayed as defaults. Enter keeps a value; `!clear` empties
an optional field. The editor preserves metadata and relative paths, validates
the result, then replaces the original YAML and refreshes the session. YAML
comments/formatting are rewritten. Ctrl-C or EOF cancels before saving; invalid
configuration is not written. This does not restart an existing container/Pod.

## Run locally with Docker or Apptainer

Use local filesystem paths in your configuration. Docker needs access to its
daemon; Apptainer needs an existing SIF or a prior `wp21 make apptainer` build.

```bash
source setup.sh /path/to/local-config.yml
wp21 run docker
# Alternatively:
wp21 run apptainer
```

Inside either container:

```bash
wp21_service list envs
wp21_service activate train-env
cd /workspace/workDir
python your_training_script.py
```

For a single command with explicit environment activation:

```bash
wp21 run docker -- bash -lc 'source /etc/profile.d/wp21-environments.sh; wp21_service activate train-env && python /workspace/workDir/your_training_script.py'
```

Replace `docker` with `apptainer` for the equivalent SIF run. Use `--no-gpu`
before `--` for CPU-only local execution. Local GPU launch flags currently
configure NVIDIA (`--gpus all` / `--nv`); the AMD selection described below is
for cluster scheduling, not local ROCm device passthrough.

## CERN NGT hardware profiles

The following values reproduce the supplied [available-flavors table](https://ngt.docs.cern.ch/#available-flavors).
The documentation requires CERN login. They describe configured flavors, not
current free capacity or namespace quota. RAM and disk are host resources;
GPU memory is shown in the model name.

| Device | Model setting | Allocation | GPU memory | CPU cores | Host RAM | Listed disk | GPU resource request |
| --- | --- | --- | --- | --- | --- | --- | --- |
| NVIDIA | `h100-nvl` | `1` | 94 GB | 23 | 180 GB | 450 GB | `nvidia.com/gpu: 1` |
| NVIDIA | `h100-nvl` | `0.5` | 47 GB | 11 | 90 GB | 225 GB | `nvidia.com/mig-3g.47gb: 1` |
| NVIDIA | `h100-nvl` | `0.25` | 12 GB | 3 | 25 GB | 60 GB | `nvidia.com/mig-1g.12gb: 1` |
| NVIDIA | `h100-sxm` | `1` | 80 GB | 15 | 240 GB | 450 GB | `nvidia.com/gpu: 1` |
| NVIDIA | `l40s` | `1` | 48 GB | 31 | 360 GB | 380 GB | `nvidia.com/gpu: 1` |
| NVIDIA | `rtx6000` | `1` | 96 GB | 22 | 150 GB | 250 GB | `nvidia.com/gpu: 1` |
| AMD | `mi300x` | `1` | 192 GB | 15 | 180 GB | 170 GB | `amd.com/gpu: 1` |
| AMD | `w7900` | `1` | 48 GB | 31 | 180 GB | 380 GB | `amd.com/gpu: 1` |

GPU fractions are profile aliases, not fractional Kubernetes requests: `0.25`
selects the 12 GB MIG profile, not one quarter of 94 GB. Other models accept
positive whole GPU counts. Multiple whole GPUs must fit together on one node. CPU and host RAM values
are informational and are not emitted as resource requests or limits.

| CPU profile setting | CPU cores | Host RAM | Listed disk | Node-selector value |
| --- | --- | --- | --- | --- |
| `high-core` | 382 | 1460 GB | 1000 GB | `HIGHCORE-384` |
| `high-frequency` | 62 | 750 GB | 1000 GB | `HIGHFREQUENCY-3.8` |
| `high-frequency-small` | 4 | 48 GB | 64 GB | `HIGHFREQUENCY-3.8-4c` |
| `high-memory` | 95 | 730 GB | 1500 GB | `MEMORY-INTENSIVE` |
| `cpu-intensive` | 190 | 1460 GB | 5000 GB | `CPU-INTENSIVE` |

| GPU model setting | Node-selector value |
| --- | --- |
| `h100-nvl` (all allocations) | `NVIDIA-H100-NVL` |
| `h100-sxm` | `NVIDIA-H100-80GB-HBM3` |
| `l40s` | `NVIDIA-L40S` |
| `rtx6000` | `NVIDIA-RTX-PRO-6000-Blackwell-Server-Edition` |
| `mi300x` | `AMD_Instinct_MI300X_OAM` |
| `w7900` | `AMD_Radeon_PRO_W7900` |

The launcher omits CPU and memory requests/limits. CPU-only profiles emit their
node selector with no container `resources` block; GPU profiles emit only GPU
requests/limits. Listed CPU, RAM and disk capacities are informational; no volume, PVC or
`ephemeral-storage` reservation is created. Existing configs without
`KUBEFLOW_DEVICE` keep their original whole-NVIDIA-GPU behaviour until updated.
Selecting AMD does not change the image: use an image with a compatible ROCm
runtime for AMD workloads; the NVIDIA CUDA training image is not automatically
converted to ROCm.

### Node selectors and resource placement

The launcher now uses the keys confirmed by the CERN examples automatically:

| Device | Selector key |
| --- | --- |
| NVIDIA | `nvidia.com/gpu.product` |
| AMD | `amd.com/gpu.product-name` |
| CPU | `node/type` |

`nodeSelector` belongs under Pod `spec`, alongside `containers`. Device resources
belong inside the selected container. For example, the relevant fields for a
12 GB H100 NVL allocation are:

```yaml
spec:
  nodeSelector:
    nvidia.com/gpu.product: NVIDIA-H100-NVL
  containers:
    - name: container
      resources:
        limits:
          nvidia.com/mig-1g.12gb: 1
```

This is a fragment; the launcher also provides the image, command and matching GPU resource requests.
It does not add CPU or memory entries. GPU requests equal to GPU limits are valid, as is
specifying the GPU only in limits. YAML key order and whether integers are
quoted do not change the intended mapping. The emitted device counts are integers.

For W7900 the selector is `amd.com/gpu.product-name: AMD_Radeon_PRO_W7900` and
the device limit is `amd.com/gpu: 1`. For high-core CPU the selector is
`node/type: HIGHCORE-384`, with no GPU resource.

`KUBEFLOW_SELECTOR_KEY` remains an optional YAML override for other clusters.
Omit it to use the CERN default. Interactive setup/update writes the CERN key
for the selected device; it does not retain a previous vendor's key. To migrate
an old saved placeholder or incorrect key, run `wp21 update config`.

If a Pod remains Pending, inspect `kubectl describe pod <pod> -n <namespace>`.
A selector mismatch and insufficient CPU/RAM/GPU capacity are separate causes.
The generated manifest specifies only GPU resources, when applicable. Cluster
admission policies may still inject defaults. Validate with a server dry run and
inspect scheduling events; matching GPU fields do not guarantee capacity.

### Configure and start a cluster session

Have `kubectl` installed and your CERN-provided kubeconfig/context authenticated.
The launcher does not provision a cluster, authenticate your Kubernetes account,
create namespaces or create Secrets. Confirm the context/namespace before use.

Save this example with your actual EOS path and namespace:

```yaml
exports:
  ENV_NAME: cnn-h100
  CONT_NAME: ml_dev
  CONT_LOC: harbor
  PROJECT_FOLDER: /eos/project/YOUR_PROJECT/code
  PROJECT_NAME: ""
  SAMPLE_PATH: ""
  SAMPLE_NAME: ""
  SAMPLE_EOS: "no"
  TEST_FOLDER: ""
  TEST_PACKAGE: ""
  KRB_ACCOUNT: ""
  KRB_PASSWORD: ""
  JUPYTER_PORT: 8888
  KUBEFLOW_FILE: "yes"
  KUBEFLOW_NAMESPACE: YOUR_NAMESPACE
  KUBEFLOW_DEVICE: nvidia
  KUBEFLOW_MODEL: h100-nvl
  KUBEFLOW_LIFETIME: "1d"
  KUBEFLOW_GPU_COUNT: 0.5
  KUBEFLOW_SELECTOR_KEY: nvidia.com/gpu.product # Optional; inferred from device
  KUBEFLOW_KRB_SECRET: ""
  KUBEFLOW_IMAGE_PULL_SECRET: ""
```

Optional Secret names refer to existing Secrets in the Pod namespace. A
Kerberos Secret contains the key `password.pass`; never put the password in YAML.
For CPU use `KUBEFLOW_DEVICE: cpu`, a CPU profile name and GPU count `0`.
For AMD select `amd`, its model name and a whole GPU count, plus a compatible
image. `wp21 update config` provides the same choices interactively.

### Pod lifetime

Interactive `source setup.sh` and `wp21 update config` ask for the Pod lifetime
when Kubeflow is enabled. Enter whole hours (`1h` through `168h`) or days
(`1d` through `7d`). Loading an existing file with `source setup.sh config.yml`
uses `exports.KUBEFLOW_LIFETIME` without prompting. Missing or blank values
default to `1d`.

To override the saved lifetime for one launch, place the option before the
container command. Choose one of these examples.

```bash
wp21 run kubeflow --lifetime 10h
wp21 run kubeflow --lifetime 3d python /workspace/workDir/train.py
```

The launcher sets `metadata.labels.lifetime` in the generated manifest.
The next launch uses the saved value again. To inspect or adjust a running
Pod, use its actual name and namespace in the following commands.

```bash
wp21 status kubeflow -L lifetime
kubectl label pod myproject-pod lifetime=3d --overwrite
```

The [NGT lifetime policy](https://ngt.docs.cern.ch/getting-started/#session-lifetime-and-idle-culling)
counts from the original start time. Idle sessions may stop after two days
even with a longer lifetime.

### Launch and inspect the Pod

```bash
source setup.sh /path/to/cluster-config.yml
cat "$WP21_SESSION_DIR/kubeflow.yaml"
kubectl apply --dry-run=server -f "$WP21_SESSION_DIR/kubeflow.yaml"
wp21 run kubeflow
wp21 status kubeflow
wp21 logs kubeflow --tail=100
wp21 shell kubeflow
```

The sample creates `cnn-h100-pod`. This is a plain Kubernetes Pod, not a
Kubeflow Pipeline or training operator job. With no command it stays alive for
interactive work. Inside, activate your environment and run the project as in
the local example. To run a command instead, submit it when creating the Pod:

```bash
wp21 run kubeflow bash -lc 'source /etc/profile.d/wp21-environments.sh; wp21_service activate train-env && python /workspace/workDir/your_training_script.py'
```

The Pod has `restartPolicy: Never`; a completed/failed command does not restart
automatically. Delete an existing Pod before recreating it with a different
command or hardware profile. If changing ENV_NAME or namespace, delete the old
Pod before editing so the launcher still addresses it correctly.

### Jupyter, diagnostics and cleanup

In the container shell, activate an environment containing Jupyter and start it:

```bash
wp21_service activate train-env
jupyter lab --ip=0.0.0.0 --port="$JPORT" --no-browser --allow-root
```

In another host terminal, load the same cluster configuration and run:

```bash
source setup.sh /path/to/cluster-config.yml
wp21 forward kubeflow
```

Open `http://localhost:8888` (or your configured port) with the token printed by
Jupyter. If kubectl runs on a remote login host, also forward that host's port
with SSH. Port forwarding does not itself start Jupyter.

```bash
wp21 logs kubeflow --tail=100
kubectl describe pod cnn-h100-pod -n YOUR_NAMESPACE
wp21 error kubeflow --tail=100
```

`describe` shows scheduling, resource/quota, mount and image-pull failures. A
Pending Pod can mean insufficient capacity or a mismatched selector. Previous
logs (`wp21 error`) require a previous container instance; with restartPolicy
Never, use current logs first.

```bash
wp21 delete kubeflow
wp21 clean
```

Delete releases the Pod's allocation. Cleaning only restores your local shell
and removes session files; it does not stop a remote Pod.

## Kubeflow parity and CERN mounts

Docker, Apptainer and Kubeflow derive image selection, dataset/project/test
paths and runtime variables from Docker-builder's shared launch settings.
The NGT Pod keeps the `mount-eos` and `mount-cvmfs` labels and requires the
cluster's existing mount injection. Configured source paths must be accessible
under `/eos` or `/cvmfs`; a host's `/home/user/...` cannot be reused remotely.

The Pod links those shared paths to the same `/workspace/...` targets **before**
executing `/usr/local/bin/entrypoint.sh`. Arguments are passed through to that
entrypoint, just as Docker passes its command. It does not source entrypoint.sh
or patch CUDA paths. Profile selection supplies the hardware label value and
resource requests; the selector key defaults to the confirmed CERN device key. The manifest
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


### Apptainer temporary directories and Docker access

Apptainer launches start in `/workspace/workDir`, the bound project folder,
and explicitly set the container's `TMPDIR=/tmp`. A host value such as
`/tmp/username` therefore cannot break temporary-home creation inside `--contain`.
The host TMPDIR is unchanged. Updating the launcher also fixes existing SIF
images. Newly built images include an entrypoint fallback to `/tmp` if their
inherited temporary directory is absent or inaccessible.

Docker run/shell first checks daemon access with `docker info` (up to 10 seconds).
Missing Docker or unavailable daemon access produces a red
`[Error] No local Docker access` message. It recommends Apptainer if the SIF in
`EOS_PATH` is accessible, or the framework's `wp21 run kubeflow` command if the
project is on EOS and Kubeflow is configured. The check uses the current Docker
context; it does not change permissions or automatically switch runtimes.

## Framework checkout version

After sourcing `setup.sh config.yml`, run:

```bash
wp21 version
```

This prints the current branch, full commit ID and working-tree state of the
framework checkout selected by setup, even after you change working directory.
It then queries the live tip of the canonical upstream branch:

```text
https://gitlab.cern.ch/atlas-nextgen-wp21/wp21_ml_framework.git
refs/heads/optunaImpl
```

The comparison always uses this upstream, even if `origin` points to your personal
fork or you cloned another branch. It does not rely on cached remote-tracking
refs and does not fetch, pull, merge or change files.

| Status | Meaning |
| --- | --- |
| `LATEST` | Local HEAD has exactly the same commit hash as upstream `optunaImpl` at query time. |
| `DIFFERENT` | The hashes differ. This may be an older commit, local development or diverged history; it does not establish that your checkout is behind. |
| `UNKNOWN` | The remote query failed, timed out or did not return the branch. Local identity is still displayed, but currency is not confirmed. |

Local modifications, untracked files and submodule changes are reported separately.
`LATEST` with a modified working tree means HEAD matches, but your working files
are not a clean copy of the upstream commit. A checkout at a specific commit shows
`(detached HEAD)` and can still be compared. Source archives without Git metadata
report an error instead of using an enclosing repository's version.

The remote query is noninteractive and times out after 20 seconds. For offline use:

```bash
wp21 version --local
```

A successful report returns exit code 0 for both `LATEST` and `DIFFERENT`; failed
local/remote checks return 1, and invalid CLI arguments return 2. This command
identifies framework source, not the container image or installed ML packages.
After updating the CLI, source `setup.sh config.yml` again in an existing shell.

### When this guide appears on the website

Commit and push this documentation to upstream `optunaImpl`, which is the
framework source configured in `web_if/repositories.json`. The next successful
`web_if` scheduled pipeline rebuilds the README and `docs/` pages. If the daily
schedule is enabled, that is the next scheduled refresh; a source push alone does
not trigger it. You can also run the `web_if` default-branch pipeline manually.
Check `validate_html` and `publish_eos`; the published framework page shows the
source commit used for that build.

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
