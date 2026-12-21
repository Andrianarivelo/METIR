"""Generate a deterministic test study. No measured research data are bundled."""

import numpy as np

from .chem import annotate, references
from .io import analyse, feature, project
from .metadata import finalize, initialize
from .stats import explore


def _extra_ions(p, mode):
    """Simulate a second measurement of known specimens, plus three related ions."""
    from .reference import ADDUCTS

    rng = np.random.default_rng(182)

    def measured(label, source, mass, rt, fraction):
        dest = feature(p, mode, label)
        dest.update(
            aligned=True,
            mz=round(mass, 6),
            rt=rt,
            areas={
                s: round(v * fraction * rng.lognormal(0, 0.06), 2)
                for s, v in source["areas"].items()
            },
        )
        return dest

    if mode == "POS":
        parent = p["features"]["POS/1042"]
        for i, step in enumerate(
            [
                1.003354835,
                2.00670967,
                ADDUCTS["POS"]["[M+Na]+"] - ADDUCTS["POS"]["[M+H]+"],
            ]
        ):
            measured(
                f"9{i + 1}01",
                parent,
                parent["mz"] + step,
                parent["rt"] + 0.003,
                [0.12, 0.01, 0.28][i],
            )
    else:
        for i, key in enumerate(["1042", "1079", "1116", "1153", "1227", "1264"]):
            original = p["features"]["POS/" + key]
            mass = original["mz"] - 2 * ADDUCTS["POS"]["[M+H]+"]
            dest = measured(str(8101 + i), original, mass, original["rt"] + 0.01, 0.6)
            dest["candidates"] = [dict(original["candidates"][0], adduct="[M-H]-")]
            dest["ranking"] = "Reported rank"


def demo(dual=False):
    p = project("Rat plasma")
    p["demo"] = True
    if dual:
        p.update(dualExample=True, title="Paired plasma · simulation")
    rng = np.random.default_rng(42)
    library = list(references().values())
    for mode in ("POS", "NEG"):
        pos = mode == "POS"
        samples = p["samples"][mode]
        for i in range(32):
            samples[f"S{i + 1:02}"] = {
                "Diet": ["Control", "Enriched"][i // 16],
                "Sex": ["Female", "Male"][i // 8 % 2],
            }
        refs = library[:9] + library[-2:] if pos else library[8:17]
        for i in range(158):
            f = feature(p, mode, str(1042 + (i * 37) % 583))
            rt = float(rng.uniform(0.7, 15.7))
            mz = float(max(65, rng.normal(135 + rt * 27, 107)))
            if i < len(refs):
                ref = refs[i]
                mz = ref["mass"] + (1.007276 if pos else -1.007276)
                rt = (
                    [6.18, 5.58, 3.8, 4.28, 1.33, 1.86, 2.1, 1.05, 9.43, 2.74, 7.23][i]
                    if pos
                    else [9.44, 12.6, 14.4, 13.8, 1.38, 1.64, 6.17, 2.29, 2.8][i]
                )
                c = annotate(
                    dict(
                        **ref,
                        adduct="[M+H]+" if pos else "[M-H]-",
                        rank=1,
                        score=round(-rng.uniform(14, 86), 2),
                        confidence=round(rng.uniform(0.57, 0.98), 3),
                    )
                )
                f["candidates"] = [c]
                f["ranking"] = "Reported rank"
                if i % 2 == 0:
                    f["spectra"] = [
                        dict(
                            name=ref["name"],
                            cosine=round(rng.uniform(0.82, 0.98), 2),
                            analog=False,
                            key=ref["inchikey"],
                        )
                    ]
            if i < 62:
                family = (
                    refs[i]["family"]
                    if i < len(refs)
                    else rng.choice(
                        [
                            "Fatty acids",
                            "Glycerolipids",
                            "Amino acids",
                            "Steroids",
                            "Purines",
                            "Organic acids",
                        ]
                    )
                )
                f["canopus"] = dict(family=family, formula="", file="Simulation")
            a, b, c = rng.normal(0, 0.045, 3)
            if i == 0:
                a, b, c = 1.6, 0.02, 0.01
            elif i < 10:
                a = (-1) ** i * (1.4 - i * 0.115)
            elif i < 18:
                b = (-1) ** i * rng.uniform(0.26, 0.64)
            elif i < 25:
                c = rng.uniform(0.38, 0.72)
            offset = rng.uniform(13, 20)
            f.update(aligned=True, rt=round(rt, 3), mz=round(mz, 5), target=i < 8)
            for name, r in samples.items():
                x = int(r["Diet"] == "Enriched")
                y = int(r["Sex"] == "Male")
                f["areas"][name] = round(
                    2
                    ** (
                        offset
                        + a * x
                        + b * y
                        + c * (x - 0.5) * (y - 0.5)
                        + rng.normal(0, 0.13 if not i else 0.29)
                    )
                )
        if dual:
            _extra_ions(p, mode)
        # Simulated continuous metadata for the rank association walkthrough.
        # Keep a separate seed so the original area matrix stays reproducible.
        score_rng = np.random.default_rng(954)
        guide = p["features"][mode + "/1042"]["areas"]
        for name, row in samples.items():
            row["score_test"] = str(
                round(10 * np.log2(guide[name]) - 120 + score_rng.normal(0, 1.5), 2)
            )
            row["score_rechute"] = str(round(score_rng.uniform(0, 20), 2))
        # Exercise the same editable sheet as a real alignment.
        state = initialize(list(samples), samples)
        state["sheet"]["factors"] = ["Diet", "Sex"]
        finalize(**state)
        p.setdefault("sheets", {})[mode] = state["sheet"]
        p["samples"][mode] = state["samples"]
        # Enough resolution for a per-feature BH screen in the demo.
        analyse(p, mode, ["Diet", "Sex"], 999, "Unit variance")
        # Include a real two-group comparison so the simulated block overview
        # can distinguish test results from detection at first launch.
        features = [f for f in p["features"].values() if f["mode"] == mode]
        p.setdefault("statistics", {})[mode] = explore(
            features,
            p["samples"][mode],
            "Diet",
            ["Control", "Enriched"],
            "None",
            "Complete only",
            "Unit variance",
        )
    return p
