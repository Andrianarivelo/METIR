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

from . import gnps, hmdb_ms, io, metlin, openmsio, reference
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
        # Thousands of linked DDA scans already contain numeric values. Avoid
        # round-tripping millions of intensities through decimal strings.
        result = (
            float(value)
            if type(value) in (float, int)
            else float(_text(value).replace(",", "."))
        )
    except (ValueError, OverflowError):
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
        self._features = project.get("features", {})
        self.use_ms2 = settings.get("ms2", True)
        self.classic = settings.get("workflow") == "classic"
        self.tiers = settings.get("workflow") == "tiers"
        self.min_explained = settings.get("minExplained", 0.5)
        self.min_integrated = settings.get("minLipidScore", 0.70)
        self.min_coverage = settings.get("minLipidCoverage", 0.30)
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
        # Candidates for a feature are evaluated together. Cache prepared
        # spectra only for the current row and retain the original project by reference.
        self._last = None
        self._imported = defaultdict(list)
        self._gnps = None
        self._gnps_keys = None
        self._metlin = self._hmdb_ms = None
        self._queries = None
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
        self._gnps_keys = None

    def index_gnps_keys(self):
        """Avoid repeated negative SQLite probes in large, spectrum-rich runs."""
        self._gnps_keys = {
            row[0] for row in self._gnps.execute("SELECT DISTINCT key FROM spectra")
        }

    def attach_indexes(self, active):
        """Use only the reference libraries enabled for this polarity and run."""
        self._metlin = active["metlin"][0] if "metlin" in active else None
        self._hmdb_ms = active["hmdb_ms"][0] if "hmdb_ms" in active else None

    def _mode(self, row):
        """Do not assume a +1 ion when a spectrum has a different charge."""
        accepted = (
            {"p", "positive", "pos", "+", "1+", "+1"}
            if self.mode == "POS"
            else {"n", "negative", "neg", "-", "1-", "-1"}
        )
        for field in ("polarity", "ionmode", "ionMode", "mode", "charge"):
            value = _text(row.get(field)).lower()
            if value and value not in accepted:
                # Some exports carry a separate unsigned charge magnitude.
                # Require explicit signed mode in this case.
                if (
                    field == "charge"
                    and value == "1"
                    and any(
                        row.get(tag)
                        for tag in ("polarity", "ionmode", "ionMode", "mode")
                    )
                ):
                    continue
                return False
        return True

    def _form(self, row):
        """Recognize the app's ion forms and refuse contradictory tags."""
        forms = set()
        for field in ("adduct", "precursortype", "iontype"):
            label = _text(row.get(field)).replace(" ", "").replace("−", "-").upper()
            if label:
                # Share GNPS spellings (including M+H) but never switch modes.
                form = gnps.FORMS.get(label)
                forms.add(form[1] if form and form[0] == self.mode else None)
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
                    if not self.tiers or method:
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
                    authentic=flag in {"yes", "true", "1"}
                    and (not self.tiers or bool(self.method and method == self.method)),
                    standard_id=row.get("standardid", ""),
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
                    # Preserve the MZmine row ID. A SCANS number or a title
                    # cannot establish the link to an aligned feature.
                    if "/" in label:
                        prefix, _, label = label.partition("/")
                        if prefix.upper() != self.mode or not label or "/" in label:
                            raise ValueError("MGF feature polarity does not match.")
                    key = re.sub(r"^(\d+)\.0+$", r"\1", label)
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
                # CSI:FingerID must receive the original peaks, never the
                # merged, root-normalized vectors used for cosine scoring.
                entry.update(
                    source="MGF",
                    raw=spectrum["peaks"],
                    chargeReported=bool(_text(header.get("charge"))),
                )
                seconds = _number(header.get("rtinseconds"))
                if seconds is not None and seconds >= 0:
                    entry["rt"] = seconds / 60
                self._scans[key].append(entry)
            else:
                tags = " ".join(
                    header.get(k, "")
                    for k in (
                        "spectrumtype",
                        "spectratype",
                        "source",
                        "comment",
                        "comments",
                        "instrumenttype",
                        "instrument",
                    )
                )
                entry["predicted"] = bool(metlin.PREDICTION.search(tags)) or header.get(
                    "predicted", ""
                ).lower() in {"yes", "true", "1"}
                entry["experimental"] = header.get("spectrumtype", "").lower() in {
                    "measured",
                    "experimental",
                }
                entry["raw"] = spectrum["peaks"]
                if self.tiers:
                    entry["method"] = header.get("method", "").strip().casefold()
                    entry["standard_id"] = header.get("standardid", "").strip()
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
        self._queries = None
        self._imported.clear()
        if not self.use_ms2:
            return
        for hit in feature.get("spectra") or ():
            if not isinstance(hit, dict) or not self._mode(hit):
                continue
            try:
                # SIRIUS can report only the connectivity block alongside a
                # reference SMILES. Resolve the *full* key from that structure
                # and reject disagreement. A prefix by itself earns no credit.
                prefix = _text(hit.get("inchikey") or hit.get("key")).upper()
                if len(prefix) == 14 and hit.get("smiles"):
                    key, candidate = _identity(
                        dict(hit, key="", inchikey=""), "Imported MS²"
                    )
                    if key[:14] != prefix:
                        continue
                else:
                    key, candidate = _identity(hit, "Imported MS²")
                adduct = self._form(hit)
            except ValueError:
                continue
            if _text(hit.get("referenceMz")):
                mz = _number(feature.get("mz"))
                precursor = _number(hit["referenceMz"])
                if not mz or not precursor or not self._close(mz, precursor):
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

    @staticmethod
    def _label(feature):
        """Use the declared alignment ID, never a scan number."""
        return _text(feature.get("id")) or _text(feature.get("key")).split("/")[-1]

    def _measured(self, feature):
        """Validate both sources once before using a scan for scoring or export."""
        mz = _number(feature.get("mz"))
        if not mz or mz <= 0 or feature.get("mode", self.mode) != self.mode:
            return []
        options = [
            scan
            for scan in self._scans.get(self._label(feature), ())
            if self._close(mz, scan["mz"])
        ]
        raw = feature.get("fragment")
        if isinstance(raw, dict):
            # mzML stores a charge magnitude with polarity on the enclosing scan.
            # Signed charge strings must agree with the polarity of the study.
            tags = dict(raw)
            if _text(tags.get("charge")) == "1":
                tags.pop("charge")
            precursor = _number(raw.get("precursor"))
            # DDA precursor linking uses its own explicit tolerance. The separate
            # structure mass window remains at the user's configured ppm.
            link_ppm = _number(raw.get("linkPpm", self.ppm))
            if (
                self._mode(tags)
                and precursor
                and precursor > 0
                and link_ppm
                and 0 < link_ppm <= 50
                and abs(mz - precursor) <= mz * link_ppm * 1e-6
            ):
                try:
                    adduct = self._form(tags)
                except ValueError:
                    return options
                peaks = _peaks(raw.get("peaks"), precursor, self.fragment_da)
                if peaks:
                    options.append(
                        dict(
                            source="DDA",
                            chargeReported=bool(_text(raw.get("charge"))),
                            mz=precursor,
                            adduct=adduct,
                            rt=_number(raw.get("rt")),
                            peaks=peaks,
                            raw=raw["peaks"],
                            tic=sum(_number(p[1]) for p in raw["peaks"]),
                        )
                    )
        return options

    def study_references(self):
        """Yield measured MSP references as rows of a reference library.

        Predicted and unmarked spectra stay out, and so do entries without an
        ion form.
        """
        for key, hits in self._hits.items():
            for hit in hits:
                if hit["experimental"] and not hit["predicted"] and hit["adduct"]:
                    peaks = np.array([p[:2] for p in hit["raw"]], "<f8")
                    title = hit["title"] or key
                    yield title, hit["adduct"], key, hit["mz"], "study", peaks.tobytes()

    def query_spectra(self, keys=None):
        """Return one real, feature-linked MS² scan per ion for external analysis.

        Highest total ion current is chosen independently of any library hit.
        Return fresh lists of untransformed peaks and retention times in minutes.
        This intentionally excludes reference spectra and imported score tables.
        """
        result = {}
        for key, feature in self._features.items():
            # Keep all features available for ion-partner checks while
            # avoiding peak processing outside the requested ASCA+ subset.
            if keys is not None and key not in keys:
                continue
            if "/" in key and key != f"{self.mode}/{self._label(feature)}":
                continue
            scan = max(
                (
                    s
                    for s in self._measured(feature)
                    if not s["adduct"] or s["adduct"] in self.selected
                ),
                key=lambda s: s["tic"],
                default=None,
            )
            if scan is None:
                continue
            rt = scan.get("rt")
            if rt is None:
                rt = _number(feature.get("rt"))
            result[key] = dict(
                mz=scan["mz"],
                peaks=[[_number(p[0]), _number(p[1])] for p in scan["raw"]],
                rt=rt if rt is not None and rt >= 0 else None,
                source=scan["source"],
                adduct=scan["adduct"],
                charge=1 if self.mode == "POS" else -1,
                chargeReported=scan["chargeReported"],
            )
        return result

    def _query(self, feature, adduct):
        """Select the strongest compatible scan before testing any reference."""
        if self._queries is None:
            self._queries = sorted(self._measured(feature), key=lambda s: -s["tic"])
        for scan in self._queries:
            if not scan["adduct"] or scan["adduct"] == adduct:
                return scan["source"], scan["peaks"]
        return None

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

    def _local_hit(self, source, measured, peaks, database, accession, restriction=""):
        """Compare a reference once. Projected or unresolved ions are review only."""
        label = f"{source} vs {database} · {accession}"
        if self.classic or self.tiers:
            from .msdial import compare

            match = compare(measured, peaks, self.fragment_da)
            metrics = (
                match[0]
                if match
                else dict(
                    cosine=0, matched=0, weighted=0, reverse=0, coverage=0, score=0
                )
            )
            hit = self._similarity(label, metrics["cosine"], metrics["matched"])
            score, fraction = metrics["score"], metrics["coverage"]
            hit.update(
                integrated=score,
                coverage=fraction,
                weighted=metrics["weighted"],
                reverse=metrics["reverse"],
            )
            if self.classic:
                hit["detail"] += (
                    f" Weighted {hit['weighted']:.3f} · reverse {hit['reverse']:.3f} · "
                    f"coverage {fraction:.1%} (≥{self.min_coverage:.1%}) · combined {score:.3f} (≥{self.min_integrated:g})."
                )
            if self.tiers:
                # Prepared query intensities are square roots with unit L2 norm.
                # Summing squares recovers the intensity share, not peak coverage.
                matched = set(match[1]) if match else set()
                explained = min(1.0, sum(a * a for mz, a in measured if mz in matched))
                hit["explained"] = explained
                hit["detail"] += (
                    f" Explained query intensity {explained:.1%} (≥{self.min_explained:.1%})."
                )
                if explained + 1e-12 < self.min_explained:
                    hit.update(status="neutral", verified=False, strength=0.0)
            elif score < self.min_integrated or fraction < self.min_coverage:
                hit.update(status="neutral", verified=False, strength=0.0)
            elif hit["verified"]:
                hit["strength"] = score
        else:
            hit = self._similarity(label, *_cosine(measured, peaks, self.fragment_da))
        if restriction:
            hit.update(status="neutral", verified=False, strength=0.0)
            hit["detail"] += " " + restriction + " Review only."
        hit.update(database=database, accession=accession, local=True)
        return hit

    def _ms2(self, feature, key, adduct, candidate):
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
            if self.classic or self.tiers:
                report.update(status="neutral", verified=False, strength=0.0)
                report["detail"] += (
                    " This workflow requires locally compared fragments."
                )
            if hit["accession"]:
                report["accession"] = hit["accession"]
            scores.append(report)
        references = self._hits.get(key, ())
        query = self._query(feature, adduct)
        if query:
            source, measured = query
            for entry in references:
                if entry["adduct"] not in ("", adduct) or not self._close(
                    mz, entry["mz"]
                ):
                    continue
                restriction = "Predicted reference." if entry["predicted"] else ""
                if (
                    (self.classic or self.tiers)
                    and not entry["experimental"]
                    and not restriction
                ):
                    restriction = (
                        "Require an MSP SpectrumType of experimental or measured."
                    )
                if self.tiers and not entry["adduct"]:
                    restriction = "Missing reference ion form."
                scores.append(
                    self._local_hit(
                        source,
                        measured,
                        entry["peaks"],
                        "MSP",
                        entry["title"],
                        restriction,
                    )
                )
                if (
                    self.tiers
                    and scores[-1]["verified"]
                    and self.method
                    and entry["method"] == self.method
                ):
                    # The exact structure key is already fixed by the lookup.
                    # Only an explicit standard ID links the two measurements.
                    sid = entry["standard_id"]
                    if sid and any(
                        s["authentic"]
                        and s["standard_id"] == sid
                        and s["rt"] is not None
                        and (rt := _number(feature.get("rt"))) is not None
                        and abs(s["rt"] - rt) <= self.rt_tol + 1e-12
                        for s in self._standards.get(key, ())
                    ):
                        scores[-1]["standardId"] = sid
                        scores[-1]["detail"] += f" Paired RT and MS² standard {sid}."
            # Query the disk index only when both an identity and an explicitly
            # linked measured spectrum exist. Never join empirical RT from GNPS.
            if self._gnps is not None and (
                self._gnps_keys is None or key in self._gnps_keys
            ):
                for accession, precursor, peaks in gnps.spectra(
                    self._gnps, key, self.mode, adduct
                ):
                    if not self._close(mz, precursor):
                        continue
                    reference_peaks = _peaks(peaks, precursor, self.fragment_da)
                    if not reference_peaks:
                        continue
                    scores.append(
                        self._local_hit(
                            source, measured, reference_peaks, "GNPS", accession
                        )
                    )
            if self._metlin is not None:
                for accession, precursor, peaks, experimental in metlin.spectra(
                    self._metlin, key, self.mode, adduct
                ):
                    if not self._close(mz, precursor):
                        continue
                    reference_peaks = _peaks(peaks, precursor, self.fragment_da)
                    if reference_peaks:
                        reason = (
                            ""
                            if experimental
                            else "Predicted or unspecified METLIN reference."
                        )
                        scores.append(
                            self._local_hit(
                                source,
                                measured,
                                reference_peaks,
                                "METLIN",
                                accession,
                                reason,
                            )
                        )
            # Only a direct HMDB structure record may link a spectrum. A
            # cross-reference can point to another isomer or a parent salt.
            accession = candidate.get("sources", {}).get("HMDB")
            if accession and self._hmdb_ms is not None:
                theory = self._theory(candidate["mass"], adduct)
                for sid, precursor, peaks in hmdb_ms.spectra(
                    self._hmdb_ms, accession, self.mode, adduct, theory
                ):
                    reference_peaks = _peaks(
                        peaks, precursor or theory, self.fragment_da
                    )
                    if reference_peaks:
                        reason = "" if precursor else "Unresolved HMDB ion form."
                        scores.append(
                            self._local_hit(
                                source, measured, reference_peaks, "HMDB", sid, reason
                            )
                        )
        if scores:
            # Replicates, collision energies and overlapping libraries are
            # alternative references, never independent identification votes.
            best = max(
                scores,
                key=lambda s: (
                    s["verified"],
                    bool(s.get("standardId")),
                    s["cosine"] if self.tiers else s.get("integrated", s["cosine"]),
                    s["matchedPeaks"] or 0,
                ),
            )
            providers = sorted({s["database"] for s in scores if s.get("database")})
            if len(providers) > 1:
                best["detail"] += (
                    " Compared " + ", ".join(providers) + ". Best hit counted once."
                )
            return best
        if analog:
            return _section(
                "neutral",
                "Analog hit only. Related fragments cannot establish this structure.",
                verified=False,
            )
        return self._missing_ms2(feature, key, adduct, query)

    def _missing_ms2(self, feature, key, adduct, query):
        """Explain the first unavailable input without implying a failed search."""
        if not query:
            if feature.get("fragment") or self._label(feature) in self._scans:
                reason = "incompatibleQuery"
                detail = (
                    "A scan is linked, but its precursor, polarity, charge, "
                    f"adduct ({adduct}) or fragment peaks are incompatible."
                )
            elif feature.get("spectra"):
                reason = "incompatibleReport"
                detail = (
                    "No compatible imported hit for this full structure key and ion. "
                    "Link measured MS² to compare the spectra locally."
                )
            elif self._scans:
                reason = "unlinkedId"
                detail = (
                    "No measured MGF scan for this feature ID. Check FEATURE_ID "
                    "against the original alignment and polarity."
                )
            else:
                reason = "missingQuery"
                detail = (
                    "No measured MS² linked to this feature. Attach the matching "
                    "RAW or mzML runs, or an MGF with FEATURE_ID and PEPMASS."
                )
        elif (
            not self._hits
            and self._gnps is None
            and self._metlin is None
            and self._hmdb_ms is None
        ):
            reason = "missingLibrary"
            detail = (
                f"{query[0]} scan ready. Enable GNPS or add an MSP library in Settings."
            )
        else:
            # Only inspect the small index after a real scan was linked. This
            # distinguishes a different ion form from an absent structure.
            has_key = key in self._hits or (
                self._gnps is not None
                and (
                    key in self._gnps_keys
                    if self._gnps_keys is not None
                    else self._gnps.execute(
                        "SELECT 1 FROM spectra WHERE key=? LIMIT 1", (key,)
                    ).fetchone()
                    is not None
                )
            )
            if has_key:
                reason = "incompatibleReference"
                detail = (
                    f"{query[0]} scan ready. The library lists this structure but "
                    f"has no usable reference for {adduct} within {self.ppm:g} ppm."
                )
            else:
                reason = "missingReference"
                detail = (
                    f"{query[0]} scan ready. The active libraries contain no MS² "
                    "reference for this full structure key."
                )
        return _section("missing", detail, reason=reason, verified=False)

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
            ms2=self._ms2(feature, key, adduct, candidate) if self.use_ms2 else {},
            retention=self._retention(feature, candidate, records)
            if self.use_rt
            else {},
            biology=self._biology(records) if self.use_biology else {},
        )
