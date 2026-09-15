# How to use (standalone)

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



[Back to the framework guide](../README.md)
