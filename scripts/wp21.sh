#!/bin/bash
# Sourced by setup.sh after Docker-builder and the session config are loaded.
_wp21_clean() {
    local state="${WP21_SESSION_DIR:?No active wp21 session}"
    [[ -f "$state/restore.sh" && ${state##*/} == wp21-session.* ]] || {
        echo 'Refusing cleanup of an unrecognized session directory.' >&2; return 1;
    }
    source "$state/restore.sh"
    rm -rf -- "$state"
    echo 'WP21 session cleared; previous shell settings restored.'
}
wp21() {
    local action="${1:-help}" runtime="${2:-}"
    [[ $action != error ]] || action=errors
    [[ $action != stop ]] || action=delete
    case "$action" in
        help|-h|--help)
            cat <<'HELP'
wp21 build docker|apptainer [build options]
wp21 make apptainer [build options]    Generate a SIF using Docker-builder's abuild
wp21 run docker|apptainer [--no-gpu] [--] [command ...]
wp21 shell docker|apptainer [--no-gpu]
wp21 run kubeflow [--lifetime 10h] [command ...]  Override Pod lifetime for this launch (max 7d)
wp21 delete kubeflow                  Delete that Pod
wp21 delete docker [image ...]        Remove named local images (default: configured image)
wp21 error kubeflow [options]          Previous container logs (also: errors)
wp21 logs kubeflow [options]           Current container logs
wp21 status|shell|connect|forward kubeflow [options]
Kubeflow shortcuts: kerror = wp21 error kubeflow; kstop = wp21 delete kubeflow
wp21 update config                    Edit saved configuration and refresh this session
wp21 check                            Check tools, configured paths, EOS and SIF
wp21 version [--local]                Show branch/commit and compare with upstream optunaImpl
wp21 cache docker|apptainer            Clean runtime caches (separate from session cleanup)
wp21 clean                            Restore this shell; does not delete data or stop containers
wp21 help
Docker-builder also provides: abuild dbuild arun drun ashell dshell
HELP
            ;;
        version)
            [[ $# == 1 || ( $# == 2 && $runtime == --local ) ]] || {
                echo 'Use wp21 version [--local].' >&2; return 2;
            }
            shift
            python3 "$FRAMEWORK_DIR/scripts/framework_version.py" --root "$FRAMEWORK_DIR" "$@"
            ;;
        clean)
            [[ $# == 1 ]] || { echo 'Use wp21 clean (or wp21 cache <runtime>).' >&2; return 2; }
            _wp21_clean ;;
        update)
            [[ $# == 2 && $runtime == config ]] || { echo 'Use wp21 update config.' >&2; return 2; }
            python3 "$FRAMEWORK_DIR/setup.py" --update --state-dir "$WP21_SESSION_DIR" || return
            source "$WP21_SESSION_DIR/exports.sh"
            ;;
        check)
            python3 "$FRAMEWORK_DIR/scripts/workspace.py" --state "$WP21_SESSION_DIR" check ;;
        build|make|run|shell|connect|delete|status|logs|errors|forward|cache)
            [[ $# -ge 2 ]] || { echo 'Specify docker, apptainer or kubeflow; see wp21 help.' >&2; return 2; }
            shift 2
            case "$action:$runtime" in
                build:docker) dbuild "$@" ;;
                build:apptainer|make:apptainer) abuild "$@" ;;
                delete:docker) _wp21_container ddelete "$@" ;;
                run:docker) drun "$@" ;;
                run:apptainer) arun "$@" ;;
                shell:docker) dshell "$@" ;;
                shell:apptainer) ashell "$@" ;;
                run:kubeflow|delete:kubeflow|status:kubeflow|logs:kubeflow|errors:kubeflow|shell:kubeflow|connect:kubeflow|forward:kubeflow)
                    python3 "$FRAMEWORK_DIR/scripts/workspace.py" --state "$WP21_SESSION_DIR" "$action" "$@" ;;
                cache:docker) docker system prune -a --volumes "$@" ;;
                cache:apptainer) apptainer cache clean "$@" ;;
                *) echo "Unsupported command: wp21 $action $runtime. See wp21 help." >&2; return 2 ;;
            esac ;;
        *) echo "Unknown command: $action. Use wp21 help." >&2; return 2 ;;
    esac
}
kerror() { wp21 error kubeflow "$@"; }
kstop()  { wp21 delete kubeflow "$@"; }
