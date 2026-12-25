"""Rank structure hypotheses from related observations and keep an audit trail.

The point scale is a transparent review policy. A perfect score is neither a
posterior probability nor a claim of confirmed identity. The caller decides
whether to apply eligible pins and always retains the original feature key.
"""

from bisect import bisect_left, bisect_right
from collections import Counter
from contextlib import nullcontext
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
import json
import math

import numpy as np
from rdkit import Chem

from . import bundled, chem, gnps, hmdb, match_screen, reference, rodent
from .ion_evidence import IonEvidence
from . import evidence_tiers, extended, lipidmaps, match_batches, metlin, msdial, open_world
from . import pin_policy
from .match_library import MatchLibrary, _identity
from .model_evidence import Models
from .match_policy import decision_path, methods, share_spectrum

VERSION = "2.3"
WEIGHTS = dict(
    mass=22,
    formula=6,
    isotope=10,
    adduct=8,
    quality=4,
    sirius=14,
    ms2=40,
    ms2query=24,
    mist=24,
    retention=25,
    biology=2,
    human=4,
    rodent=6,
)
PENALTIES = dict(
    formula=18, isotope=12, adduct=6, quality=12, sirius=8, ms2=15, retention=18
)
LIMITS = dict(
    minScore=(75, 50, 100),
    margin=(10, 1, 50),
    alpha=(0.05, 1e-10, 1),
    nearPercent=(20, 0, 100),
    hmdbWeight=(4, 0, 10),
    rodentWeight=(6, 0, 10),
    ms2queryWeight=(24, 0, 35),
    minQueryScore=(0.7, 0, 1),
    minLipidScore=(0.70, 0, 1),
    minLipidCoverage=(0.30, 0, 1),
    mistWeight=(WEIGHTS["mist"], 1, 35),
    minMistScore=(0.8, 0, 1),
    mistMargin=(0.05, 0.001, 1),
    mistFragmentPpm=(20, 0.1, 100),
    minConfidence=(open_world.GOOD, 0.5, 0.99),
)
WORKFLOWS = ("combined", "classic", "tiers", "odds")
TEXT_INPUTS = ("msp", "mgf", "standards")
OPTIONAL = (
    "isotope",
    "adduct",
    "sirius",
    "ms2",
    "ms2query",
    "retention",
    "biology",
)
ELEMENTS = ("C", "H", "N", "O", "P", "S")


def _options(settings):
    """Validate decision thresholds and keep only reproducible settings."""
    opts = dict(settings)
    odds = opts.get("workflow") == "odds"
    # Connectivity is all that this workflow claims. Unless the user objects,
    # stereoisomers share one planar name instead of losing the annotation.
    policy = opts.setdefault("pinPolicy", "shared" if odds else "strong")
    if policy not in pin_policy.MODES:
        raise ValueError("Choose Strong only, MS² supported or Ambiguous review.")
    if opts.setdefault("workflow", "combined") not in WORKFLOWS:
        raise ValueError(
            "Choose Combined evidence, Classic database workflow, Evidence tiers or Open-world odds."
        )
    if opts["workflow"] == "tiers":
        for key, default in (("minExplained", 0.50), ("minSpectralGap", 0.05)):
            value = float(opts.get(key, default))
            if not 0 <= value <= 1:
                raise ValueError(f"{key} must be between 0 and 1.")
            opts[key] = value
        opts.update(ms2=True, retention=True, preview=False)
    # Migrate the old opt-out and its default weight on the next run only.
    # Preserve custom nonzero weights and all existing historical reports.
    if "mistMargin" not in opts and opts.get("mistWeight") in (0, 8):
        opts.pop("mistWeight")
    opts["mist"] = True
    if not odds:
        # A value typed for the odds must not stop another workflow.
        opts.pop("minConfidence", None)
    for name, (default, lo, hi) in LIMITS.items():
        value = float(opts.get(name, default))
        if not lo <= value <= hi:
            raise ValueError(f"{name} must be between {lo:g} and {hi:g}.")
        opts[name] = value
    if not odds:
        del opts["minConfidence"]
    for name in (
        *OPTIONAL,
        "gnps",
        "hmdb",
        "hmdb_ms",
        "lipidmaps",
        "metlin",
        "msdial",
        "rodents",
        "chebi",
        "autoPin",
        "preview",
        "requireQC",
    ):
        value = opts.setdefault(name, name != "requireQC")
        if type(value) is not bool:
            raise ValueError(f"Check the {name} switch.")
    if opts["workflow"] == "classic":
        # Recompute spectral evidence locally. Neither SIRIUS rankings nor
        # imported scores can substitute for the measured reference check.
        opts.update(ms2=True, ms2query=True, sirius=False)
        if not opts["ms2queryWeight"]:
            opts["ms2queryWeight"] = WEIGHTS["ms2query"]
    if odds:
        # One spectrum, one judge. The other models would only repeat it.
        opts.update(ms2=True, ms2query=False, mist=False, preview=False)
        if type(opts.setdefault("extended", True)) is not bool:
            raise ValueError("Check the extended switch.")
    else:
        # The point scores were set for the GNPS library alone.
        opts.pop("extended", None)
    if type(opts.setdefault("reviewAll", False)) is not bool:
        raise ValueError("Check the review scope.")
    if opts["reviewAll"]:
        opts.update(autoPin=False, preview=False)
    count = opts.setdefault("ms2queryTopK", 3)
    if type(count) is not int or not 1 <= count <= 10:
        raise ValueError("Choose 1 to 10 MS2Query neighbors.")
    peaks = opts.setdefault("mistMinPeaks", 3)
    if type(peaks) is not int or not 1 <= peaks <= 10:
        raise ValueError("Choose 1 to 10 assigned MIST fragments.")
    if opts.setdefault("mistInstrument", "Unknown") not in (
        "Unknown",
        "Orbitrap",
        "QTOF",
    ):
        raise ValueError("Choose the MIST instrument profile.")
    if not opts["ms2"]:
        opts.pop("msp", None)
    if not (opts["biology"] or opts["retention"]):
        opts.pop("standards", None)
    if "adducts" in opts and not (
        isinstance(opts["adducts"], list) and opts["adducts"]
    ):
        raise ValueError("Select at least one ion form.")
    return opts


