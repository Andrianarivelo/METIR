"""Index the public MS-DIAL VS69 lipid atlas and rank local spectral leads.

This is a METIR implementation inspired by MS-DIAL's lipid workflow. The
atlas contains theoretical fragments and representative structures. Never
use a representative SMILES, predicted RT or unspecified chain position to
identify an exact molecule. The feature-level list stays separate from pins.
"""

from contextlib import closing
import math
import re
import sqlite3

from .gnps import FORMS, PAIR
from .match_library import _peaks

VERSION = 1
PAGE = "https://doi.org/10.5281/zenodo.10953284"
MAX_LINE = 65_536
MAX_PEAKS = 30_000
KEEP = 5
CHAIN = re.compile(r"(?:^|[ _/])(\d{1,2}):(\d{1,2})(?=$|[_/])")
# Singly charged diagnostic products or neutral losses. Require the signal
# in both the query and the reference. These are deliberately limited CID
# checks. For example, 184 alone does not distinguish PC from SM.
MARKERS = {
    ("PC", "[M+H]+"): (184.07332, "phosphocholine"),
    ("LPC", "[M+H]+"): (184.07332, "phosphocholine"),
    ("EtherPC", "[M+H]+"): (184.07332, "phosphocholine"),
    ("SM", "[M+H]+"): (184.07332, "phosphocholine"),
    ("PE", "[M+H]+"): (-141.01909, "phosphoethanolamine loss"),
    ("EtherPE", "[M+H]+"): (-141.01909, "phosphoethanolamine loss"),
    ("PI", "[M-H]-"): (241.01188, "inositol phosphate"),
    ("PS", "[M-H]-"): (-87.03203, "serine loss"),
    ("PG", "[M-H]-"): (152.99583, "glycerophosphate"),
}


def _records(stream):
    """Stream declared MSP peak counts. An incomplete transfer fails atomically."""

    def line():
        raw = stream.readline(MAX_LINE + 1)
        if len(raw) > MAX_LINE:
            raise ValueError("An MSP line exceeds 64 KiB.")
        return raw

    fields = {}
    while raw := line():
        text = raw.removeprefix(b"\xef\xbb\xbf").strip()
        if not text or text.startswith(b"#"):
            continue
        tag, sep, value = text.partition(b":")
        tag = tag.upper().replace(b" ", b"").replace(b"_", b"")
        if not sep or (tag == b"NAME" and fields):
            raise ValueError("Invalid MS-DIAL MSP header or incomplete spectrum.")
        if tag != b"NUMPEAKS":
            if tag in (
                b"NAME",
                b"PRECURSORMZ",
                b"PRECURSORTYPE",
                b"IONMODE",
                b"COMPOUNDCLASS",
                b"FORMULA",
                b"INCHIKEY",
            ):
                if tag in fields:
                    raise ValueError("Conflicting MSP headers.")
                fields[tag] = value.strip().decode("utf-8", "replace")
            continue
        count = int(value)
        if not 0 <= count <= MAX_PEAKS:
            raise ValueError("Invalid MS-DIAL peak count.")
        peaks = bytearray()
        for _ in range(count):
            values = line().split(None, 2)
            if len(values) < 2:
                raise ValueError("Incomplete MS-DIAL fragment list.")
            mz, intensity = float(values[0]), float(values[1])
            # VS69 NEG contains zero-mass placeholder lines. They carry
            # no product-ion information and cannot count towards a match.
            if mz == 0:
                continue
            if not (0 < mz < math.inf and 0 <= intensity < math.inf):
                raise ValueError("Invalid MS-DIAL mass or intensity.")
            if intensity:
                peaks.extend(PAIR.pack(mz, intensity))
        yield fields, peaks
        fields = {}
    if fields:
        raise ValueError("Incomplete MS-DIAL MSP record.")


def build(source, output, progress=None, *, mode):
    """Save just the fields needed for ion-specific spectral retrieval."""
    if mode not in ("POS", "NEG"):
        raise ValueError("Choose POS or NEG for MS-DIAL.")
    size = source.stat().st_size
    kept = total = 0
    with source.open("rb") as stream, closing(sqlite3.connect(output)) as db, db:
        db.execute(
            "CREATE TABLE atlas(precursor REAL, adduct TEXT, name TEXT, family TEXT, formula TEXT, refkey TEXT, peaks BLOB)"
        )
        for total, (h, peaks) in enumerate(_records(stream), 1):
            if progress and total % 4096 == 0:
                progress(
                    85 * stream.tell() / size,
                    f"MS-DIAL {mode} · {total:,} lipid spectra",
                )
            form = FORMS.get(h.get(b"PRECURSORTYPE", "").upper())
            name = h.get(b"NAME", "")
            try:
                mz = float(h.get(b"PRECURSORMZ", ""))
            except ValueError:
                continue
            if (
                not form
                or form[0] != mode
                or not 0 < mz < 100_000
                or not name
                or len(name) > 512
                or not peaks
                or h.get(b"IONMODE", mode).upper()
                not in (
                    mode,
                    "POSITIVE" if mode == "POS" else "NEGATIVE",
                    "+" if mode == "POS" else "-",
                )
            ):
                continue
            db.execute(
                "INSERT INTO atlas VALUES (?,?,?,?,?,?,?)",
                (
                    mz,
                    form[1],
                    name,
                    h.get(b"COMPOUNDCLASS", "")[:80],
                    h.get(b"FORMULA", "")[:128],
                    h.get(b"INCHIKEY", "")[:40],
                    peaks,
                ),
            )
            kept += 1
        if not kept:
            raise ValueError(
                f"No compatible MS-DIAL {mode} lipid spectra. Check the polarity and MSP file."
            )
        if progress:
            progress(90, f"Building {mode} lipid precursor index")
        db.execute("CREATE INDEX mz ON atlas(precursor)")
    return dict(
        count=kept,
        skipped=total - kept,
        mode=mode,
        version=VERSION,
        format="Lipid MSP",
        evidence="in silico",
        provider=PAGE,
    )


