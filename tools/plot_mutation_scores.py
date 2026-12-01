"""Draw docs/figures/mutation-scores.png from the mutmut tallies.

Needs matplotlib (not in requirements.txt):  pip install matplotlib
The numbers are the course score, killed / (total - equivalent), per run.
Update SCORES after a new mutmut run.
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "figures" / "mutation-scores.png"

# (label, run 1 with the original 76 tests, final run with 96 tests).
# Course score = killed / (total - equivalent); timeouts count as killed.
# Source: docs/mutation-testing.md, "Results".
SCORES = [
    ("booking_service.py\n(263)", 82.0, 100.0),
    ("rules.py\n(7)", 100.0, 100.0),
    ("validation.py\n(16)", 62.5, 100.0),
    ("payment.py\n(26)", 88.5, 100.0),
    ("postgres.py\n(370)", 89.0, 92.9),
    ("All\n(682)", 85.5, 96.5),
]


def main() -> None:
    labels = [s[0] for s in SCORES]
    before = [s[1] for s in SCORES]
    after = [s[2] for s in SCORES]
    x = range(len(labels))
    width = 0.38
    fig, ax = plt.subplots(figsize=(7.2, 3.4), dpi=200)
    bars1 = ax.bar([i - width / 2 for i in x], before, width, label="Run 1: original 76 tests", color="#9aa5b1")
    bars2 = ax.bar([i + width / 2 for i in x], after, width, label="Final run: 96 tests", color="#2f6db5")
    for bars in (bars1, bars2):
        for bar in bars:
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1, f"{bar.get_height():.1f}",
                    ha="center", va="bottom", fontsize=7)
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels, fontsize=8)
    ax.set_ylabel("Mutation score, killed / (total - equivalent) (%)", fontsize=8)
    ax.set_ylim(0, 112)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(fontsize=8, frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2)
    fig.tight_layout()
    fig.savefig(OUT)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