def _sirius(feature):
    """Only add a new structure when SMILES and identifiers are consistent."""
    for hit in feature.get("candidates", []):
        if hit.get("warning") or not hit.get("smiles"):
            continue
        row = dict(hit)
        if len(row.get("inchikey") or "") == 14:
            row.pop("inchikey")
        try:
            _, record = _identity(row, "SIRIUS")
        except ValueError:
            continue
        if record:
            yield record


def _agreement(feature, record, form):
    """Score one best agreement. Correlated hits cannot vote repeatedly."""
    key = record["key"]
    best = 0
    detail = (
        "No SIRIUS result linked to this feature. "
        "Open SIRIUS to link measured MS² and run the analysis."
    )
    basis = "Mass"
    for i, hit in enumerate(feature.get("candidates", [])):
        observed = str(hit.get("inchikey") or "").upper()
        adduct = (hit.get("adduct") or "").replace(" ", "")
        if hit.get("warning") or (adduct and adduct != form):
            continue
        if observed == key:
            leading = (
                i == 0
                and feature.get("ranking") not in {"Tied leaders", "Unresolved order"}
                and hit.get("rank") in (None, 1)
            )
            conf = hit.get("confidence")
            bonus = conf if type(conf) in (float, int) and 0 <= conf <= 1 else 0
            strength = (0.65 + 0.35 * bonus) if leading else 0.38
            kind = "Full key"
            note = (
                "First" if leading else "Alternative"
            ) + " SIRIUS structure agrees on the full InChIKey."
            if bonus:
                note += f" Reported confidence {bonus:.3f}."
        elif observed[:14] == key[:14]:
            strength, kind, note = (
                0.22,
                "Connectivity",
                "Only connectivity agrees. Stereochemistry is unresolved.",
            )
        elif hit.get("formula") and hit["formula"] == record["formula"]:
            strength, kind, note = (
                0.12,
                "Formula",
                "SIRIUS formula agrees. Isomers remain possible.",
            )
        else:
            continue
        if strength > best:
            best, basis, detail = strength, kind, note
    if not best and feature.get("candidates"):
        detail = "No compatible, independently checkable SIRIUS agreement."
    # A local tree formula supports a composition, never a particular isomer.
    # Assign at most one SIRIUS contribution even when structures also agree.
    formula = feature.get("siriusFormula") or {}
    if formula.get("formula") and not best:
        detail = "The SIRIUS formula or ion form differs from this candidate."
        adduct = str(formula.get("adduct") or "").replace(" ", "")
        if formula["formula"] == record["formula"] and (not adduct or adduct == form):
            best, basis = 0.12, "Formula"
            detail = "SIRIUS formula agrees. Isomers remain possible."
    if feature.get("canopus", {}):
        detail += " CANOPUS classes do not identify structures."
    return dict(
        status="support"
        if best
        else "neutral"
        if feature.get("candidates") or formula.get("formula")
        else "missing",
        strength=best,
        detail=detail,
        basis=basis,
    )


