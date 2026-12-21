"""Compare three production policies on one unmodified POS project.

The optional repeat check freezes the top passing reference before looking
at a different injection. It measures recurrence, never identity accuracy.
"""

import argparse
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from . import benchmark_workflows as bench
else:
    import benchmark_workflows as bench

SOURCE = bench.INPUT
OUTPUT = bench.ROOT / "outputs" / "Brain" / "benchmark"
POLICIES = ("combined", "classic", "tiers")
LABELS = ("Combined", "Classic", "Evidence tiers")
COLORS = ("#29639B", "#AC5628", "#008273")
PANEL = (10.4, 4.35)
DPI = 320
VERSION = 1


def analyze(source, folder, raw_folder=None, recompute=False):
    """Match every paired feature using the same installed local indexes and scans."""
    project = bench.read(source)
    sha = bench.file_hash(source)
    opts = bench.project_options(project)
    cache = folder / "intermediate"
    cache.mkdir(parents=True, exist_ok=True)
    data, scans = bench.run_workflows(
        project, opts, cache, sha, recompute, workflows=POLICIES
    )
    keys = set(data["combined"]["records"])
    if any(set(d["records"]) != keys for d in data.values()):
        raise ValueError(
            "Unpaired candidate pools. Check library coverage and settings."
        )
    if sum(data["tiers"]["levels"].values()) != len(project["features"]):
        raise ValueError("Evidence ledger incomplete")
    repeat = (
        bench.replicate_data(
            project,
            bench.injections(project, raw_folder),
            cache,
            sha,
            opts["ppm"],
            recompute,
        )
        if raw_folder
        else {}
    )
    summary, checks, leaders = [], [], []
    for name in POLICIES:
        result = data[name]
        stats = bench.metrics(result, scans)
        rows = (
            bench.repeat_audit(data, scans, repeat, result["settings"], name)
            if repeat
            else []
        )
        # The comparison uses the same cosine and fragment cutoffs for each policy.
        # Missing scans remain missing. Never count them as mismatches.
        for r in rows:
            r["original_injection"] = project["features"][r["feature"]]["fragment"][
                "sample"
            ]
            assert r["other_injection"] != r["original_injection"]
        by_id = {r["feature"]: r for r in rows}
        for key, row in result["records"].items():
            if row["good"]:
                check = by_id.get(key, {})
                if check and (check["rank"] != 1 or check["inchikey"] != row["key"]):
                    check = {}
                leaders.append(
                    dict(
                        workflow=name,
                        feature_key=key,
                        name=row["name"],
                        full_key=row["key"],
                        adduct=row["adduct"],
                        reason=row["reason"],
                        score=row["score"],
                        cosine=row["leader_cosine"],
                        explained=row["explained"],
                        repeat_common=check.get("repeat_basic"),
                        repeat_tiers=check.get("repeat_tiers"),
                    )
                )
        good = [r for r in leaders if r["workflow"] == name]
        summary.append(
            dict(
                workflow=name,
                **stats,
                distinct_good_keys=len({r["full_key"] for r in good}),
                repeat_assessed=sum(r["repeat_common"] is not None for r in good),
                repeat_pass=sum(r["repeat_common"] is True for r in good),
                vs_combined=stats["good"] - data["combined"]["ranking"]["strong"],
                unit="aligned positive feature",
                test="descriptive paired census",
                p_value="not applicable",
                reason="Shared scans, related ions, no independent identity truth",
                source_sha256=sha,
            )
        )
        checks.extend(rows)
    assert sha == bench.file_hash(source)
    bench.table(folder / "comparison.csv", summary)
    if checks:
        bench.table(folder / "spectra.csv", checks)
    if leaders:
        bench.table(folder / "good-leaders.csv", leaders)
    else:
        (folder / "good-leaders.csv").write_text(
            "workflow,feature_key,name\n", encoding="utf-8"
        )
    bundle = dict(
        version=VERSION,
        created=datetime.now(timezone.utc).isoformat(),
        source=source.name,
        stamp=data["tiers"]["stamp"],
        policies=list(POLICIES),
        summary=summary,
        levels=data["tiers"]["levels"],
        methods=data["tiers"]["methods"],
        replication=repeat.get("stamp"),
        settings=data["tiers"]["settings"],
    )
    bench.store(cache / "tiers-comparison.json", bundle)
    print(summary, flush=True)
    return bundle


