"""Local, structure-specific evidence for the Auto-match workspace.

Measured MS² scans are never linked by mass alone. Imported hits, standards
and library spectra require an exact structure identifier. Classes, names and
partial InChIKeys cannot distinguish isomers. The calling ranker decides how
to combine the independent sections and whether a hypothesis may be pinned.
"""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from functools import lru_cache
import math
import re
from statistics import median

import numpy as np
from rdkit import Chem
from rdkit.Chem import Crippen, rdMolDescriptors

from . import gnps, io, openmsio, reference
from .chem import normal


# Configurable inputs are validated before reading any potentially large files.
DEFAULTS = {
    "ppm": (5, 0.1, 50),
    "rtTolerance": (0.2, 0.001, 10),
    "fragmentDa": (0.02, 0.0001, 1),
    "minCosine": (0.8, 0.1, 1),
    "minFragments": (3, 2, 100),
}
MAX_STANDARD_BYTES = 4 * 1024**2
MAX_STANDARDS = 10_000
MAX_FILE_BYTES = 16 * 1024**2
MAX_PEAKS = 256
MIN_CALIBRANTS = 12
MIN_Q2 = 0.6
KEY = re.compile(r"[A-Z]{14}-[A-Z]{10}-[A-Z]")
DETECTED = {"detected", "observed", "measured", "quantified", "confirmed"}


def _section(status, detail, strength=0.0, **metrics):
    """Keep absence, non-discriminating evidence and contradictions distinct."""
    return dict(status=status, strength=strength, detail=detail, **metrics)


def _text(value):
    """Strip optional textual inputs without stringifying nulls or losing zero."""
    return "" if value is None else str(value).strip()


def _number(value):
    """Never allow a nonfinite value into a comparison or JSON export."""
    try:
        result = float(_text(value).replace(",", "."))
    except ValueError:
        return None
    return result if math.isfinite(result) else None


def _setting(settings, name):
    """Check user controls independently of browser-side range validation."""
    default, low, high = DEFAULTS[name]
    value = _number(settings.get(name, default))
    if value is None or not low <= value <= high:
        raise ValueError(f"Choose {name} between {low} and {high}.")
    if name == "minFragments" and not value.is_integer():
        raise ValueError("Choose a whole number of matched fragments.")
    return value


def _file(settings, name, limit):
    """Accept only bounded, inline text. A file path or URL is never opened."""
    value = settings.get(name) or ""
    if not isinstance(value, str) or len(value) > limit or len(value.encode()) > limit:
        raise ValueError(f"Choose {name} text up to {limit // 1024**2} MiB.")
    return value.lstrip("\ufeff").strip("\r\n") if value.strip() else ""


@lru_cache(maxsize=1)
def _catalogue():
    """Index the existing bundled records once for identifier resolution."""
    records, _, _, _ = reference._index()
    by_id, by_key = {}, {}
    for row in records:
        by_id[row["id"]] = row
        by_key.setdefault(row["key"], row)
    return by_id, by_key


def _identity(row, source):
    """Resolve and cross-check a neutral structure, never a name or formula.

    An exact key absent from ChEBI can still support an independently supplied
    structure. A new mass-searchable structure needs neutral SMILES as well.
    """
    key = _text(row.get("inchikey") or row.get("key")).upper()
    cid = re.sub(
        r"^CHEBI:\s*", "", _text(row.get("chebiid") or row.get("chebi")).upper()
    )
    smiles = _text(row.get("smiles"))
    formula = _text(row.get("formula") or row.get("molecularformula"))
    if not any((key, cid, smiles)):
        raise ValueError("Supply chebi_id, a full InChIKey or neutral SMILES.")
    if key and not KEY.fullmatch(key):
        raise ValueError("Use a full, 27-character InChIKey.")
    by_id, by_key = _catalogue()
    record = by_id.get(cid)
    if cid and not record:
        raise ValueError("Unknown ID in the local ChEBI release.")
    if record:
        if key and record["key"] != key:
            raise ValueError("ChEBI ID and InChIKey disagree.")
        key = record["key"]
    if smiles:
        if len(smiles) > 1024 or "." in smiles or any(ch.isspace() for ch in smiles):
            raise ValueError("Use one compact, neutral SMILES structure.")
        mol = Chem.MolFromSmiles(smiles)
        if mol is None or Chem.GetFormalCharge(mol) or not mol.GetNumAtoms():
            raise ValueError("Expected a valid neutral structure.")
        computed = Chem.MolToInchiKey(mol)
        if not KEY.fullmatch(computed) or (key and key != computed):
            raise ValueError("SMILES and the full identifier disagree.")
        key = computed
        if not record and key not in by_key:
            record = dict(
                id="LOCAL:" + key,
                key=key,
                smiles=smiles,
                name=_text(row.get("name"))[:240] or key,
                formula=rdMolDescriptors.CalcMolFormula(mol),
                mass=rdMolDescriptors.CalcExactMolWt(mol),
                roles=[],
                parents=[],
                aliases=[],
                kegg="",
            )
    record = record or by_key.get(key)
    if record and formula and record["formula"] != formula.replace(" ", ""):
        raise ValueError("Formula and reference structure disagree.")
    return key, dict(record, source=source) if record else None


