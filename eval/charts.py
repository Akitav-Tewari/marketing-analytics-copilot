"""Draw the README charts from eval/results/summary.json."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports" / "figures"
GREY, BLUE, INK, MUTED = "#9aa0a6", "#257de0", "#1f2328", "#5f6368"
CATS = [("simple", "Simple"), ("join", "Joins"), ("time", "Dates and fiscal periods"),
        ("definition", "Business definitions"), ("multi_step", "Multi-step"), ("unanswerable", "Should decline")]


def style(ax):
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#dadce0")
    ax.tick_params(colors=MUTED, length=0)
    ax.grid(axis="x", color="#eceff1", linewidth=0.8)
    ax.set_axisbelow(True)


def main() -> None:
    s = json.loads((ROOT / "eval" / "results" / "summary.json").read_text())["configs"]
    OUT.mkdir(parents=True, exist_ok=True)
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 4.6), gridspec_kw={"width_ratios": [1, 1.5]})

    models = [("haiku", "Claude Haiku 4.5"), ("sonnet", "Claude Sonnet 5")]
    y = range(len(models))
    for i, (m, label) in enumerate(models):
        for off, mode, colour in ((-0.19, "baseline", GREY), (0.19, "copilot", BLUE)):
            v = s[f"{mode}-{m}"]["accuracy"]
            a1.barh(i + off, v, height=0.34, color=colour, edgecolor="white", linewidth=2)
            a1.text(v + 0.015, i + off, f"{v:.0%}", va="center", fontsize=10, color=INK)
    a1.set_yticks(list(y), [m[1] for m in models], fontsize=10, color=INK)
    a1.invert_yaxis()
    a1.set_xlim(0, 1.12)
    a1.xaxis.set_major_formatter(lambda x, _: f"{x:.0%}")
    a1.set_title("All 60 questions", loc="left", fontsize=11, color=INK)
    style(a1)

    for j, (k, label) in enumerate(CATS):
        for off, mode, colour in ((-0.19, "baseline", GREY), (0.19, "copilot", BLUE)):
            v = s[f"{mode}-sonnet"]["by_category"][k]
            a2.barh(j + off, v, height=0.34, color=colour, edgecolor="white", linewidth=2)
            a2.text(v + 0.015, j + off, f"{v:.0%}", va="center", fontsize=9, color=INK)
    a2.set_yticks(range(len(CATS)), [c[1] for c in CATS], fontsize=10, color=INK)
    a2.invert_yaxis()
    a2.set_xlim(0, 1.12)
    a2.xaxis.set_major_formatter(lambda x, _: f"{x:.0%}")
    a2.set_title("By question category, Claude Sonnet 5", loc="left", fontsize=11, color=INK)
    style(a2)

    handles = [plt.Rectangle((0, 0), 1, 1, color=GREY), plt.Rectangle((0, 0), 1, 1, color=BLUE)]
    fig.legend(handles, ["Schema only", "Copilot"], loc="upper left",
               bbox_to_anchor=(0.01, 0.93), ncol=2, frameon=False, fontsize=10)
    fig.suptitle("Share of test questions answered correctly", x=0.01, ha="left", fontsize=14,
                 fontweight="bold", color=INK)
    fig.text(0.01, 0.015, "60 questions with hand-checked answers: 30 on Olist's public marketing funnel, "
             "30 on a simulated B2B marketing warehouse.", fontsize=9, color=MUTED)
    fig.tight_layout(rect=(0, 0.04, 1, 0.9))
    fig.savefig(OUT / "accuracy.png", dpi=160)
    print("wrote", OUT / "accuracy.png")


if __name__ == "__main__":
    main()
