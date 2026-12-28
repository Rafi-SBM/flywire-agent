"""Draw docs/figures/version_drift.svg from the saved drift results."""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

RESULT = Path("experiments/results/version_drift_630_783.json")
OUT = Path("docs/figures/version_drift.svg")
INK, MUTED, GRID = "#0f172a", "#475569", "#e2e8f0"


def main() -> None:
    h = json.loads(RESULT.read_text(encoding="utf-8"))["share_of_v630_count"]
    names, n = h["bin_centre_percent"], h["type_pairs"]
    plt.rcParams.update({"font.family": "sans-serif", "font.size": 10, "svg.hashsalt": "drift"})
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), sharey=True, facecolor="white")
    panels = [("stale", "Old v630 IDs used on v783", "#b45309"), ("mapped", "IDs mapped to v783 first", "#0369a1")]
    for ax, (key, title, colour) in zip(axes, panels, strict=True):
        share = [100 * c / n for c in h[key]]
        ax.bar(range(len(names)), share, width=0.86, color=colour)
        ax.set_title(title, loc="left", color=INK, fontsize=11, fontweight="bold")
        ax.set_xticks(range(0, len(names), 2), [names[i] + "%" for i in range(0, len(names), 2)])
        ax.set_ylim(0, 106)
        ax.set_yticks([0, 50, 100], ["0", "50%", "100%"])
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, colors=MUTED)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color("#94a3b8")
        for i in (0, 10):
            if share[i] >= 1:
                ax.text(i, share[i] + 2, f"{share[i]:.0f}%", ha="center", color=INK, fontsize=10)
    axes[0].set_ylabel("Share of type-to-type connections", color=MUTED)
    fig.supxlabel("Synapses counted on v783, compared with v630", color=MUTED, fontsize=10)
    fig.tight_layout()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, metadata={"Date": None})


if __name__ == "__main__":
    main()