def _mass_windows(active, mode, forms):
    """Skip empty SQL ranges and share the same records across overlapping windows.

    The compact sorted mass list and row cache belong to this read transaction.
    Endpoints are actual stored doubles, so closed ppm intervals and ordering
    are identical to the direct SQL lookup even on a boundary.
    """
    lookups = {}

    def register(key, db, sql, params, fetch, *args):
        masses = [row[0] for row in db.execute(sql, params)]
        # Ignore nulls in third-party imports just as SQL BETWEEN does.
        masses = [m for m in masses if m is not None]

        @lru_cache(maxsize=256)
        def load(i, j):
            return fetch(db, masses[i], masses[j - 1], *args)

        def window(lo, hi):
            i = bisect_left(masses, lo)
            j = bisect_right(masses, hi, i)
            return load(i, j) if j > i else ()

        lookups[key] = window

    for kind, table, fetch in (
        ("hmdb", "metabolites", hmdb.matches),
        ("lipidmaps", "lipids", lipidmaps.matches),
    ):
        if kind in active:
            register(
                kind,
                active[kind][0],
                f"SELECT DISTINCT mass FROM {table} ORDER BY mass",
                (),
                fetch,
            )
    if "gnps" in active:
        for form in forms:
            register(
                ("gnps", form),
                active["gnps"][0],
                "SELECT DISTINCT mass FROM spectra WHERE mode=? AND adduct=? ORDER BY mass",
                (mode, form),
                gnps.matches,
                mode,
                form,
            )
    if "extended" in active:
        register(
            "extended",
            active["extended"][0],
            "SELECT DISTINCT mass FROM structures WHERE mode=? ORDER BY mass",
            (mode,),
            lambda *args: tuple(extended.matches(*args)),
            mode,
        )
    return lookups


def _records(feature, forms, ppm, library, index, dbs, opts, models=None, windows=None):
    """Merge a structure per ion form, retaining every database attribution."""
    mz = feature["mz"]
    extra = library.suggest(feature)
    if opts["sirius"]:
        extra.extend(_sirius(feature))
    records, masses = index
    predicted = models.records.get(feature["key"], {}) if models else {}
    for form, shift in forms.items():
        multiplier = 2 if form.startswith("[2M") else 1
        lo = (mz / (1 + ppm / 1e6) - shift) / multiplier
        hi = (mz / (1 - ppm / 1e6) - shift) / multiplier
        window = []
        if opts["chebi"]:
            window.extend(records[bisect_left(masses, lo) : bisect_right(masses, hi)])
        if "hmdb" in dbs:
            window.extend(
                windows["hmdb"](lo, hi)
                if windows
                else hmdb.matches(dbs["hmdb"][0], lo, hi)
            )
        if "lipidmaps" in dbs:
            window.extend(
                windows["lipidmaps"](lo, hi)
                if windows
                else lipidmaps.matches(dbs["lipidmaps"][0], lo, hi)
            )
        if "metlin" in dbs:
            window.extend(
                metlin.matches(dbs["metlin"][0], lo, hi, feature["mode"], form)
            )
        if "gnps" in dbs:
            window.extend(
                windows["gnps", form](lo, hi)
                if windows
                else gnps.matches(dbs["gnps"][0], lo, hi, feature["mode"], form)
            )
        if "extended" in dbs:
            window.extend(
                windows["extended"](lo, hi)
                if windows
                else extended.matches(dbs["extended"][0], lo, hi, feature["mode"])
            )
        window.extend(x for x in extra if lo <= x["mass"] <= hi)
        window.extend(
            x for (_, f), x in predicted.items() if f == form and lo <= x["mass"] <= hi
        )
        merged = {}
        for rec in window:
            key = rec["key"]
            source = rec.get("source", "ChEBI")
            row = merged.get(key)
            if row is None:
                row = merged[key] = dict(rec, source=source, sources={})
            row["sources"].setdefault(source, rec["id"])
            if source in ("LIPID MAPS", "METLIN") and rec.get("name"):
                row["aliases"] = list(
                    dict.fromkeys(
                        [*row.get("aliases", []), rec["name"], *rec.get("aliases", [])]
                    )
                )
            # A direct HMDB hit can precede a GNPS record with the same full
            # key. Keep its class too, without mutating cached library rows
            # or counting the class as additional identification evidence.
            if rec.get("parents") and row.get("parents") != rec["parents"]:
                row["parents"] = list(
                    dict.fromkeys([*row.get("parents", []), *rec["parents"]])
                )
            if source == "ChEBI" and opts["hmdb"]:
                # The same neutral full key can have multiple ChEBI IDs. Union
                # their links, then apply at most one human evidence bonus.
                row["hmdb"] = sorted(
                    set(row.get("hmdb", ())).union(hmdb.crossrefs(rec["id"]))
                )
            if source == "HMDB":
                row["hmdb"] = sorted(set(row.get("hmdb", [])) | {rec["id"]})
                row.update(
                    locations=sorted(
                        set(row.get("locations", [])) | set(rec.get("locations", []))
                    ),
                    occurrence=rec.get("evidence", ""),
                )
            if not row.get("smiles") and rec.get("smiles"):
                row["smiles"] = rec["smiles"]
        for row in merged.values():
            theory = row["mass"] * multiplier + shift
            yield row, form, theory, (mz - theory) * 1e6 / theory


