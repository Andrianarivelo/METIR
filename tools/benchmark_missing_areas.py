"""Compare ASCA+ missing-area policies on a saved METIR study (read only).

Run 1 (METIR environment): fits the same design under each policy, screens
the chosen effect feature by feature and writes CSV tables.
Run 2 (any Python with Matplotlib, --figures-only): draws the comparison as
PDF, PNG and SVG from those tables.

The study file is only read. Nothing is written back to it.
"""

import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path

# ---------------------------------------------------------------- settings
ROOT = Path(__file__).resolve().parents[1]
STUDY = Path(
    os.environ.get("METIR_REFERENCE_STUDY", ROOT.parents[1] / "METIR_dataset")
) / os.environ.get("METIR_STUDY_FILE", "METIR-study.metir")
OUTPUT = ROOT / "outputs" / "ASCA-missing"
MODE = "POS"
FACTORS = ["group", "series"]  # Same design as the desktop dialog.
DEPTH = 2  # Up to two-way interactions.
SCALING = "Unit variance"
PERMUTATIONS = 999
SEED = 82
SCREEN_TERMS = ["group", "series"]  # Effects screened feature by feature.
FEATURE_Q = 0.05
# Policies compared. The first one is the desktop default.
POLICIES = [
    ("Fill 0.5×min, ≤50% missing", dict(policy="Replace missing", replacement=0.5, maxMissing=50)),
    ("Fill 0.2×min, ≤50% missing", dict(policy="Replace missing", replacement=0.2, maxMissing=50)),
    ("Fill 0.5×min, ≤20% missing", dict(policy="Replace missing", replacement=0.5, maxMissing=20)),
    ("Complete only", dict(policy="Complete only")),
]
# Figure styling.
COLORS = ["#16578C", "#4C8FC4", "#BD4F20", "#6B7B8A"]
INK, MUTED = "#162C40", "#5C6F80"
FIGSIZE = (11.0, 3.6)
DPI = 320
FORMATS = ("pdf", "png", "svg")


def compute():
    """Fit every policy on an in-memory copy and write the CSV tables."""
    sys.path.insert(0, str(ROOT))
    from metir import io
    from metir.match_screen import screen

    with open(STUDY, encoding="utf-8") as handle:
        original = handle.read()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    terms, policies, screens, overlap = [], [], [], {}
    for label, policy in POLICIES:
        project = json.loads(original)  # Fresh copy for every policy.
        start = time.perf_counter()
        io.analyse(
            project, MODE, FACTORS, PERMUTATIONS, SCALING,
            depth=DEPTH, seed=SEED, missing=policy,
        )
        fitted = time.perf_counter() - start
        models = project["models"][MODE]
        info = models[0]["missing"]
        for m in models:
            terms.append(dict(
                policy=label, effect=m["term"], df=m["df"][0], residual_df=m["df"][1],
                partial_percent=round(m["partial"], 4), pseudo_F=round(m["F"], 5),
                p=m["p"], BH_q=m["q"], permutations=m["permutations"],
            ))
        start = time.perf_counter()
        for term in SCREEN_TERMS:
            result = screen(project, MODE, term, FEATURE_Q)
            overlap[label, term] = set(result["keys"])
            ps = [t["p"] for t in result["tests"].values() if t["p"] is not None]
            qs = [t["q"] for t in result["tests"].values() if t["q"] is not None]
            screens.append(dict(
                policy=label, effect=term, tested=len(ps),
                features_q_le=len(result["keys"]),
                features_p_le_05=sum(x <= 0.05 for x in ps),
                expected_under_null=round(0.05 * len(ps), 1),
                min_p=min(ps), min_q=round(min(qs), 4),
                permutations=result["permutations"],
            ))
        screened = time.perf_counter() - start
        policies.append(dict(
            policy=label, rule=info["policy"], fill_fraction=info["replacement"],
            max_missing_percent=info["maxMissing"], input_features=info["input"],
            kept=info["kept"], excluded=info["excluded"], filled_features=info["withGaps"],
            filled_cells=info["replaced"], filled_cell_percent=round(100 * info["replaced"] / info["cells"], 3),
            fit_seconds=round(fitted, 2), screen_seconds=round(screened, 2),
        ))
        hits = ", ".join(f"{r['effect']} {r['features_q_le']:,}" for r in screens if r["policy"] == label)
        print(f"{label}: kept {info['kept']:,} · features q <= {FEATURE_Q}: {hits}")
    # Agreement of the screened feature sets with the default policy.
    reference = POLICIES[0][0]
    for row in screens:
        mine, base = overlap[row["policy"], row["effect"]], overlap[reference, row["effect"]]
        row["shared_with_default"] = len(mine & base)
        row["jaccard_vs_default"] = round(len(mine & base) / len(mine | base), 4) if mine | base else ""
    write("policies.csv", policies)
    write("screens.csv", screens)
    write("terms.csv", terms)
    print("Tables in", OUTPUT)