def _diagnostics(family, name, form, precursor, masses, tolerance):
    """Flag supported substructures only. Each acyl assignment needs a unique peak."""
    marker = MARKERS.get((family, form))
    diagnostic = ""
    if marker:
        mz, label = marker
        target = mz if mz > 0 else precursor + mz
        if any(abs(x - target) <= tolerance for x in masses):
            diagnostic = label
    chains = CHAIN.findall(name)
    if len(chains) < 2:
        return diagnostic, []
    result = []
    available = set(masses)
    for carbons, db in sorted(set(chains)):
        c, u = int(carbons), int(db)
        if not 2 <= c <= 48 or u >= c / 2:
            continue
        acid = 12 * c + (2 * c - 2 * u) * 1.00782503223 + 2 * 15.99491461957
        if family in {"PC", "PE", "PG", "PI", "PS", "PA"} and form.endswith("-"):
            expected = [acid - 1.007276467]
        elif family in {"TG", "DG"} and form == "[M+NH4]+":
            expected = [precursor - acid - 17.0265491]
        elif family in {"PC", "PE"} and form == "[M+H]+":
            expected = [precursor - acid, precursor - acid + 18.01056468]
        else:
            continue
        best = min(
            ((abs(x - target), x) for x in available for target in expected),
            default=None,
        )
        if best and best[0] <= tolerance:
            result.append(f"{c}:{u}")
            available.remove(best[1])
    return diagnostic, result


def compare(query, reference, tolerance):
    """Match root-intensity peaks one-to-one and expose each score component.

    Weight by sqrt(m/z). The reverse score ignores unmatched query peaks.
    Coverage counts the fraction of prepared product ions in the reference.
    """
    pairs = []
    start = 0
    for i, (x, a) in enumerate(query):
        while start < len(reference) and reference[start][0] < x - tolerance:
            start += 1
        for j in range(start, len(reference)):
            y, b = reference[j]
            if y > x + tolerance:
                break
            pairs.append((-a * b, abs(x - y), i, j))
    used, found = set(), set()
    dot = weighted = matched_norm = 0.0
    for negative, _, i, j in sorted(pairs):
        if i in used or j in found:
            continue
        used.add(i)
        found.add(j)
        x, a = query[i]
        y, _ = reference[j]
        dot -= negative
        weighted -= negative * math.sqrt(x * y)
        matched_norm += x * a * a
    if not used:
        return None
    nq = sum(x * a * a for x, a in query)
    nr = sum(y * b * b for y, b in reference)
    reverse = min(1.0, weighted / math.sqrt(matched_norm * nr))
    forward = min(1.0, weighted / math.sqrt(nq * nr))
    fraction = len(found) / len(reference)
    metrics = dict(
        cosine=min(1.0, dot),
        weighted=forward,
        reverse=reverse,
        coverage=fraction,
        matched=len(found),
        score=(3 * forward + 2 * reverse + fraction) / 6,
    )
    return metrics, [query[i][0] for i in used]


def search(db, feature, library, opts):
    """Score the entire compatible atlas window and retain the strongest leads."""
    mz = feature.get("mz")
    if type(mz) not in (int, float) or not 0 < mz < math.inf:
        return None
    library._select(feature)
    queries = {
        form: q[1] for form in library.selected if (q := library._query(feature, form))
    }
    if not queries:
        return None
    window = library.ppm * 1e-6
    refs = db.execute(
        "SELECT * FROM atlas WHERE precursor BETWEEN ? AND ?",
        (mz / (1 + window), mz / (1 - window)),
    )
    hits = []
    tested = 0
    for precursor, form, name, family, formula, key, packed in refs:
        if form not in queries:
            continue
        reference = _peaks(
            list(PAIR.iter_unpack(packed)), precursor, library.fragment_da
        )
        if not reference:
            continue
        tested += 1
        result = compare(queries[form], reference, library.fragment_da)
        if not result:
            continue
        metrics, masses = result
        marker, chains = _diagnostics(
            family, name, form, precursor, masses, library.fragment_da
        )
        passes = (
            metrics["matched"] >= library.min_fragments
            and metrics["cosine"] >= library.min_cosine
            and metrics["score"] >= opts["minLipidScore"]
            and metrics["coverage"] >= opts["minLipidCoverage"]
        )
        # A failed class marker must not be rescued by the combined score.
        if (family, form) in MARKERS and not marker:
            passes = False
        hits.append(
            dict(
                metrics,
                name=name,
                family=family,
                adduct=form,
                formula=formula,
                libraryKey=key,
                ppm=(mz / precursor - 1) * 1e6,
                diagnostic=marker,
                chains=chains,
                passes=passes,
            )
        )
    hits.sort(
        key=lambda h: (
            not h["passes"],
            -h["score"],
            -h["matched"],
            abs(h["ppm"]),
            h["name"],
        )
    )
    return dict(tested=tested, passed=sum(h["passes"] for h in hits), hits=hits[:KEEP])