def _context(record, opts):
    """Bound each database bonus. Repeated accessions cannot stack votes."""
    missing = dict(status="missing", detail="No linked record.")
    disabled = dict(status="disabled", detail="Off in Settings.")
    human = missing if opts["hmdb"] else disabled
    animal = missing if opts["rodents"] else disabled
    if opts["hmdb"] and record.get("hmdb"):
        locations = record.get("locations", [])
        verified = "HMDB" in record["sources"]
        fraction = 1 if locations else 0.75 if verified else 0.5
        why = "full structure key" if verified else "ChEBI cross-reference only"
        detail = "HMDB · " + why + "."
        if record.get("occurrence"):
            detail += " Status: " + record["occurrence"] + "."
        if locations:
            detail += " Human specimens: " + ", ".join(locations[:10]) + "."
        human = dict(
            status="support",
            strength=fraction,
            detail=detail
            + " Human context only. No inference of occurrence in this study.",
        )
    if opts["rodents"]:
        found = record.get("rodent", [])
        if found:
            species = str(opts.get("species", "")).lower()
            matrix = str(opts.get("matrix", "")).strip().lower()

            def credit(hit):
                """Use only the strongest single prior, favoring a direct key on ties."""
                same = hit["species"].lower() == species
                exact = same and hit["matrix"].lower() in (
                    matrix,
                    matrix.removeprefix(species + " "),
                )
                weight = 1 if exact else 0.75 if same else 0.5
                direct = hit["mapping"] == "reported_key"
                return weight if direct else weight * 0.5, direct

            best = max(found, key=credit)
            proxy = best["mapping"] != "reported_key"
            animal = dict(
                status="support",
                strength=credit(best)[0],
                detail=f"{best['species'].capitalize()} {best['matrix']} · {best['source']} {best['accession']}. {best['basis']} "
                + ("Indirect match earns half credit. " if proxy else "")
                + "Only one rodent bonus is counted.",
            )
    return human, animal


def _score(
    feature, record, form, theory, ppm, ions, library, opts, compositions, models
):
    """Credit measured evidence only once. Blanks and failures remain explicit."""
    # Isomers share the same exact elemental/isotopic evidence. Structure,
    # spectral and standard evidence still have to be evaluated individually.
    composition = record["formula"], form, record["mass"]
    if composition not in compositions:
        compositions[composition] = ions.evaluate(feature, *composition)
    observations = compositions[composition].copy()
    child = observations.pop("isotopeChild")
    observations.update(library.evaluate(feature, record, form))
    observations.update(models.evaluate(feature, record, form))
    observations["mass"] = dict(
        status="support",
        strength=max(0, 1 - 0.4 * abs(ppm) / ions.ppm),
        detail=f"{form} · expected m/z {theory:.6f} · {ppm:+.2f} ppm (±{ions.ppm:g}).",
    )
    if opts["sirius"]:
        observations["sirius"] = _agreement(feature, record, form)
    observations["human"], observations["rodent"] = _context(record, opts)
    evidence = {}
    for name, weight in WEIGHTS.items():
        if name == "human":
            weight = opts["hmdbWeight"]
        elif name == "rodent":
            weight = opts["rodentWeight"]
        elif name in ("ms2query", "mist"):
            weight = opts[name + "Weight"]
        section = observations.get(name)
        if (name in OPTIONAL or name == "mist") and not opts[name]:
            section = dict(status="disabled", detail="Off in Settings.")
        points = (
            weight * section.get("strength", 0) if section["status"] == "support" else 0
        )
        if section["status"] == "conflict":
            points = -PENALTIES.get(name, 0)
        evidence[name] = dict(section, points=round(points, 2))
    # A user table can also cite HMDB. Prevent an identical source receiving
    # a second biological vote when it already supported this full key.
    if evidence["human"]["points"] and "hmdb" in evidence["biology"]["detail"].lower():
        evidence["biology"]["points"] = 0
        evidence["biology"]["detail"] += " HMDB already counted."
    # One spectrum can fuel four searches. Never let processing order
    # determine which model receives credit.
    csi = evidence["sirius"]
    share_spectrum(evidence)
    score = round(max(0, min(100, sum(s["points"] for s in evidence.values()))), 1)
    return dict(
        key=feature["key"],
        ref=record["key"],
        adduct=form,
        mz=feature["mz"],
        theory=theory,
        ppm=round(ppm, 5),
        basis=csi.get("basis", "Mass"),
        score=score,
        isotopeChild=child,
        evidence=evidence,
        sources=record["sources"],
    )


@lru_cache(maxsize=1)
def _descriptions():
    """Only attach study guidance for exact full keys in the curated panel."""
    return {entry["inchikey"]: entry for entry in chem.references().values()}


def _describe(record):
    # Store descriptions once per structure, even for thousands of repeated ions.
    entry = _descriptions().get(record["key"], {})
    families = list(record.get("parents", []))
    if entry.get("family") and entry["family"] not in families:
        families.append(entry["family"])
    return {
        "families": families,
        "aliases": record.get("aliases", [])[:5],
        "roles": record.get("roles", [])[:5],
        "context": entry.get("context", ""),
    }


