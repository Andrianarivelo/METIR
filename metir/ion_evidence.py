"""Observed ion relationships and analytical checks for a local Auto-match scan.

Work on the original ion table, even when only a retained subset is searched.
One instance represents one immutable snapshot and polarity. The responses are
diagnostic evidence for a candidate, never identifications or probabilities.
"""

import math
import re
from bisect import bisect_left, bisect_right
from collections import Counter
from functools import lru_cache
from itertools import combinations_with_replacement
from statistics import mean, median, stdev

import numpy as np
from rdkit import Chem
from scipy.stats import rankdata

from .reference import ADDUCTS

# These are conservative local screening choices, configurable in Search where
# noted. Agreement across injections requires enough nonzero biological pairs.
MIN_PAIRS = 6
MIN_SHAPE = 5
MAX_NEIGHBOURS = 256
RATIO_TOLERANCE = 0.30
RATIO_FLOOR = 0.005
MAX_RATIO_MAD = 0.30
ELEMENTS = frozenset("C H N O P S F Cl Br I Si".split())
TOKEN = re.compile(r"([A-Z][a-z]?)([1-9][0-9]{0,3})?")
ION_DELTA = {
    "[M+H]+": {"H": 1},
    "[M+Na]+": {"Na": 1},
    "[M+NH4]+": {"N": 1, "H": 4},
    "[M+K]+": {"K": 1},
    "[2M+H]+": {"H": 1},
    "[M-H]-": {"H": -1},
    "[M+Cl]-": {"Cl": 1},
    "[M+HCOO]-": {"H": 1, "C": 1, "O": 2},
    "[M+CH3COO]-": {"H": 3, "C": 2, "O": 2},
    "[2M-H]-": {"H": -1},
}
TABLE = Chem.GetPeriodicTable()


def _number(value):
    """Keep unknown measurements separate from real zero responses."""
    try:
        x = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return x if math.isfinite(x) and x >= 0 else None


def _section(status, detail, strength=0.0, **metrics):
    """Use a uniform, JSON-safe explanation format for the review pane."""
    return dict(status=status, strength=strength, detail=detail, **metrics)


@lru_cache(maxsize=4096)
def _composition(formula):
    """Accept only flat, unlabeled, neutral formulas within the supported set."""
    atoms = Counter()
    pos = 0
    for token in TOKEN.finditer(formula):
        if token.start() != pos or token[1] not in ELEMENTS:
            return None
        atoms[token[1]] += int(token[2] or 1)
        pos = token.end()
    return atoms if pos == len(formula) and atoms else None


def _formula(atoms, mass, ppm):
    """Screen closed-shell organic formulas using DBE and broad atom ratios.

    The H/C and heteroatom checks are heuristic, inspired by Kind & Fiehn
    (doi:10.1186/1471-2105-8-105). Unusual ratios alone cannot veto a
    candidate. P and S can have higher valences than basic DBE assumes.
    """
    if not atoms or not atoms["C"]:
        return _section("missing", "No supported neutral organic formula.")
    c, h = atoms["C"], atoms["H"]
    halogens = sum(atoms[x] for x in ("F", "Cl", "Br", "I"))
    dbe = 1 + c + atoms["Si"] + (atoms["N"] + atoms["P"] - h - halogens) / 2
    exact = sum(n * TABLE.GetMostCommonIsotopeMass(k) for k, n in atoms.items())
    metrics = dict(dbe=dbe, exactMass=exact)
    if dbe + atoms["P"] + 2 * atoms["S"] < 0:
        return _section(
            "conflict", f"DBE {dbe:g} exceeds the neutral valence limit.", **metrics
        )
    if mass and abs(mass - exact) > max(0.0001, ppm * exact / 1e6):
        return _section(
            "conflict",
            f"Formula mass {exact:.6f} Da disagrees with {mass:.6f} Da.",
            **metrics,
        )
    ratios = {"N": 4, "O": 3, "P": 2, "S": 3}
    unusual = not 0.1 <= h / c <= 6 or any(
        atoms[k] > limit * c for k, limit in ratios.items()
    )
    detail = f"Neutral DBE {dbe:g}, H/C {h / c:.2f}"
    if unusual or dbe < 0 or not dbe.is_integer():
        return _section(
            "neutral", detail + ". Check unusual element ratios or valence.", **metrics
        )
    return _section("support", detail + ". Element ratios plausible.", 1.0, **metrics)