def _spectra(kind, text):
    """Reuse the bounded peak-list reader and retain explicit identity tags.

    The general viewer discards structural metadata. Read those fields in
    record order and check alignment, including files with no blank separators.
    """
    spectra = openmsio.library("match." + kind, text.encode())
    headers = []
    current = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";", "!")):
            continue
        if kind == "mgf":
            if line.upper() == "BEGIN IONS":
                current = {}
                headers.append(current)
            if line.upper() == "END IONS":
                current = None
            tag, sep, value = line.partition("=")
        else:
            tag, sep, value = line.partition(":")
            if sep and normal(tag) == "name":
                current = {}
                headers.append(current)
        if current is None or not sep or line[0].isdigit():
            continue
        tag, value = normal(tag), value.strip()
        if (
            tag in current
            and current[tag] != value
            and tag
            in {
                "featureid",
                "pepmass",
                "precursormz",
                "precursortype",
                "adduct",
                "charge",
                "ionmode",
                "inchikey",
                "smiles",
                "chebiid",
                "formula",
            }
        ):
            raise ValueError(
                f"Conflicting {tag} in {kind.upper()} record {len(headers)}."
            )
        current[tag] = value
    if len(headers) != len(spectra):
        raise ValueError(f"Check record boundaries in the {kind.upper()} file.")
    return zip(headers, spectra)


def _peaks(peaks, precursor, tolerance):
    """Prepare a bounded, direct (unshifted) cosine on root intensities.

    Ignore the precursor and higher masses for these singly charged ions.
    Collapse unresolved lines before counting independently matched peaks.
    Keep the largest 256 peaks for pairing, retaining *all* fragment intensity
    in the norm, so discarding noise cannot inflate the similarity.
    """
    if not isinstance(peaks, list) or not 0 < len(peaks) <= 30000:
        return []
    clean = []
    for pair in peaks:
        if not isinstance(pair, (list, tuple)) or len(pair) < 2:
            return []
        mz, intensity = _number(pair[0]), _number(pair[1])
        if mz is None or intensity is None or mz <= 0 or intensity < 0:
            return []
        if intensity and mz < precursor - tolerance:
            clean.append((mz, intensity))
    if not clean:
        return []
    scale = max(i for _, i in clean)
    groups = []
    for mz, intensity in sorted(clean):
        weight = intensity / scale
        if not weight:
            continue
        if groups and mz - groups[-1][0] <= tolerance:
            center, total = groups[-1]
            groups[-1] = (
                center + (mz - center) * weight / (total + weight),
                total + weight,
            )
        else:
            groups.append((mz, weight))
    norm = sum(weight for _, weight in groups)
    best = sorted(groups, key=lambda x: -x[1])[:MAX_PEAKS]
    return sorted((mz, math.sqrt(weight / norm)) for mz, weight in best)