def write(name, rows):
    """Write a list of dictionaries as one CSV table."""
    with open(OUTPUT / name, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def read(name):
    with open(OUTPUT / name, encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def figures():
    """Three compact panels: features kept, profile q per effect, screened hits."""
    import matplotlib.pyplot as plt

    policies, terms = read("policies.csv"), read("terms.csv")
    labels = [r["policy"] for r in policies]
    effects = list(dict.fromkeys(r["effect"] for r in terms))
    plt.rcParams.update({"font.size": 8.5, "axes.edgecolor": MUTED, "axes.labelcolor": INK,
                         "xtick.color": INK, "ytick.color": INK, "font.family": "DejaVu Sans"})
    fig, axes = plt.subplots(1, 3, figsize=FIGSIZE, constrained_layout=True)
    y = range(len(labels))

    ax = axes[0]
    kept = [int(r["kept"]) for r in policies]
    ax.barh(y, kept, height=0.22, color=COLORS[: len(labels)])
    for i, r in enumerate(policies):
        ax.text(kept[i], i, f"  {kept[i]:,}  ({float(r['filled_cell_percent']):.1f}% cells filled)",
                va="center", fontsize=7.5, color=INK)
    ax.set(yticks=list(y), yticklabels=labels, xlabel="Features entering ASCA+",
           xlim=(0, max(kept) * 1.75), title="A · Features kept")
    ax.invert_yaxis()

    ax = axes[1]
    width = 0.8 / len(labels)
    for i, label in enumerate(labels):
        qs = [next(float(t["BH_q"]) for t in terms if t["policy"] == label and t["effect"] == e)
              for e in effects]
        xs = [k + (i - (len(labels) - 1) / 2) * width for k in range(len(effects))]
        ax.bar(xs, qs, width=width * 0.45, color=COLORS[i], label=label)
    ax.axhline(0.05, color=MUTED, lw=0.8, ls="--")
    ax.text(1.28, 0.065, "q = 0.05", va="bottom", ha="center", fontsize=7, color=MUTED)
    ax.set(xticks=range(len(effects)), xticklabels=effects, ylabel="Profile BH q (999 permutations)",
           ylim=(0, 1.2), title="B · Whole-profile ASCA+ tests")
    ax.legend(frameon=False, fontsize=7, loc="upper left")

    ax = axes[2]
    # Raw permutation p values against the 5% expected if no feature responds.
    screens = read("screens.csv")
    screened = list(dict.fromkeys(r["effect"] for r in screens))
    top = max(int(r["features_p_le_05"]) / float(r["expected_under_null"]) for r in screens)
    for i, label in enumerate(labels):
        rows = [next(r for r in screens if r["policy"] == label and r["effect"] == e) for e in screened]
        xs = [k + (i - (len(labels) - 1) / 2) * width for k in range(len(screened))]
        ratio = [int(r["features_p_le_05"]) / float(r["expected_under_null"]) for r in rows]
        ax.bar(xs, ratio, width=width * 0.45, color=COLORS[i])
    ax.axhline(1, color=MUTED, lw=0.8, ls="--")
    ax.text(0.5, 1.08, "null", fontsize=7, color=MUTED, ha="center", va="bottom")
    passed = sum(int(r["features_q_le"]) for r in screens)
    ax.text(0.02, 0.97, f"Features passing BH q ≤ {FEATURE_Q}: {passed}", transform=ax.transAxes,
            fontsize=7.5, color=INK, va="top")
    ax.set(xticks=range(len(screened)), xticklabels=screened, ylim=(0, top * 1.2),
           ylabel="Observed / expected features with p ≤ 0.05", title="C · Feature-wise screen")
    for ax in axes:
        ax.spines[["top", "right"]].set_visible(False)
        ax.title.set(fontsize=9, color=INK, ha="left", x=0)
    for fmt in FORMATS:
        fig.savefig(OUTPUT / f"missing-policies.{fmt}", dpi=DPI)
    print("Figures in", OUTPUT)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # Policy labels use ≤ and ×.
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--figures-only", action="store_true")
    if parser.parse_args().figures_only:
        figures()
    else:
        compute()
