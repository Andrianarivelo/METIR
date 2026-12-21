"""Experimental evidence first, with a separate statement of what each ion supports.

These are operational METIR categories. Neither a score nor an uploaded MSP
can verify a lab's ability to resolve positional or stereochemical isomers.
"""

from collections import Counter

LABEL = "Evidence tiers"
STANDARD = "Standard supported"
STRUCTURE = "Putative structure"
CLASS = "Putative class"
UNRESOLVED = "Unresolved"
UNKNOWN = "Unknown"
PRIORITIES = ("Candidate", "Experimental MS²", "Paired standard")


def priority(row):
    """Prefer a linked authentic standard, then eligible experimental spectra.

    Give no rank advantage to a contradictory standard, failed QC or an
    isotope child. Retain all of these hypotheses in the audit.
    """
    ev = row["evidence"]
    ms = ev["ms2"]
    if not (ms.get("verified") and ms.get("local") and ms["status"] == "support"):
        return 0
    if row["isotopeChild"] or any(v["status"] == "conflict" for v in ev.values()):
        return 0
    return 2 if ms.get("standardId") and ev["retention"].get("authentic") else 1


def order(rows):
    """Order by experimental priority before points, with stable tie breaks."""
    for row in rows:
        row["priority"] = PRIORITIES[priority(row)]
    rows.sort(
        key=lambda row: (
            -PRIORITIES.index(row["priority"]),
            -row["score"],
            abs(row["ppm"]),
            row["ref"],
            row["adduct"],
        )
    )


def check_rivals(rows, opts, blocked):
    """Compare within-tier scores and all passing spectral rivals before trimming."""
    lead = rows[0]
    if lead["priority"] == PRIORITIES[0]:
        return
    ms = lead["evidence"]["ms2"]
    # Population or database frequency cannot break a spectral tie. A measured
    # incompatible authentic RT can eliminate a competing standard.
    rivals = (
        row
        for row in rows[1:]
        if row["evidence"]["ms2"].get("verified")
        and row["evidence"]["retention"]["status"] != "conflict"
    )
    rival = max(rivals, default=None, key=lambda x: x["evidence"]["ms2"]["cosine"])
    if rival:
        gap = ms["cosine"] - rival["evidence"]["ms2"]["cosine"]
        lead.update(
            spectralGap=gap, spectralRival=rival["ref"], rivalAdduct=rival["adduct"]
        )
        rival["spectralRivalOfLeader"] = True
        if gap + 1e-12 < opts["minSpectralGap"] or gap <= 0:
            blocked.append(f"Unresolved experimental spectra (cosine lead {gap:+.3f})")


def path(lead):
    """Reject model-only assignments. A linked standard can stand on its own."""
    ev = lead["evidence"]
    if lead["priority"] == PRIORITIES[0]:
        return (
            "",
            "Need a conflict-free local experimental MS² match with adequate explained intensity",
        )
    if lead["priority"] == PRIORITIES[2]:
        return "Same-method standard RT + paired experimental MS²", ""
    if ev["retention"].get("authentic"):
        return "Experimental MS² + authentic RT", ""
    for key in ("isotope", "adduct"):
        if ev[key]["status"] == "support":
            return f"Experimental MS² + {key} evidence", ""
    if ev["mist"].get("separated") and ev["mist"]["status"] == "support":
        return "Experimental MS² + separated MIST", ""
    if ev["ms2query"]["points"] > 0:
        return "Experimental MS² + compatible MS2Query", ""
    return "", "Need authentic RT, ion evidence, separated MIST or compatible MS2Query"


def describe(feature, rows, lipid, quality, opts):
    """Keep chemistry, class prediction and analytical QC separate per feature."""
    info = dict(
        level=UNKNOWN,
        qc=quality["status"],
        blankRatio=quality.get("blankRatio"),
        qcRsd=quality.get("qcRsd"),
        qcDetection=quality.get("qcDetection"),
        qcTotal=quality.get("qcTotal"),
        neutralGroup=feature["key"],
    )
    if opts["sirius"] and isinstance(feature.get("canopus"), dict):
        info["predictedClass"] = feature["canopus"].get("family")
    # Predicted library hits require an observed diagnostic marker. Do not
    # silently choose between multiple passing classes or conflicting tools.
    classes = sorted(
        {h["family"] for h in lipid.get("hits", []) if h["passes"] and h["diagnostic"]}
    )
    if classes:
        info["lipidClasses"] = classes
    clean = quality["status"] != "conflict" and feature.get("status") not in {
        "Hold",
        "Exclude",
    }
    if rows:
        lead = rows[0]
        ev = lead["evidence"]
        clean = clean and not lead["isotopeChild"]
        # Formula support applies only when the supported compositions agree.
        formulas = {
            r["_record"]["formula"]
            for r in rows
            if r["evidence"]["isotope"]["status"] == "support"
            and r["evidence"]["adduct"]["status"] == "support"
            and r["evidence"]["formula"]["status"] == "support"
            and not r["isotopeChild"]
        }
        if clean and len(formulas) == 1:
            info["supportedFormula"] = next(iter(formulas))
        if lead["eligible"]:
            info["level"] = STANDARD if lead["priority"] == PRIORITIES[2] else STRUCTURE
        elif clean and (ev["ms2"].get("verified") or ev["retention"].get("authentic")):
            info["level"] = UNRESOLVED
        if ev["adduct"]["status"] == "support":
            info["partner"] = ev["adduct"].get("partner")
            info["partnerForm"] = ev["adduct"].get("form")
    if (
        clean
        and info["level"] == UNKNOWN
        and len(classes) == 1
        and lipid["passed"] <= len(lipid["hits"])
    ):
        info["level"] = CLASS
    return info


def summarize(report, claims, ions):
    """Link reciprocal adducts conservatively and freeze the run's actual policy."""
    leaders = {r["key"]: r for r in report["rows"] if r["eligible"]}
    for key, row in leaders.items():
        partner = claims[key].get("partner")
        other = leaders.get(partner)
        if (
            other
            and other["ref"] == row["ref"]
            and claims[partner].get("partner") == key
            and claims[key]["partnerForm"] == other["adduct"]
            and claims[partner]["partnerForm"] == row["adduct"]
        ):
            claims[key]["neutralGroup"] = min(key, partner)
    report["claims"] = claims
    counts = dict(Counter(x["level"] for x in claims.values()))
    report["levels"] = counts
    methods = report["methods"]
    methods["details"].extend(
        [
            f"Median biological area / median process blank ≥ {ions.blank:g} where quantifiable. "
            f"Positive areas in > {ions.min_detection:g}% of labelled pooled QCs when present. "
            "Zero blank medians were unavailable. Missing QC evidence earned no credit.",
            "The paired standard required the same explicit LC method, standard ID and full key in authentic RT and experimental MSP records. "
            "No automatic confirmation was inferred. Review standard traces and demonstrate separation of isomers.",
            "Putative lipid class required a passing predicted library match with an observed diagnostic marker and unambiguous reported class. CANOPUS predictions were retained separately. "
            "Formula support required agreeing isotope and adduct evidence. Reciprocal coeluting adducts with identical accepted full keys shared an audit group within polarity.",
            "Feature counts by evidence level include "
            + ", ".join(f"{k} ({v})" for k, v in sorted(counts.items()))
            + ".",
            "Method precedents include Heisel et al. (10.1007/s00204-023-03620-2), Ivanisevic et al. (10.18632/aging.100961) and Krupska et al. (10.1007/s12035-020-02208-6). METIR thresholds require local validation.",
        ]
    )