def _save_reference(refs, rec):
    """Keep structure details only for the rows that reach the review."""
    key = rec["key"]
    if key not in refs:
        refs[key] = {
            k: v
            for k, v in rec.items()
            if k
            in (
                "key",
                "id",
                "source",
                "name",
                "formula",
                "mass",
                "smiles",
                "hmdb",
                "rodent",
                "kegg",
                "locations",
                "occurrence",
            )
        }
        refs[key].update(_describe(rec))
    else:
        # Some structure metadata is available for just one
        # adduct. A later exact-key hit can fill in those gaps.
        ref = refs[key]
        if not ref.get("smiles") and rec.get("smiles"):
            ref["smiles"] = rec["smiles"]
        for family in rec.get("parents", []):
            if family not in ref["families"]:
                ref["families"].append(family)


def _decide(feature, ranked, opts):
    """A distinct, supported winner is required even if several scores are high."""
    lead = ranked[0]
    ev = lead["evidence"]
    same_tier = len(ranked) > 1 and lead.get("priority") == ranked[1].get("priority")
    gap = round(lead["score"] - ranked[1]["score"], 1) if same_tier else None
    ambiguity = []
    if opts["workflow"] == "tiers":
        evidence_tiers.check_rivals(ranked, opts, ambiguity)
    close_spectra = bool(ambiguity)
    blocked = []
    if feature.get("status") in {"Exclude", "Hold"}:
        blocked.append("Feature held or excluded")
    if lead["isotopeChild"]:
        blocked.append("Possible isotope of another ion")
    failed = [k for k, v in ev.items() if v["status"] == "conflict"]
    if failed:
        blocked.append("Conflict in " + ", ".join(failed))
    close_points = gap is not None and gap < opts["margin"]
    if close_points:
        ambiguity.append(f"Lead {gap:g} below margin {opts['margin']:g}")
    stereo = any(
        other["ref"] != lead["ref"] and other["ref"][:14] == lead["ref"][:14]
        for other in ranked[1:]
    )
    if stereo:
        ambiguity.append("Unresolved structures share connectivity")
    preview = not blocked and not ambiguity and ev["formula"]["status"] == "support"
    if opts["workflow"] == "tiers":
        preview = False
    if opts["workflow"] == "classic":
        preview = preview and bool(ev["ms2"].get("verified") and ev["ms2"].get("local"))
    if ev["formula"]["status"] != "support":
        blocked.append("Formula needs review")
    if opts["requireQC"] and any(
        ev["quality"].get(k) is None for k in ("qcRsd", "blankRatio")
    ):
        blocked.append("Both blank and QC checks required")
    path, missing = decision_path(lead, opts)
    if missing:
        blocked.append(missing)
    lead["evidencePath"] = path
    if lead["score"] < opts["minScore"]:
        blocked.append(f"Score below {opts['minScore']:g}")
    # Additional names are allowed only if ambiguity alone prevented a pin.
    # The leader's eligibility, score, validation and evidence level stay frozen.
    if opts.get("pinPolicy", "strong") != "strong" and ambiguity and not blocked:
        pin_policy.label(
            ranked,
            opts,
            stereo=stereo,
            close_points=close_points,
            close_spectra=close_spectra,
        )
    blocked = ambiguity + blocked
    for i, row in enumerate(ranked):
        row.update(
            rank=i + 1,
            count=len(ranked),
            gap=gap,
            eligible=i == 0 and not blocked,
            preview=i == 0 and preview,
            reason=(
                "Lower ranked alternative"
                if i
                else ". ".join(blocked)
                if blocked
                else f"{path}. Putative annotation. Review before reporting."
            ),
        )
        # A weak or conflicting hypothesis stays poor even when a reviewer
        # chooses it manually. Biological occurrence alone cannot raise it.
        evidence = row["evidence"]
        spectral = evidence["ms2"]
        basis = []
        if spectral.get("verified"):
            basis.append(
                "Local MS² match" if spectral.get("local") else "Reported MS² match"
            )
        if (
            evidence["retention"].get("authentic")
            and evidence["retention"]["status"] == "support"
        ):
            basis.append("authentic RT")
        for field, title in (
            ("ms2query", "MS2Query"),
            ("mist", "MIST"),
            ("sirius", "SIRIUS"),
        ):
            if evidence[field]["points"] > 0:
                basis.append(title)
        row["annotationBasis"] = " + ".join(basis) or "Precursor candidate"
        corroborated = row["score"] >= 45 and any(
            evidence[k]["status"] == "support"
            for k in (
                "ms2",
                "ms2query",
                "mist",
                "retention",
                "sirius",
                "isotope",
                "adduct",
            )
        )
        conflict = corroborated and any(
            check["status"] == "conflict" for check in evidence.values()
        )
        row["confidence"] = (
            "Good"
            if row["eligible"]
            else "Average"
            if row["score"] >= 45
            and corroborated
            and not conflict
            and not row["isotopeChild"]
            else "Poor"
        )
        row["band"] = (
            "Strong"
            if row["eligible"]
            else "Review"
            if row["score"] >= 45
            else "Tentative"
        )


