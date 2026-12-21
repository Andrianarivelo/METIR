"""Transparent evidence requirements for putative annotations.

The ranking score resolves ordering. The rule below separately requires an
experimental anchor. These dependent spectrum scores have no joint null
distribution here, so neither the points nor the grade imply a probability.
"""

from collections import Counter

from . import evidence_tiers

SPECTRAL = ("ms2", "ms2query", "sirius", "mist")
SPECTRAL_CAP = 44
SIRIUS_LEADER = 0.65


def share_spectrum(evidence):
    """Allocate the shared cap proportionally, preserving negative penalties.

    Use integer hundredths and largest remainders so the displayed audit adds
    up to the exact budget even when all four channels agree.
    """
    raw = {
        k: round(evidence[k]["points"] * 100)
        for k in SPECTRAL
        if evidence[k]["points"] > 0
    }
    total = sum(raw.values())
    budget = SPECTRAL_CAP * 100
    if total <= budget:
        return
    split = {k: divmod(n * budget, total) for k, n in raw.items()}
    remainder = budget - sum(whole for whole, _ in split.values())
    extras = sorted(split, key=lambda k: (-split[k][1], k))[:remainder]
    for k, (whole, _) in split.items():
        check = evidence[k]
        check["uncapped"] = check["points"]
        check["points"] = (whole + (k in extras)) / 100
        check["detail"] += (
            f" Shared spectral cap {SPECTRAL_CAP} · {check['uncapped']:g} before scaling."
        )


def decision_path(lead, opts):
    """Return the experimental route or explain why the leader needs review.

    Complementary tools can reinforce an observation but they do not supply
    independent replicates. In particular a singleton is never called a
    successful discrimination between structures.
    """
    if opts.get("workflow") == "tiers":
        return evidence_tiers.path(lead)
    ev = lead["evidence"]
    verified = ev["ms2"].get("verified") and ev["ms2"]["status"] == "support"
    classic = opts.get("workflow") == "classic"
    if classic and not (verified and ev["ms2"].get("local")):
        return (
            "",
            "Classic requires a local reference match to measured MS² passing the cosine, count, coverage and combined score thresholds",
        )
    standard = (
        ev["retention"].get("authentic") and ev["retention"]["status"] == "support"
    )
    mist = ev["mist"]
    positive = mist.get("measured")
    passes = mist["status"] == "support"
    separates = passes and mist.get("separated")
    ion = next(
        (name for name in ("isotope", "adduct") if ev[name]["status"] == "support"), ""
    )
    sirius = (
        lead["basis"] == "Full key" and ev["sirius"].get("strength", 0) >= SIRIUS_LEADER
    )
    support = ion or ("leading SIRIUS full key" if sirius else "")
    if standard:
        corroboration = (
            "verified MS²"
            if verified
            else "separated MIST match"
            if separates
            else support
        )
        if corroboration:
            return f"Authentic RT + {corroboration}", ""
    if not verified:
        return "", "Need verified MS² or an authentic RT with corroborating evidence"
    # Exact MS2Query support already requires a full structure, matching
    # precursor and ion form. Analogs and unweighted scores cannot qualify.
    if ev["ms2query"]["points"] > 0:
        support = support or "compatible MS2Query match"
    if not positive:
        if support:
            return f"Verified MS² + {support} (no measured POS spectrum)", ""
        return (
            "",
            "Verified MS² needs ion or compatible MS2Query support"
            if classic
            else "Verified MS² without a measured positive spectrum needs ion, leading full-key SIRIUS or compatible MS2Query support",
        )
    if not passes:
        if mist.get("score") is None:
            return (
                "",
                "Measured POS spectrum lacks a usable MIST comparison. Check model coverage and fragments",
            )
        return (
            "",
            f"MIST requires cosine ≥ {opts['minMistScore']:g} and ≥ {opts['mistMinPeaks']} assigned fragments",
        )
    if separates:
        return "Verified MS² + separated MIST match", ""
    if mist.get("gap") is not None:
        return (
            "",
            f"MIST lead {mist['gap']:+.3f} below {opts['mistMargin']:g} against another connectivity",
        )
    if support:
        return f"Verified MS² + MIST without a competitor + {support}", ""
    return (
        "",
        "No scored MIST competitor. Need ion or compatible MS2Query support"
        if classic
        else "No scored MIST competitor. Need ion, leading full-key SIRIUS or compatible MS2Query support",
    )


