"""Turns raw answers into a table, a chart and a list of mistakes."""

from __future__ import annotations

import csv
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from .run import CONDITIONS

COLORS = {"current": "#6b7280", "all": "#2a78b5", "changes": "#c2410c", "refresh": "#0f766e"}
MARKERS = {"current": "o", "all": "s", "changes": "D", "refresh": "^"}


def accuracy(rows: list[dict], samples: int = 2000) -> tuple[float, float, float]:
    """Share right, with a 95% range. Whole recordings are resampled, because questions
    about the same recording are not independent of each other."""
    groups: dict[str, list[int]] = defaultdict(list)
    for r in rows:
        groups[r["sequence"]].append(r["result"] == "right")
    right = np.array([sum(g) for g in groups.values()], float)
    total = np.array([len(g) for g in groups.values()], float)
    mean = right.sum() / total.sum()
    if len(groups) < 2:
        return mean, float("nan"), float("nan")
    pick = np.random.default_rng(0).integers(0, len(groups), (samples, len(groups)))
    means = right[pick].sum(1) / total[pick].sum(1)
    low, high = np.percentile(means, [2.5, 97.5])
    return mean, float(low), float(high)


def summarize(rows: list[dict], folder: Path, model: str, pretend: bool) -> None:
    if not rows:
        print("There are no answers to summarize yet.")
        return
    cells = defaultdict(list)
    for r in rows:
        cells[r["condition"], r["changes"]].append(r)
    steps = sorted({r["changes"] for r in rows})
    names = [c for c in CONDITIONS if any(r["condition"] == c for r in rows)]
    table = []
    for name in names:
        for step in steps:
            group = cells.get((name, step))
            if not group:
                continue
            mean, low, high = accuracy(group)
            count = Counter(r["result"] for r in group)
            table.append({"condition": CONDITIONS[name], "changes": step, "questions": len(group),
                          "accuracy": round(mean, 4), "low_95": round(low, 4), "high_95": round(high, 4),
                          **{k: count[k] for k in ("right", "outdated", "unknown", "wrong", "unreadable")}})
    with (folder / "results.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, table[0].keys())
        writer.writeheader()
        writer.writerows(table)
    with (folder / "mistakes.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, rows[0].keys())
        writer.writeheader()
        writer.writerows(r for r in rows if r["result"] != "right")

    if pretend:
        print("PRETEND RUN: these numbers are made up to test the software. They are not findings.")
    print(f"{'':<26}" + "".join(f"{s:>5} changes" for s in steps))
    for name in names:
        print(f"{CONDITIONS[name]:<26}" + "".join(
            f"{accuracy(cells[name, s])[0]:>13.0%}" if (name, s) in cells else f"{'-':>13}"
            for s in steps))
    _chart(cells, names, steps, folder / "chart.png", model, pretend)
    print("Saved results.csv, mistakes.csv and chart.png in", folder)


def _chart(cells, names, steps, path: Path, model: str, pretend: bool) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(8, 5), dpi=150)
    spots = np.arange(len(steps))
    for i, name in enumerate(names):
        have = [(x, *accuracy(cells[name, s])) for x, s in zip(spots, steps) if (name, s) in cells]
        x, mean, low, high = np.array(have).T
        x = x + (i - (len(names) - 1) / 2) * 0.06      # keep the ranges from overlapping
        ax.errorbar(x, mean * 100, yerr=np.nan_to_num([(mean - low) * 100, (high - mean) * 100]).clip(0),
                    color=COLORS[name], marker=MARKERS[name], linewidth=2, capsize=3,
                    label=CONDITIONS[name])
    ax.set_xticks(spots, steps)
    ax.set_ylim(0, 104)
    ax.set_xlabel("Number of changes shown")
    ax.set_ylabel("Questions answered correctly (%)")
    ax.set_title("Made-up numbers for testing the software" if pretend else
                 f"Following a screen from changes alone: {model}", loc="left", fontsize=12)
    ax.grid(axis="y", alpha=0.25)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, loc="lower left")
    if pretend:
        ax.text(0.5, 0.5, "NOT REAL RESULTS", transform=ax.transAxes, ha="center", va="center",
                fontsize=34, color="#b91c1c", alpha=0.25, rotation=18)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