def match(project, mode, settings, progress=None, catalog=None):
    """One indexed pass. Keep all ion partners, even for an ASCA+ subset."""
    opts = _options(settings)
    if mode not in reference.ADDUCTS:
        raise ValueError("Choose POS or NEG.")
    screen = None
    if opts.get("term"):
        screen = match_screen.screen(
            project, mode, opts["term"], opts["alpha"], progress
        )
        # Keep the original multiplicity correction and passing set intact.
        # Decimal prevents rounding 0.05 * 1.2 just below an imported 0.06.
        upper = float(
            min(
                1,
                Decimal(str(opts["alpha"]))
                * (1 + Decimal(str(opts["nearPercent"])) / 100),
            )
        )
        screen["nearLimit"] = upper
        screen["nearKeys"] = [
            k
            for k, t in screen["tests"].items()
            if t["q"] is not None and opts["alpha"] < t["q"] <= upper
        ]
    start = 35 if screen else 3
    if progress:
        progress(start, "Preparing structure, ion and spectrum indexes")
    ions = IonEvidence(project, mode, opts)
    targets = (
        set(screen["keys"])
        if screen and not opts["reviewAll"]
        else set(
            project["features"]
            if opts["reviewAll"]
            else project.get("targets", project["features"])
        )
    )
    selected = [
        f for k, f in project["features"].items() if f["mode"] == mode and k in targets
    ]
    if not selected and not screen:
        raise ValueError("No features in this scope. Change the scope in Settings.")
    warnings = []
    # Keep only the relevant atlas open. A mass table alone cannot support
    # fragment matching and should not trigger a large atlas download.
    atlas = "msdial_" + mode.lower()
    scans = bool(opts.get("mgf") or any(f.get("fragment") for f in selected))
    sources_enabled = dict(opts, msdial_pos=False, msdial_neg=False)
    sources_enabled.setdefault("extended", False)
    sources_enabled[atlas] = opts["msdial"] and opts["ms2"] and scans
    sources_enabled["hmdb_ms"] = (
        opts["hmdb"] and opts["hmdb_ms"] and opts["ms2"] and scans
    )
    if selected and catalog and opts.get("autoDownload") is True:

        def loading(percent, message):
            if progress:
                progress(start + (78 - start) * percent / 100, message)

        # Older API callers did not opt into downloading these public files.
        downloads = dict(sources_enabled)
        for switch, kind in (("lipidmaps", "lipidmaps"), ("msdial", atlas)):
            downloads[kind] = downloads[kind] and settings.get(switch, False)
        warnings = catalog.ensure(downloads, loading)
        start = 78
    # Resolve supplied ChEBI standards only after repairing any missing files.
    library = MatchLibrary(project, mode, opts)
    models = Models(
        library,
        selected,
        mode,
        opts,
        bool(catalog and opts.get("runModels", True) is True),
        warnings,
    )
    if getattr(catalog, "root", None) is not None:
        from .model_cache import ModelCache

        models.cache = ModelCache(catalog.root.parent / "cache")

    def stage(lo, hi):
        """Allocate each local search a monotonic segment of the job bar."""

        def tick(percent, message):
            if progress:
                progress(lo + (hi - lo) * percent / 100, message)

        return tick

    if "ms2query" in models.ready:
        end = start + (94 - start) * 0.46
        models.query(ions.ppm, stage(start, end))
        start = end
    forms = {k: v for k, v in ions.forms.items() if k in library.selected}
    data, masses, _, release = (
        reference._index() if opts["chebi"] else ([], [], [], None)
    )
    use_rodents = opts["rodents"] and bundled.available("rodent.json.gz")
    if not opts.get("autoDownload") or not catalog:
        if opts["chebi"] and not data:
            warnings.append(
                "ChEBI data is missing. Enable automatic downloads in Settings to restore it."
            )
        if opts["rodents"] and not use_rodents:
            warnings.append(
                "Rodent data is missing. Enable automatic downloads in Settings to restore it."
            )
    rows, refs, unmatched = [], {}, []
    depth = match_batches.review_depth(len(selected))
    pairs, distinct, source_counts = 0, set(), Counter()
    hmdb_matched = 0
    lipids = {}
    with catalog.open(sources_enabled) if catalog else nullcontext({}) as active:
        library.attach_indexes(active)
        if "gnps" in active:
            library.add_gnps(active["gnps"][0])
            if len(selected) >= 500:
                library.index_gnps_keys()
        windows = _mass_windows(active, mode, forms) if len(selected) >= 500 else None

        def records(f):
            mz = f.get("mz")
            if type(mz) not in (float, int) or not math.isfinite(mz) or mz <= 0:
                return ()
            return _records(
                f,
                forms,
                ions.ppm,
                library,
                (data, masses),
                active,
                opts,
                models,
                windows,
            )

        tiered = opts["workflow"] == "tiers"
        claims = {}
        judge, scans = None, {}
        if opts["workflow"] == "odds":
            if progress:
                progress(start, "Preparing the reference spectra")
            dbs = [active[k][0] for k in ("gnps", "extended") if k in active]
            judge = open_world.Judge(mode, dbs, library.study_references())
            scans = library.query_spectra({f["key"] for f in selected})
            if judge.refs is not None and judge.refs.damaged:
                warnings.append(
                    f"Skipped {judge.refs.damaged:,} damaged reference spectra. Index the library again."
                )
        tick = stage(start, 98)
        silent = (lambda *_: None) if judge else tick
        stream = match_batches.candidates(selected, records, models, silent)
        if judge:
            stream = open_world.lookahead(stream, judge, scans, tick, len(selected))
        for feature, candidates in stream:
            if atlas in active:
                result = msdial.search(active[atlas][0], feature, library, opts)
                if result and result["tested"]:
                    lipids[feature["key"]] = result
            ranked = []
            compositions = {}
            reusable = {}
            # Only reuse a score for a series of isomers when no
            # structure-specific experimental data could distinguish them.
            shareable = not any(
                feature.get(k)
                for k in ("fragment", "spectra", "candidates", "siriusFormula")
            ) and not any(opts.get(k) for k in TEXT_INPUTS)
            if candidates:
                for rec, form, theory, ppm in candidates:
                    key = rec["key"]
                    if use_rodents:
                        found = rodent.lookup(key)
                        if found:
                            rec["rodent"] = found
                    token = None
                    if shareable and not rec.get("rodent"):
                        token = (
                            rec["formula"],
                            rec["mass"],
                            form,
                            bool(rec.get("hmdb")),
                            "HMDB" in rec["sources"],
                            rec.get("occurrence"),
                            tuple(rec.get("locations", ())),
                        )
                        if token in reusable:
                            ranked.append(
                                dict(
                                    reusable[token],
                                    ref=key,
                                    sources=rec["sources"],
                                    _record=rec,
                                )
                            )
                            continue
                    candidate = _score(
                        feature,
                        rec,
                        form,
                        theory,
                        ppm,
                        ions,
                        library,
                        opts,
                        compositions,
                        models,
                    )
                    candidate["_record"] = rec
                    if token is not None:
                        reusable[token] = candidate
                    ranked.append(candidate)
            if ranked:
                # Count a feature once, irrespective of how many adducts or
                # isomers matched. A ChEBI cross-reference alone is excluded.
                hmdb_matched += any("HMDB" in row["sources"] for row in ranked)
                if judge:
                    open_world.order(
                        judge, feature, ranked, scans.get(feature["key"])
                    )
                elif tiered:
                    evidence_tiers.order(ranked)
                else:
                    ranked.sort(
                        key=lambda r: (
                            -r["score"],
                            abs(r["ppm"]),
                            r["ref"],
                            r["adduct"],
                        )
                    )
                if judge:
                    open_world.decide(feature, ranked, opts)
                else:
                    _decide(feature, ranked, opts)
                if tiered:
                    claims[feature["key"]] = evidence_tiers.describe(
                        feature,
                        ranked,
                        lipids.get(feature["key"], {}),
                        ranked[0]["evidence"]["quality"],
                        opts,
                    )
                # Count the complete search before trimming review rows. Even
                # a discarded isomer can prevent an automatic assignment.
                pairs += len(ranked)
                distinct.update(row["ref"] for row in ranked)
                source_counts.update({k for row in ranked for k in row["sources"]})
                ranked = match_batches.shortlist(ranked, depth, feature)
                examples = {}
                for row in ranked:
                    _save_reference(refs, row.pop("_record"))
                    token = (row["theory"], row["adduct"], row["score"])
                    example = examples.setdefault(token, row["evidence"])
                    if example == row["evidence"]:
                        row["evidence"] = example
                rows.extend(ranked)
            else:
                unmatched.append(feature["key"])
                if tiered:
                    claims[feature["key"]] = evidence_tiers.describe(
                        feature,
                        [],
                        lipids.get(feature["key"], {}),
                        ions.quality(feature),
                        opts,
                    )
        sources = {k: info for k, (_, info) in active.items()}
    if opts["chebi"] and data:
        sources["chebi"] = dict(release=release, count=len(data))
    if use_rodents:
        sources["rodents"] = dict(
            studies=["MTBLS13869", "MTBLS12949", "ST001154"], structures=899
        )
    summary = library.summary()
    summary["files"] = {
        name: sha256(opts.pop(name).encode()).hexdigest()
        for name in TEXT_INPUTS
        if opts.get(name)
    }
    rows.sort(key=lambda r: (r["rank"], -r["score"], abs(r["ppm"])))
    # Index identical evidence only in large reports, after the final sort.
    # Leaders always carry their own evidence. References never form chains.
    if len(rows) > 2000:
        seen = {}
        for i, row in enumerate(rows):
            first = seen.setdefault(id(row["evidence"]), i)
            if first != i:
                row["evidenceOf"] = first
                del row["evidence"]
    if progress:
        progress(99, "Preparing decisions and evidence")
    report = dict(
        version=VERSION,
        ranking=dict(
            evaluated=pairs,
            retained=len(rows),
            depth=depth,
            distinct=len(distinct),
            sourceCounts=dict(source_counts),
            strong=sum(r["eligible"] for r in rows),
        ),
        mode=mode,
        settings=opts,
        screen=screen,
        release=release,
        sources=sources,
        models=models.summary,
        warnings=warnings,
        library=summary,
        lipids=lipids,
        matched=len(selected) - len(unmatched),
        hmdbMatched=hmdb_matched,
        scanned=len(selected),
        unmatched=unmatched,
        refs=refs,
        rows=rows,
    )
    if judge:
        open_world.summarize(report, judge)
        report["methods"] = open_world.methods(report, ions)
    else:
        report["methods"] = methods(report, library, ions)
    if tiered:
        evidence_tiers.summarize(report, claims, ions)
    pin_policy.describe(report)
    return report


