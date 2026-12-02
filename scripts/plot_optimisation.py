"""Plot scan convergence and the EBOPs Pareto front from checkpoint filenames.

Only trials with surviving checkpoints are represented. Checkpoints record the
configured objective score, not necessarily validation loss, and do not record
trial completion/failure state or the sampler's uncertainty. Direction and metric labels default to project/params.yml; --direction overrides
the configured direction. Legacy val_loss filenames are also supported.
"""

import argparse
from collections import deque
import math
from pathlib import Path
import re


CHECKPOINT = re.compile(
    r"epoch=(?P<epoch>\d+)_(?P<metric>score|val_loss)=(?P<score>[^_]+)_ebops=(?P<ebops>[^_]+)"
    r"(?:_latent_bits=[^_]+)?\.weights\.h5"
)
DEFAULT_DIRECTORY = Path(__file__).resolve().parents[1] / "out" / "qat_pareto"


def load_trial_scores(directory, direction="minimize"):
    """Return (training trial index, best saved objective score) in order."""
    scores = {}
    better = min if direction == "minimize" else max
    for path in Path(directory).rglob("*.weights.h5"):
        trial = re.fullmatch(r"trial_(\d+)", path.parent.name)
        checkpoint = CHECKPOINT.fullmatch(path.name)
        if trial is None or checkpoint is None:
            continue
        try:
            score = float(checkpoint["score"])
        except ValueError:
            continue
        if math.isfinite(score):
            number = int(trial[1])
            scores[number] = better(scores.get(number, score), score)
    return sorted(scores.items())


def convergence(scores, window, direction="minimize"):
    """Running best and percent improvement over prior observed trials."""
    if window < 1:
        raise ValueError("window must be positive")
    minimize = direction == "minimize"
    best = math.inf if minimize else -math.inf
    better = min if minimize else max
    history = deque(maxlen=window)
    minima, gains = [], []
    for _, score in scores:
        best = better(best, score)
        minima.append(best)
        baseline = history[0] if len(history) == window else None
        gains.append(
            100 * (baseline - best if minimize else best - baseline) / abs(baseline)
            if baseline is not None and baseline != 0
            else (0.0 if baseline == best else math.nan)
        )
        history.append(best)
    return minima, gains


def load_points(directory):
    """Read EBOPs and objective scores without loading checkpoint weights."""
    points = []
    for path in sorted(Path(directory).rglob("*.weights.h5")):
        match = CHECKPOINT.fullmatch(path.name)
        if match is None:
            continue
        try:
            score, ebops = float(match["score"]), float(match["ebops"])
        except ValueError:
            continue
        if math.isfinite(score) and math.isfinite(ebops) and ebops >= 0:
            points.append((ebops, score, int(match["epoch"]), path.parent))
    return points


def pareto_front(points, direction="minimize"):
    """Minimize EBOPs and optimize score, deduplicating metric pairs."""
    sign = 1 if direction == "minimize" else -1
    front, best = [], math.inf
    for point in sorted(points, key=lambda p: (p[0], sign * p[1])):
        if sign * point[1] < best:
            front.append(point)
            best = sign * point[1]
    return front


