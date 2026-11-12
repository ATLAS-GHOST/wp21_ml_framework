#!/bin/bash
# Source into Bash so wp21 clean can restore this shell's previous state.
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    echo 'Use: source /path/to/wp21_ml_framework/setup.sh [config.yml]' >&2
    exit 2
fi
_wp21_setup() {
    local root state key declaration name
    local args=() keys=() names=(wp21 _wp21_clean _wp21_container abuild dbuild arun drun ashell dshell kerror kstop)
    root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)" || return
    if [[ ${2:-} == clean ]]; then
        if declare -F _wp21_clean >/dev/null; then _wp21_clean; fi
        return
    fi
    [[ $# -le 1 ]] || { echo 'Usage: source setup.sh [config.yml]' >&2; return 2; }
    command -v python3 >/dev/null || { echo 'Python 3 with PyYAML is required.' >&2; return 1; }
    [[ -f "$root/docker/common/commands.sh" ]] || {
        echo 'Initialize/update the docker submodule before setup.' >&2; return 1;
    }
    # Restore previous exports before expanding the next configuration's paths.
    if declare -F _wp21_clean >/dev/null; then _wp21_clean || return; fi
    state=$(mktemp -d "${TMPDIR:-/tmp}/wp21-session.XXXXXXXX") || return
    [[ $# == 0 ]] || args=(--config "$1")
    if ! python3 "$root/setup.py" "${args[@]}" --state-dir "$state"; then
        rm -rf -- "$state"
        return 1
    fi
    mapfile -t keys < "$state/keys"
    keys+=(PATH FRAMEWORK_DIR CUR_DIR WP21_SESSION_DIR WP21_DOCKER_BUILDER_DIR WP21_BUILDER_CONFIG WP21_BUILDER_COMMANDS)
    : > "$state/restore.sh"
    for key in "${keys[@]}"; do
        if declaration=$(declare -p "$key" 2>/dev/null); then
            if [[ $declaration =~ ^declare\ -[^\ ]*r ]]; then
                echo "Cannot override readonly setting: $key" >&2
                rm -rf -- "$state"
                return 1
            fi
            # -g restores globals even though cleanup executes inside a function.
            printf '%s\n' "${declaration/declare /declare -g }" >> "$state/restore.sh"
        else
            printf 'unset %s\n' "$key" >> "$state/restore.sh"
        fi
    done
    for name in "${names[@]}"; do
        printf 'unset -f %s\nunalias %s 2>/dev/null || true\n' "$name" "$name" >> "$state/restore.sh"
        declare -f "$name" >> "$state/restore.sh" 2>/dev/null || true
        alias "$name" >> "$state/restore.sh" 2>/dev/null || true
    done
    export FRAMEWORK_DIR="$root" CUR_DIR="$PWD" WP21_SESSION_DIR="$state"
    source "$state/exports.sh"
    if ! source "$root/docker/common/commands.sh" "$state/config.yml"; then
        source "$state/restore.sh"
        rm -rf -- "$state"
        return 1
    fi
    unalias wp21 _wp21_clean kerror kstop 2>/dev/null || true
    source "$root/scripts/wp21.sh"
    echo '#####################################'
    echo '### Welcome to WP2.1 ML framework ###'
    echo '#####################################'
    wp21 help
}
_wp21_setup "$@"
_wp21_status=$?
unset -f _wp21_setup
if [[ $_wp21_status != 0 ]]; then
    unset _wp21_status
    return 1
fi
unset _wp21_status