def compact_evidence(report):
    """Pool repeated checks when per-isomer model scores differ in large reports.

    Leave the public Python match result and every rank-one row self-contained.
    For transport and desktop saves, only a fully equal check can share an
    entry. Preserve dictionary order and all floating-point values exactly.
    """
    rows = report["rows"]
    if "evidencePool" in report or sum("evidence" in r for r in rows) < 4000:
        return report
    indices, pool = {}, []
    for row in rows:
        if row["rank"] == 1 or "evidence" not in row:
            continue
        evidence = row.pop("evidence")
        codes = []
        for field in WEIGHTS:
            check = evidence[field]
            token = json.dumps(
                check, allow_nan=False, ensure_ascii=False, separators=(",", ":")
            )
            idx = indices.setdefault(token, len(pool))
            if idx == len(pool):
                pool.append(check)
            codes.append(idx)
        row["evidenceParts"] = codes
    report["evidencePool"] = pool
    report["evidenceOrder"] = list(WEIGHTS)
    return report


@lru_cache(maxsize=1)
def _mass_grid():
    """Cache heavy-atom compositions. Derive H directly for each queried mass."""
    table = Chem.GetPeriodicTable()
    unit = np.array([table.GetMostCommonIsotopeMass(k) for k in ELEMENTS])
    atoms = np.indices((60, 1, 11, 21, 4, 4), dtype=np.int16).reshape(6, -1).T
    atoms[:, 0] += 1
    return atoms, atoms @ unit, unit[1]