@lru_cache(maxsize=32)
def _isotopes(element):
    """Return exact mass shifts and odds relative to the monoisotopic atom."""
    base = TABLE.GetMostCommonIsotope(element)
    mono = TABLE.GetMassForIsotope(element, base)
    abundance = TABLE.GetAbundanceForIsotope(element, base)
    return tuple(
        (
            k,
            TABLE.GetMassForIsotope(element, base + k) - mono,
            amount / abundance,
            f"{base + k}{element}",
        )
        for k in (1, 2)
        if (amount := TABLE.GetAbundanceForIsotope(element, base + k)) > 0
    )


def _shifts():
    """Mass shifts that can nominate an observed pair before any formula is chosen."""
    shifts = {1: set(), 2: set()}
    for element in ELEMENTS | {"K"}:
        for order, shift, _, _ in _isotopes(element):
            shifts[order].add(shift)
    shifts[2].update(a + b for a, b in combinations_with_replacement(shifts[1], 2))
    return shifts


SHIFTS = _shifts()


@lru_cache(maxsize=4096)
def _envelope(formula, adduct):
    """Calculate all +1 and +2 mass components relative to the intact ion.

    A +2 contribution can arise from one heavy atom or two independent +1
    substitutions. Compute their multinomial weights for the actual ion,
    including charge carriers and two copies of the molecule in dimers.
    """
    atoms = _composition(formula)
    if not atoms or adduct not in ION_DELTA:
        return ()
    counts = atoms.copy()
    if adduct.startswith("[2M"):
        counts.update(atoms)
    counts.update(ION_DELTA[adduct])
    if any(n < 0 for n in counts.values()):
        return ()
    lines, singles = [], []
    for key, n in counts.items():
        if not n:
            continue
        for order, shift, odds, label in _isotopes(key):
            lines.append((order, shift, n * odds, label))
            if order == 1:
                singles.append((n, shift, odds, label))
    for a, b in combinations_with_replacement(singles, 2):
        ways = math.comb(a[0], 2) if a == b else a[0] * b[0]
        if ways:
            lines.append((2, a[1] + b[1], ways * a[2] * b[2], a[3] + "+" + b[3]))
    return tuple(lines)


def _correlation(x, y):
    """Return a descriptive correlation, with no inference for constant data."""
    # Scaling protects the dot product from very large raw scan intensities.
    x, y = x / (x.max() or 1.0), y / (y.max() or 1.0)
    x, y = x - x.mean(), y - y.mean()
    scale = np.linalg.norm(x) * np.linalg.norm(y)
    return float(np.clip(x @ y / scale, -1, 1)) if scale > 0 else None


def _shape(a, b):
    """Compare chromatograms only on shared scans in the same injection.

    Native traces belong to each feature's strongest injection. Different
    apex files cannot be compared as if their intensities came from one run.
    """
    if not a.get("apex") or a["apex"] != b.get("apex"):
        return None
    traces = []
    for feature in (a, b):
        trace = feature.get("trace")
        if not trace or len(trace) < MIN_SHAPE:
            return None
        traces.append({t: y for t, y in trace if _number(y) is not None})
    times = sorted(traces[0].keys() & traces[1].keys())
    if len(times) < MIN_SHAPE:
        return None
    data = np.array([[trace[t] for t in times] for trace in traces], dtype=float)
    if any(i in (0, len(times) - 1) for i in data.argmax(axis=1)):
        return None
    return _correlation(*data)


def _roles(samples, settings):
    """Separate biological samples from blanks, reference QCs and dilutions."""
    qc = {
        "qc",
        "pooled qc",
        "quality control",
        str(settings.get("qcLabel") or "QC").strip().casefold(),
    }
    reference = str(settings.get("referenceLabel") or "pur").strip().casefold()
    samples_only, blanks, pooled = set(), set(), set()
    for key, row in samples.items():
        kind = str(row.get("sample_type") or "").strip().casefold()
        if kind in {
            "blank",
            "procedural blank",
            "method blank",
            "process blank",
            "extraction blank",
        }:
            blanks.add(key)
        elif kind in qc:
            dilution = str(row.get("dilution") or "").strip().casefold()
            factor = str(row.get("dilution_factor") or "").strip()
            if dilution == reference or (
                not dilution and (not factor or _number(factor) == 1)
            ):
                pooled.add(key)
        elif kind not in {"exclude", "standard", "solvent blank", "system suitability"}:
            samples_only.add(key)
    return samples_only, blanks, pooled


