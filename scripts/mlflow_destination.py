"""Select a stable MLflow experiment from GitLab pipeline provenance."""
import getpass
from urllib.parse import quote


def submitter_tags(env):
    """Record run attribution independently of tracking-server credentials."""
    in_ci  = env.get("GITLAB_CI") == "true" or env.get("CI") == "true"
    source = "gitlab" if in_ci else "local"
    if in_ci:
        user = env.get("GITLAB_USER_LOGIN") or "unknown"
    else:
        try:
            user = getpass.getuser()
        except (OSError, KeyError):
            user = "unknown"
    return {"mlflow.user": user, "pipeline.submitted_by": user,
            "pipeline.submitter_source": source}


def inherited_run_tags(tags):
    """Keep original submitter attribution on downstream conversion runs."""
    return {key: value for key, value in tags.items()
            if key.startswith("gitlab.") or key in {
                "mlflow.user", "pipeline.submitted_by", "pipeline.submitter_source"}}


def destination(env):
    branch = env.get("CI_MERGE_REQUEST_SOURCE_BRANCH_NAME") or env.get("CI_COMMIT_BRANCH")
    tag    = env.get("CI_COMMIT_TAG")
    if not branch and not tag:
        if env.get("CI") == "true":
            raise ValueError("Cannot determine the GitLab source branch or tag")
        return env.get("MLFLOW_EXPERIMENT_NAME"), "artifact-upload", submitter_tags(env)
    kind, ref = ("branches", branch) if branch else ("tags", tag)
    project   = (env.get("CI_MERGE_REQUEST_SOURCE_PROJECT_PATH")
               or env.get("CI_PROJECT_PATH"))
    if not project:
        raise ValueError("CI project path is required for experiment routing")
    prefix = env.get("MLFLOW_EXPERIMENT_PREFIX", "wp21_ml_framework").rstrip("/")
    if not prefix:
        raise ValueError("MLFLOW_EXPERIMENT_PREFIX cannot be empty")
    # Reversible encoding preserves case/slashes and avoids GitLab slug collisions.
    experiment = f"{prefix}/{quote(project, safe='')}/{kind}/{quote(ref, safe='')}"
    run_name   = f"pipeline-{env.get('CI_PIPELINE_ID', 'unknown')}-{env.get('CI_COMMIT_SHORT_SHA', 'unknown')}"
    tags       = {**submitter_tags(env), "gitlab.project": project,
                  "gitlab.ref": ref, "gitlab.ref_type": kind}
    for source, target in {
        "CI_COMMIT_SHA": "gitlab.commit",
        "CI_PIPELINE_URL": "gitlab.pipeline_url",
        "CI_JOB_URL": "gitlab.job_url",
        "CI_PIPELINE_ID": "gitlab.pipeline_id",
    }.items():
        if env.get(source):
            tags[target] = env[source]
    return experiment, run_name, tags
