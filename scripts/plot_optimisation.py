"""Plot scan convergence from per-trial Pareto checkpoint filenames.

Only trials with surviving checkpoints are represented. Checkpoints record the
configured objective score, not necessarily validation loss, and do not record
trial completion/failure state or the sampler's uncertainty. Use --direction to
match the training configuration. Legacy val_loss filenames are also supported.
"""

import argparse
from collections import deque
import math
from pathlib import Path
import re


CHECKPOINT = re.compile(
    r"epoch=\d+_(?:score|val_loss)=(?P<score>[^_]+)_ebops=[^_]+"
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
    parser.add_argument("--direction", choices=("minimize", "maximize"), default="minimize",
                        help="Match meta.direction in the training configuration.")
    args = parser.parse_args()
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

    trials, values = zip(*scores)
    best, gains = convergence(scores, args.window, args.direction)
    select = min if args.direction == "minimize" else max
    winner, winning_score = select(scores, key=lambda item: item[1])
    fig, (ax, improvement) = plt.subplots(
        2, 1, figsize=(10, 7), sharex=True, layout="constrained",
        gridspec_kw={"height_ratios": [2, 1]},
    )
    ax.scatter(trials, values, alpha=0.6, label="Best saved score per trial")
    ax.step(trials, best, where="post", color="tab:orange", label="Best so far")
    ax.scatter([winner], [winning_score], marker="*", s=160, color="tab:red",
               label=f"Best: trial {winner}, score {winning_score:.6g}", zorder=5)
    preference = "lower" if args.direction == "minimize" else "higher"
    ax.set(ylabel=f"Objective score ({preference} is better)",
           title="Hyperparameter scan progress")
    if args.log_y:
        ax.set_yscale("log")
    ax.legend()
    improvement.plot(trials, gains, ".-", color="tab:green")
    improvement.axhline(0, color="gray", linewidth=0.8)
    improvement.set(
        xlabel="Trial index (zero-based)", ylabel="Best-score improvement (%)",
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
    print("A plateau suggests diminishing returns; it does not prove convergence. "
          "Missing trials are omitted; in-progress trials may be included.")


if __name__ == "__main__":
    main()