def plot_pareto(points, output, args, metric_label):
    import matplotlib.pyplot as plt
    from matplotlib.colors import Normalize
    from matplotlib.ticker import MaxNLocator

    if args.log_x:
        positive = [p for p in points if p[0] > 0]
        if len(positive) != len(points):
            print(f"Omitting {len(points) - len(positive)} non-positive EBOPs checkpoints")
        points = positive
        if not points:
            raise ValueError("A logarithmic EBOPs axis requires positive EBOPs; use --no-log-x")

    fig, ax = plt.subplots(figsize=(8, 5))
    trials = sorted({p[3] for p in points})
    trial_indices = {
        trial: int(match[1]) for trial in trials
        if (match := re.fullmatch(r"trial_(\d+)", trial.name))
    }
    use_colorbar = len(trial_indices) == len(trials)
    if use_colorbar:
        low, high = min(trial_indices.values()), max(trial_indices.values())
        norm = Normalize(vmin=low if low != high else low - 0.5,
                         vmax=high if low != high else high + 0.5)
        cmap = plt.get_cmap("viridis")
        trials.sort(key=trial_indices.get)
    for trial in trials:
        group = [p for p in points if p[3] == trial]
        ax.scatter([p[0] for p in group], [p[1] for p in group],
                   label="_nolegend_" if use_colorbar else str(trial.relative_to(args.directory)) or trial.name,
                   color=cmap(norm(trial_indices[trial])) if use_colorbar else None,
                   alpha=0.65)
    front = pareto_front(points, args.direction)
    ax.plot([p[0] for p in front], [p[1] for p in front], "k.-", label="Pareto front")
    if args.annotate:
        for ebops, score, epoch, _ in front:
            ax.annotate(str(epoch), (ebops, score), xytext=(4, 5), textcoords="offset points")
    if args.log_x:
        ax.set_xscale("log")
    ax.set(xlabel="EBOPs", ylabel=metric_label,
           title="Pareto front")
    ax.grid(True, alpha=0.25)
    if use_colorbar:
        colorbar = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), ax=ax, pad=0.03)
        colorbar.set_label("Trial index")
        if low == high:
            colorbar.set_ticks([low])
        else:
            colorbar.locator = MaxNLocator(nbins=6, integer=True)
            colorbar.update_ticks()
        ax.legend(loc="best", frameon=False)
    else:
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.15),
                  ncol=min(4, len(trials) + 1), fontsize="small", frameon=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=150)
    plt.close(fig)
    print(f"Saved {output}: {len(points)} checkpoints, {len(front)} front points")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory", nargs="?", type=Path, default=DEFAULT_DIRECTORY,
        help="Checkpoint root (default: repository out/qat_pareto).",
    )
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument("--window", type=int, default=10,
                        help="Improvement window in observed trials (default: 10).")
    parser.add_argument("--log-y", action="store_true", help="Logarithmic score axis.")
    parser.add_argument("--direction", choices=("minimize", "maximize"), default=None,
                        help="Override meta.direction from the training configuration.")
    parser.add_argument("--params", type=Path,
                        default=Path(__file__).resolve().parents[1] / "project/params.yml")
    parser.add_argument("--pareto-output", type=Path)
    parser.add_argument("--log-x", action=argparse.BooleanOptionalAction, default=True,
                        help="Logarithmic EBOPs axis (default: enabled).")
    parser.add_argument("--annotate", action="store_true", help="Label Pareto front epochs.")
    args = parser.parse_args()
    import yaml

    with args.params.open() as stream:
        meta = (yaml.safe_load(stream) or {}).get("meta", {})
    kinds = {match["metric"] for path in args.directory.rglob("*.weights.h5")
             if (match := CHECKPOINT.fullmatch(path.name))}
    if len(kinds) > 1:
        parser.error("Cannot mix score and val_loss checkpoints in one plot")
    legacy_loss = kinds == {"val_loss"}
    args.direction = args.direction or ("minimize" if legacy_loss else meta.get("direction", "minimize"))
    if args.direction not in ("minimize", "maximize"):
        parser.error("meta.direction must be minimize or maximize")
    metric_label = "Validation loss" if legacy_loss else meta.get("objective", "Objective score")
    if args.window < 1:
        parser.error("--window must be positive")
    scores = load_trial_scores(args.directory, args.direction)
    if not scores:
        parser.error(f"No finite per-trial checkpoint scores in {args.directory}")
    if args.log_y and any(score <= 0 for _, score in scores):
        parser.error("--log-y requires strictly positive scores")
    output = args.output or args.directory.parent / "scan_progress.png"

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator

    plt.rcParams['figure.dpi'] = 200
    plt.rcParams['figure.constrained_layout.use'] = True

    trials, values = zip(*scores)
    best, gains = convergence(scores, args.window, args.direction)
    select = min if args.direction == "minimize" else max
    winner, winning_score = select(scores, key=lambda item: item[1])
    fig, (ax, improvement) = plt.subplots(
        2, 1, figsize=(10, 7), sharex=True,
        gridspec_kw={"height_ratios": [2, 1]},
    )
    ax.scatter(trials, values, alpha=0.6, label="Best saved score per trial")
    ax.step(trials, best, where="post", color="tab:orange", label="Best so far")
    ax.scatter([winner], [winning_score], marker="*", s=160, color="tab:red",
               label=f"Best: trial {winner}, score {winning_score:.6g}", zorder=5)
    ax.set(ylabel=f"{metric_label}",
           title="Hyperparameter scan progress")
    if args.log_y:
        ax.set_yscale("log")
    ax.legend()
    improvement.plot(trials, gains, ".-", color="tab:green")
    improvement.axhline(0, color="gray", linewidth=0.8)
    improvement.set(
        xlabel="Trial index", ylabel="Best-score improvement (%)",
        title=f"Improvement over previous {args.window} observed trials",
    )
    improvement.xaxis.set_major_locator(MaxNLocator(integer=True))
    for panel in (ax, improvement):
        panel.grid(True, alpha=0.25)
    fig.suptitle("Reconstructed from saved checkpoints; trial status unavailable", fontsize=10)
    output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output, dpi=150)
    plt.close(fig)
    print(f"Saved {output}: {len(scores)} observed trials; "
          f"best trial {winner}, score={winning_score:.8g}")
    since_best = len(scores) - 1 - next(
        i for i, (_, score) in enumerate(scores) if score == winning_score
    )
    print(f"Observed trials since last strict improvement: {since_best}")
    points = load_points(args.directory)
    if not points:
        parser.error(f"No finite EBOPs checkpoint metrics in {args.directory}")
    try:
        plot_pareto(points, args.pareto_output or args.directory.parent / "pareto_front.png",
                    args, metric_label)
    except ValueError as error:
        parser.error(str(error))
    print("A plateau suggests diminishing returns; it does not prove convergence. "
          "Missing trials are omitted; in-progress trials may be included.")


if __name__ == "__main__":
    main()