def _cosine(observed, library, tolerance):
    """Pair most informative peaks first, using each peak at most once."""
    start = 0
    pairs = []
    for i, (mz, weight) in enumerate(observed):
        while start < len(library) and library[start][0] < mz - tolerance:
            start += 1
        for j in range(start, len(library)):
            other, v = library[j]
            if other > mz + tolerance:
                break
            pairs.append((-weight * v, abs(mz - other), i, j))
    left, right = set(), set()
    score = 0.0
    for negative, _, i, j in sorted(pairs):
        if i not in left and j not in right:
            left.add(i)
            right.add(j)
            score -= negative
    return min(score, 1.0), len(left)


@lru_cache(maxsize=4096)
def _logp(smiles):
    """Compute one local descriptor per distinct structure."""
    mol = Chem.MolFromSmiles(smiles) if smiles else None
    if not mol or Chem.GetFormalCharge(mol):
        return None
    value = Crippen.MolLogP(mol)
    return value if math.isfinite(value) else None


def _trend(calibrants):
    """Check a method-specific trend on distinct authentic standards only.

    Leave-one-out residuals of the intercept + logP line are e / (1 - h).
    A weak trend, singular predictor or high leverage precludes prediction.
    This is a plausibility check and never an authentic RT observation.
    """
    if len(calibrants) < MIN_CALIBRANTS:
        return None
    x, y = np.array(calibrants, dtype=float).T
    dx, dy = x - x.mean(), y - y.mean()
    if np.ptp(x) < 1 or np.ptp(y) < 0.1:
        return None
    slope = (dx @ dy) / (dx @ dx)
    residual = dy - slope * dx
    leverage = 1 / len(dx) + dx**2 / (dx @ dx)
    if leverage.max() > 0.8:
        return None
    loo = residual / (1 - leverage)
    q2 = 1 - loo @ loo / (dy @ dy)
    if not math.isfinite(q2) or q2 < MIN_Q2:
        return None
    return dict(
        n=len(x),
        q2=float(q2),
        rmse=float(np.sqrt(np.mean(loo**2))),
        slope=float(slope),
        intercept=float(y.mean() - slope * x.mean()),
        low=float(x.min()),
        high=float(x.max()),
    )