def predict(project, mode, settings, progress=None):
    """Enumerate limited neutral CHNOPS formulas on demand, never assign a name."""
    feature = project["features"].get(settings.get("key"))
    if not feature or feature["mode"] != mode or not (feature.get("mz") or 0) > 0:
        raise ValueError("Choose a measured feature with m/z.")
    ions = IonEvidence(project, mode, settings)
    atoms, heavy, h_mass = _mass_grid()
    mz = feature["mz"]
    out = []
    forms = settings.get("adducts", list(ions.forms))
    if not forms or not set(forms) <= ions.forms.keys():
        raise ValueError("Choose ion forms for this polarity.")
    for i, form in enumerate(forms):
        if progress:
            progress(5 + 90 * i / len(forms), f"Enumerating formulas for {form}")
        mult = 2 if form.startswith("[2M") else 1
        neutral = (mz - ions.forms[form]) / mult
        h = np.rint((neutral - heavy) / h_mass)
        delta = (heavy + h * h_mass - neutral) * mult
        mask = (
            (h >= 1)
            & (h <= 2 * atoms[:, 0] + atoms[:, 2] + atoms[:, 4] + 2)
            & (abs(delta) <= ions.ppm * mz / 1e6)
        )
        for j in np.flatnonzero(mask):
            counts = atoms[j].copy()
            counts[1] = int(h[j])
            formula = "".join(
                k + (str(n) if n > 1 else "") for k, n in zip(ELEMENTS, counts) if n
            )
            obs = ions.evaluate(feature, formula, form, heavy[j] + h[j] * h_mass)
            if obs["formula"]["status"] != "support":
                continue
            ppm = float(-1e6 * delta[j] / (mz + delta[j]))
            fit = obs["isotope"]
            out.append(
                dict(
                    formula=formula,
                    adduct=form,
                    ppm=ppm,
                    dbe=obs["formula"]["dbe"],
                    isotope=fit["status"],
                    detail=fit["detail"],
                    strength=fit["strength"],
                )
            )
    out.sort(key=lambda x: (x["isotope"] == "conflict", -x["strength"], abs(x["ppm"])))
    return dict(count=len(out), rows=out[:20])
