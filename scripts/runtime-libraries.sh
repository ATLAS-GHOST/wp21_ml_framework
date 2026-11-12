#!/bin/bash
# Source after Conda activation, before Python imports TensorFlow/Optuna.
# Retain runner driver paths; use only the active environment's C++/CUDA libraries.
wp21_runtime_disable() {
    [[ ${_WP21_RUNTIME_ACTIVE:-0} == 1 ]] || return 0
    if [[ $_WP21_RUNTIME_LD_SET == 1 ]]; then
        export LD_LIBRARY_PATH="$_WP21_RUNTIME_LD"
    else
        unset LD_LIBRARY_PATH
    fi
    if [[ $_WP21_RUNTIME_PRELOAD_SET == 1 ]]; then
        export LD_PRELOAD="$_WP21_RUNTIME_PRELOAD"
    else
        unset LD_PRELOAD
    fi
    unset _WP21_RUNTIME_ACTIVE _WP21_RUNTIME_LD_SET _WP21_RUNTIME_LD
    unset _WP21_RUNTIME_PRELOAD_SET _WP21_RUNTIME_PRELOAD
}

wp21_runtime_enable() {
    [[ -n ${CONDA_PREFIX:-} && -d "$CONDA_PREFIX/lib" ]] || {
        echo 'Activate a Conda environment with a lib directory first.' >&2
        return 1
    }
    wp21_runtime_disable
    # Export the snapshot so nested interactive shells can switch environments too.
    export _WP21_RUNTIME_LD_SET="${LD_LIBRARY_PATH+x}" _WP21_RUNTIME_LD="${LD_LIBRARY_PATH-}"
    export _WP21_RUNTIME_PRELOAD_SET="${LD_PRELOAD+x}" _WP21_RUNTIME_PRELOAD="${LD_PRELOAD-}"
    [[ $_WP21_RUNTIME_LD_SET != x ]] || _WP21_RUNTIME_LD_SET=1
    [[ $_WP21_RUNTIME_PRELOAD_SET != x ]] || _WP21_RUNTIME_PRELOAD_SET=1
    export _WP21_RUNTIME_ACTIVE=1
    local directory paths="$CONDA_PREFIX/lib"
    # pip-installed TensorFlow NVIDIA runtimes, including NVRTC and cuDNN.
    # Globs avoid hardcoding a Python version; absent directories are ignored.
    for directory in "$CONDA_PREFIX"/lib/python*/site-packages/nvidia/*/lib \
                     /usr/local/cuda/lib64 /usr/local/cuda/targets/*/lib; do
        [[ -d "$directory" ]] || continue
        case ":$paths:" in *":$directory:"*) ;; *) paths="$paths:$directory" ;; esac
    done
    export LD_LIBRARY_PATH="$paths${_WP21_RUNTIME_LD:+:$_WP21_RUNTIME_LD}"
    # TensorFlow can otherwise load AlmaLinux's older C++ runtime first, causing
    # SQLite -> ICU imports to fail later with missing CXXABI_1.3.15 symbols.
    if [[ -f "$CONDA_PREFIX/lib/libstdc++.so.6" ]]; then
        export LD_PRELOAD="$CONDA_PREFIX/lib/libstdc++.so.6${_WP21_RUNTIME_PRELOAD:+:$_WP21_RUNTIME_PRELOAD}"
    fi
}

# Retain the old convenience command with the current environment's paths.
enable_gpu() { wp21_runtime_enable; }