class IonEvidence:
    """Search indexed ion windows and reuse pair checks across isomer candidates."""

    def __init__(self, project, mode, settings):
        def threshold(name, default, low, high):
            value = _number(settings.get(name, default))
            if value is None or not low <= value <= high:
                raise ValueError(f"Choose {name} between {low:g} and {high:g}.")
            return value

        self.ppm = threshold("ppm", 5, 0.1, 50)
        self.rt = threshold("rtWindow", 0.08, 0, 10)
        self.minimum = threshold("minCorrelation", 0.8, 0, 1)
        self.tiers = settings.get("workflow") == "tiers"
        self.blank = (
            threshold("tierBlankRatio", 5, 0, 1e6)
            if self.tiers
            else threshold("minBlankRatio", 3, 0, 1e6)
        )
        self.min_detection = (
            threshold("minQcDetection", 75, 0, 99.99) if self.tiers else 0
        )
        self.rsd = threshold("maxQcRsd", 30, 0, 1e6)
        self.forms = dict(ADDUCTS[mode])
        self.use_adduct = settings.get("adduct", True)
        self.use_isotope = settings.get("isotope", True)
        sign = "+" if mode == "POS" else "-"
        self.forms[f"[2M{sign}H]{sign}"] = self.forms[f"[M{sign}H]{sign}"]
        processed = (project.get("processing") or {}).get(mode) or {}
        self.metrics = {str(r["id"]): r for r in processed.get("metrics", [])}
        samples = (project.get("samples") or {}).get(mode) or {}
        self.bio, self.blanks, self.qcs = _roles(
            samples, processed.get("settings") or {}
        )
        self.untyped = not samples
        self.ions = sorted(
            (
                f
                for f in project["features"].values()
                if f.get("mode", mode) == mode
                and f.get("status") != "Exclude"
                and _number(f.get("mz"))
                and _number(f.get("rt")) is not None
            ),
            key=lambda f: float(f["mz"]),
        )
        self.masses = [float(f["mz"]) for f in self.ions]
        self._quality_cache = {}
        self._pair_cache = {}
        self._satellites = {}

    def quality(self, feature):
        """Check background and precision before any spectral identification."""
        areas = feature.get("areas") or {}

        def measured(keys):
            return [x for k in keys if (x := _number(areas.get(k))) is not None]

        samples = measured(self.bio)
        blanks = measured(self.blanks)
        pooled = measured(self.qcs)
        metric = self.metrics.get(str(feature.get("id")), {})
        retained = metric.get("retained")
        qc = _number(metric.get("rsd"))
        source = "processed" if qc is not None else "raw"
        if qc is None and len(pooled) >= 2 and (qc_mean := mean(pooled)):
            qc = _number((stdev(pooled) / qc_mean) * 100)
        notes = []
        ratio = None
        failed = retained is False or feature.get("status") == "Exclude"
        if failed:
            notes.append("Excluded in preprocessing or review.")
        if samples and not any(samples):
            failed = True
            notes.append("No positive sample areas.")
        center = median if self.tiers else mean
        label = "Median" if self.tiers else "Mean"
        if samples and blanks and (denominator := center(blanks)) > 0:
            ratio = _number(center(samples) / denominator)
        if ratio is not None:
            notes.append(
                f"{label} sample/blank {ratio:.2f}× (minimum {self.blank:g}×)."
            )
            failed |= ratio < self.blank
        elif blanks and center(blanks) == 0:
            notes.append(f"Blank {label.lower()} zero. Ratio undefined.")
        else:
            notes.append("Sample/blank comparison unavailable.")
        if qc is not None:
            notes.append(f"Reference QC RSD {qc:.1f}% ({source}, limit {self.rsd:g}%).")
            failed |= qc > self.rsd
        else:
            notes.append("Reference QC RSD unavailable.")
        # Count missing as undetected in the denominator of labelled pooled QCs.
        # Do not infer detection from a CV computed on the surviving values.
        detection = None
        if self.tiers and self.qcs:
            detection = 100 * sum(v > 0 for v in pooled) / len(self.qcs)
            notes.append(
                f"Positive pooled QCs {detection:.1f}% (require > {self.min_detection:g}%)."
            )
            failed |= detection <= self.min_detection
        count = int(ratio is not None) + int(qc is not None)
        return _section(
            "conflict" if failed else "support" if count else "missing",
            " ".join(notes),
            0.0 if failed else count / 2,
            blankRatio=ratio,
            qcRsd=qc,
            nSamples=len(samples),
            nBlanks=len(blanks),
            nQC=len(pooled),
            **(
                {"qcDetection": detection, "qcTotal": len(self.qcs)}
                if self.tiers
                else {}
            ),
            retained=retained,
        )

    def _near(self, feature, mz, width):
        """Require observed coelution. Overcrowded mass windows are inconclusive."""
        rt = _number(feature.get("rt"))
        if rt is None or not math.isfinite(mz) or mz <= 0:
            return
        lo = bisect_left(self.masses, mz - width)
        hi = bisect_right(self.masses, mz + width)
        if hi - lo > MAX_NEIGHBOURS:
            return
        for i in range(lo, hi):
            other = self.ions[i]
            if (
                other["key"] != feature["key"]
                and abs(float(other["rt"]) - rt) <= self.rt
            ):
                yield other

    def _pair(self, a, b):
        """Assess association before comparing areas to an isotope prediction."""
        cache_key = (a["key"], b["key"])
        if cache_key in self._pair_cache:
            return self._pair_cache[cache_key]
        first, second = a.get("areas") or {}, b.get("areas") or {}
        pairs = [
            (x, y)
            for k, area in first.items()
            if (self.untyped or k in self.bio)
            and (x := _number(area))
            and (y := _number(second.get(k)))
        ]
        rho = None
        if len(pairs) >= MIN_PAIRS:
            x, y = rankdata(pairs, axis=0).T
            rho = _correlation(x, y)
        shape = _shape(a, b)
        ratios = [y / x for x, y in pairs if math.isfinite(y / x)]
        if not ratios and shape is not None:
            x, y = _number(first.get(a["apex"])), _number(second.get(a["apex"]))
            if x and y and math.isfinite(y / x):
                ratios = [y / x]
        ratio = _number(median(ratios)) if ratios else None
        spread = (
            _number(median(abs(r - ratio) for r in ratios) / ratio) if ratio else None
        )
        result = dict(
            partner=b["key"],
            n=len(pairs),
            rho=rho,
            shape=shape,
            dt=abs(float(a["rt"]) - float(b["rt"])),
            ratio=ratio,
            spread=spread,
        )
        if len(self._pair_cache) < 50000:
            self._pair_cache[cache_key] = result
        return result

    def _relationship(self, pair):
        """Use shape when observed directly, otherwise require area correlation."""
        if pair["shape"] is not None:
            if pair["shape"] >= self.minimum:
                return f"shape r = {pair['shape']:.2f}"
        elif pair["rho"] is not None and pair["rho"] >= self.minimum:
            return f"area ρ = {pair['rho']:.2f}, n = {pair['n']}"
        return ""

    def _adduct(self, feature, adduct, mass):
        """Look for another singly charged form of the same neutral mass."""
        if not mass or adduct not in self.forms:
            return _section("missing", "Unknown ion form or neutral mass.")
        hits = {}
        for label, shift in self.forms.items():
            if label == adduct:
                continue
            mz = (2 if label.startswith("[2M") else 1) * mass + shift
            for other in self._near(feature, mz, mz * self.ppm * 1e-6):
                pair = self._pair(feature, other)
                relation = self._relationship(pair)
                if not relation:
                    continue
                error = 1e6 * (float(other["mz"]) - mz) / mz
                key = pair["partner"]
                if key not in hits or abs(error) < abs(hits[key]["ppm"]):
                    hits[key] = dict(pair, form=label, ppm=error, relation=relation)
        if not hits:
            return _section(
                "missing", "No coeluting adduct with sufficient profile agreement."
            )
        best = min(hits.values(), key=lambda h: (abs(h["ppm"]), h["dt"]))
        return _section(
            "support",
            f"{best['form']} at {best['partner']}, ΔRT {best['dt']:.3f} min, {best['relation']}.",
            1.0,
            **best,
        )

    def _observed(self, feature):
        """Find coherent satellites in both directions, independently of candidates.

        For each nominal order retain the strongest stable, coeluting satellite.
        This prevents a different weak neighboring ion from being chosen to
        make each candidate fit. Lower-mass parents flag potential child ions.
        """
        key = feature["key"]
        if key in self._satellites:
            return self._satellites[key]
        mz = _number(feature.get("mz"))
        if not mz or _number(feature.get("rt")) is None:
            return {}, None
        peaks, parent = {}, None
        for order, shifts in SHIFTS.items():
            width = max(abs(s - order) for s in shifts) + (mz + order) * self.ppm / 1e6
            for direction in (1, -1):
                for other in self._near(feature, mz + direction * order, width):
                    a, b = (feature, other) if direction == 1 else (other, feature)
                    delta = float(b["mz"]) - float(a["mz"])
                    tol = self.ppm * float(b["mz"]) / 1e6
                    if not any(abs(delta - shift) <= tol for shift in shifts):
                        continue
                    pair = self._pair(a, b)
                    if pair["spread"] is None or pair["spread"] > MAX_RATIO_MAD:
                        continue
                    relation = self._relationship(pair)
                    if not relation:
                        continue
                    if direction == -1:
                        # A candidate-independent warning, never a definitive
                        # isotope assignment. M+2 can exceed M for polyhalogens.
                        bound = min(3.0, 0.03 + 0.0015 * mz) if order == 1 else 4.0
                        if RATIO_FLOOR <= pair["ratio"] <= bound and not parent:
                            parent = dict(order=order, key=a["key"], relation=relation)
                    elif order not in peaks or pair["ratio"] > peaks[order]["ratio"]:
                        peaks[order] = dict(
                            pair,
                            order=order,
                            delta=delta,
                            tolerance=tol,
                            relation=relation,
                        )
        self._satellites[key] = peaks, parent
        return peaks, parent

    @staticmethod
    def _isotope(lines, peaks, parent):
        """Score only measured peaks and veto strong contradictory patterns.

        Sum the predicted lines inside the observed ppm window. This supports
        sulfur and halogen satellites without treating every M+2 as two 13C
        atoms. A missing row is inconclusive after thresholding or deisotoping.
        """
        if parent:
            return _section(
                "conflict",
                f"Possible M+{parent['order']} of {parent['key']} ({parent['relation']}). Check the parent first.",
                parent=parent["key"],
            )
        if not lines:
            return _section(
                "missing", "No supported ion formula for the isotope calculation."
            )
        if not peaks:
            return _section(
                "missing", "No resolved M+1 or M+2 with a stable, correlated profile."
            )
        observations = []
        notes = []
        for order, peak in peaks.items():
            # Compare the same observed ion for every candidate on this feature.
            close = [
                (weight, label)
                for nominal, shift, weight, label in lines
                if nominal == order and abs(peak["delta"] - shift) <= peak["tolerance"]
            ]
            expected = sum(weight for weight, _ in close)
            label = max(close)[1] if close else "unpredicted"
            ratio = peak["ratio"]
            deviation = abs(ratio - expected) / max(
                RATIO_FLOOR, RATIO_TOLERANCE * expected
            )
            if deviation > 2:
                status = "conflict"
            elif expected >= RATIO_FLOOR and ratio >= RATIO_FLOOR and deviation <= 1:
                status = "support"
            else:
                status = "neutral"
            observations.append(
                dict(peak, expected=expected, label=label, status=status)
            )
            notes.append(
                f"M+{order} {peak['partner']} ({label}) {ratio:.1%} observed vs {expected:.1%} expected."
            )
        states = {obs["status"] for obs in observations}
        detail = " ".join(notes)
        if "conflict" in states:
            return _section("conflict", detail, observations=observations)
        if "support" in states:
            # Both orders must agree for full evidence. Never extrapolate a
            # non-detection into an isotope match.
            count = sum(obs["status"] == "support" for obs in observations)
            return _section(
                "support",
                detail,
                1.0 if count == 2 else 0.65,
                observations=observations,
            )
        return _section("neutral", detail, observations=observations)

    def evaluate(self, feature, formula, adduct, neutral_mass):
        """Return independent review sections without modifying the project."""
        key = feature["key"]
        if key not in self._quality_cache:
            self._quality_cache[key] = self.quality(feature)
        formula = str(formula or "").strip()
        mass = _number(neutral_mass)
        atoms = _composition(formula)
        peaks, parent = self._observed(feature)
        return dict(
            formula=_formula(atoms, mass, self.ppm),
            isotope=self._isotope(_envelope(formula, adduct), peaks, parent)
            if self.use_isotope
            else _section("disabled", "Isotope scoring disabled."),
            isotopeChild=parent is not None,
            adduct=self._adduct(feature, adduct, mass)
            if self.use_adduct
            else _section("disabled", "Adduct scoring disabled."),
            quality=self._quality_cache[key],
        )