def draw(folder):
    """Show comparable yields on independent axes. No inference from counts."""
    import matplotlib as mpl

    mpl.use("Agg")
    import matplotlib.pyplot as plt

    bundle = bench.read(folder / "intermediate" / "tiers-comparison.json")
    if bundle["version"] != VERSION or bundle["policies"] != list(POLICIES):
        raise ValueError("Recompute the benchmark before rendering")
    results = bundle["summary"]
    cfg = bundle["settings"]
    ink = "#182F42"
    mpl.rcParams.update(
        {
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "font.size": 10,
            "text.color": ink,
            "axes.labelcolor": ink,
            "ytick.color": ink,
        }
    )
    fig, axes = plt.subplots(1, 2, figsize=PANEL)
    fig.subplots_adjust(left=0.18, right=0.96, top=0.67, bottom=0.32, wspace=0.31)
    fig.text(
        0.035,
        0.905,
        "Molecular annotation across three workflows",
        weight="bold",
        size=16,
    )
    fig.text(
        0.035,
        0.828,
        f"{bundle['source']}   /   {results[0]['features']:,} positive features   /   {results[0]['compatible_ms2']:,} linked spectra   /   {results[0]['candidate_pairs']:,} pairs scored per workflow",
        color="#506477",
    )
    for j, (ax, metric, title) in enumerate(
        zip(
            axes,
            ("local_leader", "good"),
            (
                "A    Leaders with local MS² support",
                "B    Leaders eligible for auto-pin",
            ),
        )
    ):
        values = [x[metric] for x in results]
        span = max(1, max(values))
        ax.barh([2, 1, 0], values, height=0.31, color=COLORS)
        ax.set_yticks([2, 1, 0], LABELS if j == 0 else [""] * 3)
        ax.set(xlim=(0, 1.24 * span), ylim=(-0.5, 2.5), xticks=[])
        ax.tick_params(length=0, pad=10)
        ax.spines[:].set_visible(False)
        ax.set_title(title, loc="left", fontsize=11, weight="bold", pad=10)
        for i, v in enumerate(values):
            ax.text(
                v + 0.03 * span,
                2 - i,
                str(v),
                va="center",
                weight="bold",
                color=COLORS[i],
                size=11,
            )
    tail = results[2]
    note = f"Evidence tiers     {tail['good']} features, {tail['distinct_good_keys']} distinct structure keys."
    if bundle["replication"]:
        note += f"    {tail['repeat_pass']}/{tail['repeat_assessed']} assessable matches recurred in another injection."
    fig.text(0.035, 0.192, note, size=10, weight="bold", color=COLORS[-1])
    fig.text(
        0.035,
        0.111,
        "Paired descriptive counts. A feature can share a molecule with another feature. No independent identity labels.",
        size=9,
    )
    if bundle["replication"]:
        fig.text(
            0.035,
            0.058,
            f"Repeat check fixed the GNPS accession and required cosine ≥ {cfg['minCosine']:g} and ≥ {cfg['minFragments']} paired products. This tests spectral recurrence only.",
            size=9,
        )
    for ext in ("pdf", "svg", "png"):
        fig.savefig(folder / f"evidence-tiers.{ext}", dpi=DPI)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--raw-folder", type=Path)
    parser.add_argument("--recompute", action="store_true")
    parser.add_argument("--figures-only", action="store_true")
    parser.add_argument("--no-figures", action="store_true")
    args = parser.parse_args()
    if not args.figures_only:
        analyze(args.source, args.output, args.raw_folder, args.recompute)
    if not args.no_figures:
        draw(args.output)