def methods(report, library, ions):
    """Freeze the actual settings, model coverage and decision counts per run."""
    opts = report["settings"]
    leaders = [r for r in report["rows"] if r["rank"] == 1]
    paths = Counter(r["evidencePath"] for r in leaders if r["eligible"])
    models = report["models"]
    positive = report["mode"] == "POS"
    scope = report.get("screen")
    classic = opts.get("workflow") == "classic"
    tiered = opts.get("workflow") == "tiers"
    workflow = (
        evidence_tiers.LABEL
        if tiered
        else "Classic database workflow"
        if classic
        else "Combined evidence"
    )
    intro = ""
    if scope and not opts["reviewAll"]:
        intro = f"Matching was restricted to ASCA+ features at BH q ≤ {scope['alpha']:g} for {scope['term']}. "
    text = (
        intro
        + f"METIR Auto-match {report['version']} ({workflow}) ranked {report['mode']} structure and adduct candidates within ±{ions.ppm:g} ppm. "
        f"Correlated spectral contributions were scaled proportionally to a maximum of {SPECTRAL_CAP} points. "
        f"Good denoted a putative annotation with a score ≥ {opts['minScore']:g}/100, a lead ≥ {opts['margin']:g} points when {'same-tier ' if tiered else ''}alternatives existed, "
        "a plausible formula and no conflicting evidence or unresolved stereoisomers. "
    )
    if tiered:
        text += (
            "We ranked conflict-free paired standards before experimental MS² matches, then other candidates, sorting within each tier by points. "
            f"Good required a local experimental MS² match (cosine ≥ {library.min_cosine:g}, ≥ {library.min_fragments} paired fragments, "
            f"≥ {opts['minExplained']:.1%} of query product-ion intensity) and a positive cosine lead ≥ {opts['minSpectralGap']:g} over any verified rival compatible with authentic RT. "
            f"Corroboration required authentic RT (±{library.rt_tol:g} min), isotope or adduct support, separated MIST or compatible MS2Query. "
        )
    elif classic:
        text += (
            "Each Good annotation required local comparison of measured fragments to an ion-compatible library reference "
            f"(cosine ≥ {library.min_cosine:g}, ≥ {library.min_fragments} matched fragments, coverage ≥ {opts['minLipidCoverage']:g}, "
            f"combined similarity ≥ {opts['minLipidScore']:g}). "
            f"Corroboration used an authentic same-method standard (±{library.rt_tol:g} min) where available. "
        )
    else:
        text += (
            f"We required a corroborated authentic retention time (±{library.rt_tol:g} min) or a corroborated library match "
            f"(cosine ≥ {library.min_cosine:g}, ≥ {library.min_fragments} matched fragments). "
        )
    if positive and not tiered:
        text += (
            f"For measured positive spectra without an authentic RT match the library route required MIST cosine ≥ {opts['minMistScore']:g} "
            f"with ≥ {opts['mistMinPeaks']} assigned fragments and a lead ≥ {opts['mistMargin']:g} "
            "over the best other scored connectivity for that formula and adduct when available. "
        )
    text += (
        (
            "Without a scored competitor or an authentic RT match, library hits needed additional ion or structure evidence. "
            if not tiered
            else ""
        )
        + "Grades were independent of feature-test q values and did not estimate identification probabilities or false discovery rates."
    )
    # Keep the manuscript paragraph short. Export the exact fallback rules,
    # exclusions and tuning parameters alongside it for reproducibility.
    qc = "were both required" if opts["requireQC"] else "were checked when available"
    details = [
        f"Sample-to-blank ratio ≥ {ions.blank:g} and pooled QC RSD ≤ {ions.rsd:g}% {qc}. Held, excluded and suspected isotope-child features were ineligible.",
        f"Local library comparisons used ±{library.fragment_da:g} Da. An authentic RT required verified MS², "
        + ("a separated MIST match, " if positive else "")
        + "isotope or adduct support, or a leading full-key SIRIUS result.",
        "With no scored competitor or no measured positive spectrum, verified MS² required isotope or adduct support, a leading full-key SIRIUS result or a compatible MS2Query hit.",
    ]
    if tiered:
        details[1:] = [
            f"One-to-one product matching within ±{library.fragment_da:g} Da. Predicted references and reported scores could not qualify. "
            "MS2Query, MIST and SIRIUS can use the same spectrum, so support from these tools is dependent.",
        ]
    elif classic:
        details[1:] = [
            f"Product ions were paired one-to-one within ±{library.fragment_da:g} Da. Imported hit tables and SIRIUS ranks did not count.",
            "Without an authentic RT match or a separated positive MIST result, compatible MS2Query, isotope or adduct support was required. A failed MIST comparison on measured positive ions blocked the route without a standard.",
        ]
    atlas = report["sources"].get("msdial_" + report["mode"].lower())
    if classic or atlas:
        details.append(
            "METIR combined similarity used (3 × weighted cosine + 2 × reverse cosine + fraction of prepared reference peaks matched) / 6. "
            "Each peak weight was √(intensity × m/z). Reverse cosine omitted unmatched query peaks."
        )
    if atlas:
        details.append(
            f"MS-DIAL lipid leads were screened separately (combined ≥ {opts['minLipidScore']:g}, coverage ≥ {opts['minLipidCoverage']:g}, class marker where implemented). In silico spectra could not establish exact structures or earn points. "
            f"{sum(bool(x['passed']) for x in report['lipids'].values())} features passed among {len(report['lipids'])} with compatible atlas entries."
        )
    details.append(
        "Active local indexes and record counts include "
        + ", ".join(
            f"{k.upper()} ({v.get('count', v.get('structures', 0)):,})"
            for k, v in report["sources"].items()
        )
        + "."
        if report["sources"]
        else "No database index was active."
    )
    if positive:
        details.append(
            f"MIST used the {opts['mistInstrument']} profile and ±{opts['mistFragmentPpm']:g} ppm for fragments. "
            f"The maximum before spectral scaling was {opts['mistWeight']:g} points. "
            + (
                f"A separated MIST result required cosine ≥ {opts['minMistScore']:g}, ≥ {opts['mistMinPeaks']} assigned fragments and lead ≥ {opts['mistMargin']:g} over a scored competitor."
                if tiered
                else "A missing MIST result blocked the library route for measured positive spectra."
            )
        )
    if opts["ms2query"] and opts["ms2queryWeight"] > 0:
        details.append(
            f"MS2Query support required a compatible full InChIKey, precursor and ion form and score ≥ {opts['minQueryScore']:g} "
            f"among the first {opts['ms2queryTopK']} neighbors (maximum {opts['ms2queryWeight']:g} points before scaling)."
        )
    coverage = []
    for key, label in (("mist", "MIST"), ("ms2query", "MS2Query")):
        stats = models.get(key, {}).get("stats")
        if stats:
            coverage.append(
                f"{label} {stats['version']} returned results for {stats['matched']}/{stats['requested']} submitted ions."
            )
        else:
            coverage.append(f"{label} returned no model results in this run.")
    coverage.append(
        f"{sum(paths.values())} of {report['scanned']} screened features qualified as Good."
    )
    return dict(
        text=text, details=details, coverage=" ".join(coverage), paths=dict(paths)
    )