class MatchLibrary:
    """Prepare optional files once and reuse mass, feature and identity indexes."""

    def __init__(self, project, mode, settings):
        """Create a read-only matching context for one polarity of a study."""
        if mode not in reference.ADDUCTS:
            raise ValueError("Choose POS or NEG for spectral matching.")
        self.mode = mode
        self.use_ms2 = settings.get("ms2", True)
        self.use_rt = settings.get("retention", True)
        self.use_biology = settings.get("biology", True)
        self.ppm = _setting(settings, "ppm")
        self.rt_tol = _setting(settings, "rtTolerance")
        self.fragment_da = _setting(settings, "fragmentDa")
        self.min_cosine = _setting(settings, "minCosine")
        self.min_fragments = int(_setting(settings, "minFragments"))
        self.matrix = _text(settings.get("matrix")).casefold()
        self.method = _text(settings.get("method")).casefold()
        self.forms = dict(reference.ADDUCTS[mode])
        first = next(iter(self.forms))
        self.forms[first.replace("[M", "[2M")] = self.forms[first]
        self.selected = set(settings.get("adducts") or self.forms)
        if not self.selected <= self.forms.keys():
            raise ValueError("Check spectral library adducts and polarity.")
        self._hits = defaultdict(list)
        self._scans = defaultdict(list)
        self._standards = defaultdict(list)
        self._records = {}
        self._counts = dict(standards=0, msp=0, mgf=0, skippedMsp=0, skippedMgf=0)
        # Candidates for a given feature are evaluated together. Avoid retaining
        # another copy of a potentially very large project in the library.
        self._last = None
        self._imported = defaultdict(list)
        self._gnps = None
        self._query_cache = {}
        self._trend = None
        standards = _file(settings, "standards", MAX_STANDARD_BYTES)
        msp = _file(settings, "msp", MAX_FILE_BYTES)
        mgf = _file(settings, "mgf", MAX_FILE_BYTES)
        if standards:
            self._read_standards(standards)
        if msp:
            self._read_spectra("msp", msp)
        if mgf:
            self._read_spectra("mgf", mgf)
        self._ordered = sorted(self._records.values(), key=lambda row: row["mass"])
        self._masses = [row["mass"] for row in self._ordered]

    def summary(self):
        """Return input counts and diagnostic metrics without any file contents."""
        return dict(self._counts, rtModel=self._trend)

    def add_gnps(self, db):
        """Attach the caller's read-only SQLite snapshot for lazy fragment lookup."""
        self._gnps = db

    def _mode(self, row):
        """Do not assume a +1 ion when a spectrum has a different charge."""
        accepted = (
            {"p", "positive", "pos", "+", "1+", "+1"}
            if self.mode == "POS"
            else {"n", "negative", "neg", "-", "1-", "-1"}
        )
        return all(
            not row.get(field) or _text(row[field]).lower() in accepted
            for field in ("polarity", "ionmode", "charge")
        )

    def _form(self, row):
        """Recognize the app's ion forms and refuse contradictory tags."""
        names = {name.upper(): name for name in self.forms}
        forms = set()
        for field in ("adduct", "precursortype", "iontype"):
            label = _text(row.get(field)).replace(" ", "").replace("−", "-").upper()
            if label:
                forms.add(names.get(label))
        if len(forms) > 1 or None in forms:
            raise ValueError("Unknown or conflicting ion form.")
        return next(iter(forms), "")

    def _read_standards(self, text):
        """Read RT standards or matrix-specific detections from CSV or TSV."""
        methods = set()
        for i, raw in enumerate(io.rows(text.encode()), 2):
            if i > MAX_STANDARDS + 1:
                raise ValueError("Limit the standards table to 10,000 rows.")
            if len(raw) > 64 or any(len(v) > 2048 for v in raw.values()):
                raise ValueError("Use up to 64 standards fields of 2,048 characters.")
            row = {normal(k): value for k, value in raw.items()}
            if len(row) != len(raw):
                raise ValueError("Duplicate column names in the standards table.")
            if not self._mode(row):
                continue
            method = row.get("method", "").casefold()
            if self.method and method and self.method != method:
                continue
            try:
                key, candidate = _identity(row, "Standards table")
                rt = row.get("rtmin") or row.get("retentiontimemin") or row.get("rt")
                if rt:
                    rt = _number(rt)
                    if rt is None or not 0 <= rt <= 10000:
                        raise ValueError("Use non-negative RT in minutes.")
                    methods.add(method)
                else:
                    rt = None
                flag = row.get("authentic", "").casefold()
                if flag not in {"yes", "no", "true", "false", "1", "0", ""}:
                    raise ValueError("Use yes or no for authentic.")
                if rt is None and not row.get("evidence"):
                    raise ValueError("Supply rt_min or biological evidence.")
            except ValueError as exc:
                raise ValueError(f"Standards row {i}. {exc}") from exc
            if candidate:
                self._records[key] = candidate
            self._standards[key].append(
                dict(
                    rt=rt,
                    authentic=flag in {"yes", "true", "1"},
                    database=row.get("database", "")[:120],
                    matrix=row.get("matrix", "")[:120],
                    evidence=row.get("evidence", "")[:120],
                    concentration=row.get("concentration", "")[:64],
                    unit=row.get("unit", "")[:32],
                )
            )
            self._counts["standards"] += 1
        if not self._standards:
            raise ValueError("No compatible entries in the standards table.")
        if len(methods) > 1:
            raise ValueError("Import retention times for one LC method at a time.")
        # A certificate or library time from a different gradient is not a
        # calibrant. Use only declared authentic standards of this method.
        calibrants = []
        for key, rows in self._standards.items():
            times = [r["rt"] for r in rows if r["rt"] is not None and r["authentic"]]
            if (
                times
                and max(times) - min(times) <= 2 * self.rt_tol
                and key in self._records
            ):
                logp = _logp(self._records[key]["smiles"])
                if logp is not None:
                    calibrants.append((logp, median(times)))
        self._trend = _trend(calibrants)

    def _read_spectra(self, kind, text):
        """Keep measured MGF and reference MSP records in separate namespaces."""
        skipped = "skippedMsp" if kind == "msp" else "skippedMgf"
        for header, spectrum in _spectra(kind, text):
            try:
                if not self._mode(header) or header.get("mslevel", "2").upper() not in (
                    "2",
                    "MS2",
                    "MS/MS",
                ):
                    raise ValueError("Unsupported polarity, charge or MS level.")
                adduct = self._form(header)
                raw = _text(spectrum["precursor"])
                precursor = _number(raw.split()[0]) if raw else None
                if raw and (precursor is None or precursor <= 0):
                    raise ValueError("Invalid precursor m/z.")
                if kind == "mgf":
                    label = header.get("featureid")
                    if not label or not precursor or "pepmass" not in header:
                        raise ValueError("MGF needs FEATURE_ID and PEPMASS.")
                    key = label
                else:
                    key, candidate = _identity(header, "MSP")
                    if not precursor:
                        if not (adduct and candidate):
                            raise ValueError("MSP needs PrecursorMZ or a known adduct.")
                        precursor = self._theory(candidate["mass"], adduct)
                prepared = _peaks(spectrum["peaks"], precursor, self.fragment_da)
                if not prepared:
                    raise ValueError("No usable fragments.")
            except ValueError:
                self._counts[skipped] += 1
                continue
            entry = dict(
                mz=precursor,
                adduct=adduct,
                title=spectrum["title"][:120],
                peaks=prepared,
                tic=sum(p[1] for p in spectrum["peaks"]),
            )
            if kind == "mgf":
                self._scans[key].append(entry)
            else:
                self._hits[key].append(entry)
                if candidate:
                    self._records.setdefault(key, candidate)
            self._counts[kind] += 1
        if self._counts[kind] == 0:
            if kind == "mgf":
                raise ValueError(
                    "No usable MGF scans. Check FEATURE_ID, PEPMASS, polarity and fragments."
                )
            raise ValueError(
                "No usable MSP records. Check InChIKey or SMILES or ChEBI ID, precursor, polarity and fragments."
            )

    def _theory(self, neutral, adduct):
        """Apply the mass shift once, including for a singly charged dimer."""
        return (2 if adduct.startswith("[2M") else 1) * neutral + self.forms[adduct]

    def _close(self, observed, theory):
        """Compare against theoretical ion mass, matching the ChEBI lookup."""
        return theory > 0 and abs(observed - theory) <= self.ppm * theory * 1e-6

    def _select(self, feature):
        """Normalize exact imported matches once for this feature only."""
        if self._last is feature:
            return
        self._last = feature
        self._query_cache = {}
        self._imported.clear()
        if not self.use_ms2:
            return
        for hit in feature.get("spectra") or ():
            if not isinstance(hit, dict) or not self._mode(hit):
                continue
            try:
                key, candidate = _identity(hit, "Imported MS²")
                adduct = self._form(hit)
            except ValueError:
                continue
            cosine = _number(hit.get("cosine"))
            if cosine is None or not 0 <= cosine <= 1:
                continue
            count = _number(hit.get("matchedPeaks"))
            self._imported[key].append(
                dict(
                    key=key,
                    adduct=adduct,
                    candidate=candidate,
                    cosine=cosine,
                    matchedPeaks=int(count)
                    if count is not None and 0 <= count <= 30000 and count.is_integer()
                    else None,
                    analog=_text(hit.get("analog")).casefold()
                    not in ("", "false", "0", "no"),
                    database=_text(hit.get("database"))[:120],
                    accession=_text(hit.get("accession"))[:120],
                )
            )

    def suggest(self, feature):
        """Supply mass-compatible candidates without scanning all records per ion."""
        mz = _number(feature.get("mz"))
        if not mz or mz <= 0 or feature.get("mode", self.mode) != self.mode:
            return []
        self._select(feature)
        matched = {}
        delta = self.ppm * 1e-6
        for form in sorted(self.selected):
            multiplier = 2 if form.startswith("[2M") else 1
            shift = self.forms[form]
            lo = bisect_left(self._masses, (mz / (1 + delta) - shift) / multiplier)
            hi = bisect_right(self._masses, (mz / (1 - delta) - shift) / multiplier)
            for record in self._ordered[lo:hi]:
                key = record["key"]
                if key in self._standards or any(
                    (not hit["adduct"] or hit["adduct"] == form)
                    and self._close(mz, hit["mz"])
                    for hit in self._hits[key]
                ):
                    matched[key] = record
            for hit in (item for group in self._imported.values() for item in group):
                record = hit["candidate"]
                if (
                    record
                    and not hit["analog"]
                    and (not hit["adduct"] or hit["adduct"] == form)
                    and self._close(mz, self._theory(record["mass"], form))
                ):
                    matched.setdefault(hit["key"], record)
        return list(matched.values())

    def _query(self, feature, mz, adduct):
        """Use a single measured scan chosen before any spectral comparisons.

        For replicate scans use maximum total ion current, as in LC-MS
        alignment. Explicit study links and precursor agreement are required.
        """
        if adduct in self._query_cache:
            return self._query_cache[adduct]
        label = _text(feature.get("id")) or _text(feature.get("key")).split("/")[-1]
        sources = []
        options = self._scans.get(label, ())
        for scan in options:
            if (not scan["adduct"] or scan["adduct"] == adduct) and self._close(
                mz, scan["mz"]
            ):
                sources.append((scan["tic"], "MGF", scan["peaks"]))
        raw = feature.get("fragment") or {}
        precursor = _number(raw.get("precursor"))
        if (
            precursor
            and self._close(mz, precursor)
            and _text(raw.get("charge")) in ("", "1")
        ):
            peaks = _peaks(raw.get("peaks"), precursor, self.fragment_da)
            if peaks:
                sources.append((sum(float(p[1]) for p in raw["peaks"]), "DDA", peaks))
        query = max(sources, key=lambda item: item[0])[1:] if sources else None
        self._query_cache[adduct] = query
        return query

    def _similarity(self, source, cosine, count):
        """Never treat a strong cosine alone as a verified spectral hit."""
        enough = count is not None and count >= self.min_fragments
        verified = enough and cosine >= self.min_cosine
        counts = (
            f"{count} matched fragments"
            if count is not None
            else "matched-fragment count unavailable"
        )
        detail = f"{source} · cosine {cosine:.3f} · {counts}."
        if not verified:
            detail += f" Require cosine ≥ {self.min_cosine:g} and ≥ {self.min_fragments} fragments."
        return _section(
            "support" if verified else "neutral",
            detail,
            cosine if verified else 0.0,
            source=source,
            verified=verified,
            cosine=cosine,
            matchedPeaks=count,
        )

    def _ms2(self, feature, key, adduct):
        """Choose the strongest eligible exact hit without adding replicate scores."""
        mz = _number(feature.get("mz"))
        scores = []
        analog = False
        for hit in self._imported.get(key, ()):
            if hit["adduct"] not in ("", adduct):
                continue
            if hit["analog"]:
                analog = True
                continue
            source = "Imported MS²" + (
                " · " + hit["database"] if hit["database"] else ""
            )
            report = self._similarity(source, hit["cosine"], hit["matchedPeaks"])
            if hit["accession"]:
                report["accession"] = hit["accession"]
            scores.append(report)
        references = self._hits.get(key)
        if mz and (references or self._gnps is not None):
            query = self._query(feature, mz, adduct)
            for entry in references if query and references else ():
                if entry["adduct"] not in ("", adduct) or not self._close(
                    mz, entry["mz"]
                ):
                    continue
                source, measured = query
                cosine, count = _cosine(measured, entry["peaks"], self.fragment_da)
                scores.append(
                    self._similarity(
                        f"{source} vs MSP · {entry['title']}", cosine, count
                    )
                )
            # Query the disk index only when both an identity and an explicitly
            # linked measured spectrum exist. Never join empirical RT from GNPS.
            if query and self._gnps is not None:
                source, measured = query
                for accession, precursor, peaks in gnps.spectra(
                    self._gnps, key, self.mode, adduct
                ):
                    if not self._close(mz, precursor):
                        continue
                    reference_peaks = _peaks(peaks, precursor, self.fragment_da)
                    cosine, count = _cosine(measured, reference_peaks, self.fragment_da)
                    result = self._similarity(
                        f"{source} vs GNPS · {accession}", cosine, count
                    )
                    result.update(accession=accession, database="GNPS")
                    scores.append(result)
        if scores:
            return max(
                scores,
                key=lambda s: (s["verified"], s["cosine"], s["matchedPeaks"] or 0),
            )
        if analog:
            return _section(
                "neutral",
                "Analog hit only. Related fragments cannot establish this structure.",
                verified=False,
            )
        return _section(
            "missing",
            "No linked measured spectrum with a matching precursor and adduct."
            if references
            else "No exact-key MS² reference or reported match for this candidate.",
            verified=False,
        )

    def _retention(self, feature, candidate, records):
        """Prefer measured authentic RT. A predicted value is only a weak clue."""
        observed = _number(feature.get("rt"))
        if observed is None or observed < 0:
            return _section("missing", "No measured feature RT.", authentic=False)
        authentic = [r["rt"] for r in records if r["rt"] is not None and r["authentic"]]
        times = authentic or [r["rt"] for r in records if r["rt"] is not None]
        tolerance = self.rt_tol
        if times:
            expected = median(times)
            source = (
                "Authentic standard"
                if authentic
                else "Reported RT, not verified as an authentic standard"
            )
            if max(times) - min(times) > 2 * tolerance:
                return _section(
                    "conflict" if authentic else "neutral",
                    f"{source} · discordant RTs ({min(times):.3f}–{max(times):.3f} min). Check the LC method.",
                    authentic=False,
                )
        elif self._trend:
            model = self._trend
            logp = _logp(candidate.get("smiles", ""))
            if logp is None or not model["low"] <= logp <= model["high"]:
                return _section(
                    "missing",
                    "No comparable standard within the calibrated logP range.",
                    authentic=False,
                )
            expected = model["intercept"] + logp * model["slope"]
            tolerance = max(tolerance, 2 * model["rmse"])
            source = (
                f"Local logP trend · {model['n']} standards · leave-one-out Q² {model['q2']:.2f}"
                f" · RMSE {model['rmse']:.3f} min"
            )
        else:
            return _section(
                "missing",
                "No same-method RT or validated local logP trend.",
                authentic=False,
            )
        delta = observed - expected
        agrees = abs(delta) <= tolerance + 1e-12
        status = "support" if agrees else ("conflict" if authentic else "neutral")
        strength = (1 - 0.5 * abs(delta) / tolerance) if agrees else 0.0
        return _section(
            status,
            f"{source} · expected {expected:.3f} min · Δ {delta:+.3f} min · limit ±{tolerance:g} min.",
            strength if authentic else strength * 0.25,
            authentic=bool(authentic and agrees),
            expected=expected,
            delta=delta,
        )

    def _biology(self, records):
        """A missing database entry is never proof of absence from a matrix."""
        claims = [row for row in records if row["evidence"]]
        if not claims:
            return _section("missing", "No matrix-specific record supplied.")
        for row in claims:
            if (
                self.matrix
                and self.matrix == row["matrix"].casefold()
                and row["database"]
                and row["evidence"].casefold() in DETECTED
            ):
                concentration = (
                    (" · " + row["concentration"] + " " + row["unit"]).rstrip()
                    if row["concentration"]
                    else ""
                )
                return _section(
                    "support",
                    f"User record · {row['database']} · {row['evidence']} in {row['matrix']}{concentration}.",
                    1.0,
                )
        return _section(
            "neutral", "No explicitly documented detection in the selected matrix."
        )

    def evaluate(self, feature, candidate, adduct):
        """Evaluate independent sections for a single proposed ion form."""
        key = _text(candidate.get("key") or candidate.get("inchikey")).upper()
        if (
            not KEY.fullmatch(key)
            or adduct not in self.forms
            or feature.get("mode", self.mode) != self.mode
        ):
            reason = "Requires a full structure identifier and matching polarity."
            return dict(
                ms2=_section("missing", reason, verified=False),
                retention=_section("missing", reason, authentic=False),
                biology=_section("missing", reason),
            )
        self._select(feature)
        records = self._standards.get(key, ())
        return dict(
            ms2=self._ms2(feature, key, adduct) if self.use_ms2 else {},
            retention=self._retention(feature, candidate, records)
            if self.use_rt
            else {},
            biology=self._biology(records) if self.use_biology else {},
        )
