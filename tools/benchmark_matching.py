"""Time legacy candidate retrieval and evidence ranking on a local project copy.

Run the benchmark in the METIR environment. Use --plot-only in an environment
with matplotlib to render the existing CSV. No downloads or library edits.
"""

import argparse
import csv
import gc
import json
from pathlib import Path
from statistics import median
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "Auto-match"
COLORS = ("#61748f", "#007d78", "#5750ae")
NAMES = ("ChEBI mass only", "Auto-match, all", "Auto-match, significant")
sys.path.insert(0, str(ROOT))


def measure(args):
    """Time the engine alone. Refit once before timing if factors were supplied."""
    from metir import automatch, io, reference
    from metir.catalogs import Catalog

    data = json.loads(args.project.read_text(encoding="utf-8-sig"))
    catalog = Catalog(Path.home() / ".metir")
    if args.factors:
        io.analyse(data, args.mode, args.factors, args.permutations, "Unit variance")
    ions = [
        {k: f[k] for k in ("key", "mode", "mz")}
        for f in data["features"].values()
        if f["mode"] == args.mode and f.get("mz")
    ]
    settings = dict(ppm=5, species=args.species, matrix=args.matrix, autoDownload=False)
    # Prepare the common ChEBI index before timing either implementation.
    reference._index()
    measurements = []
    for run in range(args.repeats):
        for j in range(len(NAMES)):
            i = (run + j) % len(NAMES)
            gc.collect()
            start = time.perf_counter()
            if i == 0:
                result = reference.scan(
                    {"ions": ions},
                    args.mode,
                    dict(ppm=5, adducts=list(reference.ADDUCTS[args.mode])),
                )
            else:
                result = automatch.match(
                    data,
                    args.mode,
                    dict(settings, term=args.term if i == 2 else ""),
                    catalog=catalog,
                )
            seconds = time.perf_counter() - start
            screen = result.get("screen") or {}
            measurements.append(
                dict(
                    method=NAMES[i],
                    run=run + 1,
                    seconds=round(seconds, 5),
                    measured=len(ions),
                    tested=len(screen.get("tests", {})),
                    scanned=result["scanned"],
                    with_candidates=result["matched"],
                    alternatives=len(result["rows"]),
                    eligible=sum(x.get("eligible", False) for x in result["rows"]),
                    provisional=sum(
                        x.get("preview", False) and not x["eligible"]
                        for x in result["rows"]
                    ),
                    effect=screen.get("term", ""),
                    permutations=screen.get("permutations", ""),
                    indexes="chebi" if i == 0 else " ".join(result["sources"]),
                )
            )
            print(
                NAMES[i],
                result["scanned"],
                result["matched"],
                round(seconds, 3),
                flush=True,
            )
            del result
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "timing.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=measurements[0].keys())
        writer.writeheader()
        writer.writerows(measurements)


def plot(folder):
    """Plot all timings and median, with separate denominators for each task."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    with (folder / "timing.csv").open(encoding="utf-8") as file:
        data = list(csv.DictReader(file))
    fig, ax = plt.subplots(figsize=(8, 3.55))
    fig.subplots_adjust(left=0.30, right=0.85, bottom=0.28, top=0.81)
    for i, name in enumerate(NAMES):
        group = [r for r in data if r["method"] == name]
        timing = [float(r["seconds"]) for r in group]
        middle = median(timing)
        y = 2 - i
        ax.hlines(y, 0, middle, color=COLORS[i], linewidth=3)
        ax.scatter(
            timing,
            [y] * len(timing),
            s=32,
            facecolor="white",
            edgecolor=COLORS[i],
            zorder=3,
        )
        ax.text(
            1.02,
            y,
            f"{middle:.3f} s",
            va="center",
            transform=ax.get_yaxis_transform(),
            color=COLORS[i],
            weight="bold",
        )
        ax.text(
            -0.04,
            y - 0.17,
            f"{int(group[0]['scanned']):,} ions searched",
            ha="right",
            va="top",
            transform=ax.get_yaxis_transform(),
            fontsize=9,
            color="#566674",
        )
    ax.set_yticks([2, 1, 0], NAMES)
    ax.set_ylim(-0.5, 2.5)
    ax.set_xlim(left=0)
    ax.tick_params(length=0, pad=12)
    ax.spines[:].set_visible(False)
    ax.grid(axis="x", alpha=0.18)
    ax.set_axisbelow(True)
    fig.text(0.06, 0.9, "Feature matching time", fontweight="bold", fontsize=15)
    fig.text(0.855, 0.9, "Median", fontweight="bold", fontsize=10)
    fig.text(
        0.06,
        0.095,
        "Seconds per run. Circles show individual runs. The significant subset includes feature tests.",
        fontsize=9,
    )
    fig.text(
        0.06,
        0.042,
        "Search scope and evidence differ. Excludes installation, ASCA+ fit, rendering and autosave.",
        fontsize=9,
    )
    for ext in ("svg", "png", "pdf"):
        fig.savefig(folder / ("timing." + ext), dpi=210)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path)
    parser.add_argument("--output", type=Path, default=OUT)
    parser.add_argument("--term", default="group")
    parser.add_argument("--mode", choices=("POS", "NEG"), default="POS")
    parser.add_argument("--species", default="Rat")
    parser.add_argument("--matrix", default="plasma")
    parser.add_argument("--factors", nargs="+")
    parser.add_argument("--permutations", type=int, default=999)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--plot-only", action="store_true")
    args = parser.parse_args()
    if args.plot_only:
        plot(args.output)
    elif args.project and args.repeats > 0:
        measure(args)
    else:
        parser.error("Provide --project and a positive repeat count, or --plot-only.")
