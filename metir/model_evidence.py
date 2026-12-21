"""Local MS² model evidence. Keep neighboring spectra separate from identities."""

from collections import OrderedDict
from hashlib import sha256
import json
import math
from threading import Lock

from .match_library import _identity

# Only recent, successful model outputs are kept in memory. A changed spectrum,
# candidate set, model, polarity or search parameter invalidates the cache key.
_CACHE = OrderedDict()
_LOCK = Lock()
_MAX_ENTRIES = 6000
_NAMES = {"ms2query": "MS2Query", "mist": "MIST"}


def _similarity(hit):
    """Reject missing, nonfinite and unbounded model outputs."""
    score = hit.get("score")
    return type(score) in (float, int) and 0 <= score <= 1


def _search(tool, name, scans, mode, opts, info, progress):
    """Batch uncached spectra. Never reuse an earlier result based on ID alone."""
    cfg = (
        {"ms2queryTopK": opts["ms2queryTopK"]}
        if name == "ms2query"
        else {
            "ppm": opts.get("ppm", 5),
            "fragmentPpm": opts["mistFragmentPpm"],
            "minPeaks": opts["mistMinPeaks"],
            "instrument": opts["mistInstrument"],
        }
    )
    prefix = [name, mode, info["version"], info.get("record"), cfg]
    keys = {
        key: sha256(
            json.dumps(
                [prefix, scan], sort_keys=True, allow_nan=False, separators=(",", ":")
            ).encode()
        ).digest()
        for key, scan in scans.items()
    }
    hits = {}
    with _LOCK:
        for key, digest in keys.items():
            if digest in _CACHE:
                hits[key] = _CACHE[digest]
                _CACHE.move_to_end(digest)
    missing = {key: scan for key, scan in scans.items() if key not in hits}
    cached = len(hits)
    stats, warnings = {}, []
    if missing:
        result = tool.search(missing, mode, cfg, progress)
        stats, warnings = result["stats"], result.get("warnings", [])
        for key in missing:
            rows = [r for r in result["hits"].get(key, []) if _similarity(r)]
            hits[key] = rows
            # Keep memory bounded even for very large isomer families.
            if len(rows) <= 128:
                with _LOCK:
                    _CACHE[keys[key]] = rows
                    while len(_CACHE) > _MAX_ENTRIES:
                        _CACHE.popitem(last=False)
    stats.update(
        requested=len(scans),
        cached=cached,
        matched=sum(bool(h) for h in hits.values()),
        hits=sum(map(len, hits.values())),
        version=info["version"],
        mode=mode,
    )
    return {k: v for k, v in hits.items() if v}, stats, warnings


class Models:
    """Scope both optional models to the same measured scans as library search."""

    def __init__(self, library, selected, mode, opts, desktop, warnings):
        self.opts, self.library, self.mode = opts, library, mode
        self.warnings = warnings
        self.summary, self.records, self.evidence = {}, {}, {}
        self.scans = {}
        self.ready = {}
        for name, label in _NAMES.items():
            if not opts[name]:
                continue
            if not desktop:
                self.summary[name] = dict(
                    reason=f"Run {label} from the local desktop app."
                )
                continue
            if name == "ms2query":
                from . import ms2query_tool as tool
            else:
                from . import mist_tool as tool
            info = tool.status(mode)
            if info.get("installed") and info.get("available", True):
                self.ready[name] = tool, info
            else:
                reason = (
                    info.get("reason") or f"Install {label} for {mode} in SIRIUS & MS²."
                )
                self.summary[name] = dict(reason=reason)
                if opts.get("requireModel") == name:
                    raise ValueError(reason)
                if name == "mist":
                    warnings.append(reason)
        if self.ready:
            keys = {f["key"] for f in selected}
            self.scans = {k: s for k, s in library.query_spectra().items() if k in keys}

    def run(self, name, scans, progress):
        """Keep an optional model outage visible without invalidating other evidence."""
        if name not in self.ready:
            return {}
        tool, info = self.ready[name]
        if not scans:
            message = (
                "No compatible measured spectra"
                + (" with candidate structures" if name == "mist" else "")
                + " in this scope."
            )
            self.summary[name] = dict(reason=message)
            return {}
        try:
            hits, stats, warnings = _search(
                tool, name, scans, self.mode, self.opts, info, progress
            )
        except InterruptedError:
            raise
        except (ValueError, OSError) as exc:
            if self.opts.get("requireModel") == name:
                raise
            message = f"{_NAMES[name]} unavailable. {exc}"
            self.summary[name] = dict(reason=message)
            self.warnings.append(message)
            return {}
        self.summary[name] = dict(stats=stats, record=info.get("record"))
        self.warnings.extend(f"{_NAMES[name]} · {message}" for message in warnings)
        return hits

    def query(self, ppm, progress):
        """A neighbor needs a consistent full structure, ion form and precursor.

        The measured feature must independently match theoretical m/z in
        automatch._records. Never use a neighbor's name as identity evidence.
        """
        hits = self.run("ms2query", self.scans, progress)
        if "ms2query" not in self.ready:
            return
        review = {}
        for key, rows in hits.items():
            scan = self.scans[key]
            for hit in sorted(rows, key=lambda h: -h["score"]):
                label = {
                    k: hit.get(k)
                    for k in (
                        "name",
                        "key",
                        "score",
                        "referenceMz",
                        "rank",
                        "adduct",
                        "accession",
                        "chemicalClass",
                        "smiles",
                    )
                }
                review.setdefault(key, []).append(label)
                label["reason"] = "Below the MS2Query threshold"
                if hit["score"] < self.opts["minQueryScore"]:
                    continue
                precursor = hit.get("referenceMz")
                label["reason"] = "Analog only · different or missing precursor m/z"
                if (
                    type(precursor) not in (float, int)
                    or not math.isfinite(precursor)
                    or precursor <= 0
                    or abs(1 - scan["mz"] / precursor) * 1e6 > ppm
                ):
                    continue
                label["reason"] = (
                    "Analog only · check the reference structure and ion form"
                )
                try:
                    form = self.library._form(hit)
                    # Missing ion form is acceptable only if reported in the scan.
                    form = form or scan["adduct"]
                    if form not in self.library.selected or (
                        scan["adduct"] and form != scan["adduct"]
                    ):
                        continue
                    ident = str(hit.get("key") or "").upper()
                    if len(ident) != 27:
                        continue
                    full, rec = _identity(
                        {
                            "inchikey": ident,
                            "smiles": hit.get("smiles"),
                            "name": hit.get("name"),
                        },
                        "MS2Query",
                    )
                except ValueError:
                    continue
                if not rec:
                    continue
                theory = self.library._theory(rec["mass"], form)
                measured = self.library._features[key]["mz"]
                if abs(1 - measured / theory) * 1e6 > ppm:
                    label["reason"] = "Analog only · inconsistent theoretical m/z"
                    continue
                label["reason"] = "Compatible candidate · verify identity"
                self.records.setdefault(key, {}).setdefault((full, form), rec)
                self.evidence.setdefault(
                    ("ms2query", key, full, form),
                    dict(
                        status="support",
                        strength=hit["score"],
                        score=hit["score"],
                        referenceMz=precursor,
                        accession=hit.get("accession"),
                        detail=f"MS2Query {hit['score']:.3f} · reference m/z {precursor:.5f} · {form}. "
                        "Full reference key and precursor agree. The model score measures similarity.",
                    ),
                )
        self.summary["ms2query"]["neighbors"] = review

    def fingerprints(self, records, progress):
        """Rerank only mass-compatible structures with a measured positive scan."""
        if "mist" not in self.ready:
            return
        scans = {}
        for key, candidates in records.items():
            scan = self.scans[key]
            rows = [
                dict(
                    key=r["key"],
                    name=r["name"],
                    formula=r["formula"],
                    smiles=r["smiles"],
                    adduct=form,
                )
                for r, form, _, _ in candidates
                if r.get("smiles") and (not scan["adduct"] or scan["adduct"] == form)
            ]
            if rows:
                scans[key] = dict(scan, candidates=rows)
        hits = self.run("mist", scans, progress)
        for key, rows in hits.items():
            for hit in rows:
                score = hit["score"]
                passed = score >= self.opts["minMistScore"]
                self.evidence[("mist", key, hit["key"], hit["adduct"])] = dict(
                    status="support" if passed else "neutral",
                    strength=score if passed else 0,
                    score=score,
                    rank=hit.get("rank"),
                    assigned=hit.get("assigned"),
                    detail=f"MIST fingerprint cosine {score:.3f} · minimum {self.opts['minMistScore']:g}. "
                    + (
                        f"{hit['assigned']} assigned fragments. "
                        if hit.get("assigned")
                        else ""
                    )
                    + "The fingerprint cannot resolve stereochemistry.",
                )

    def evaluate(self, feature, record, form):
        """Missing or incompatible model coverage earns no positive or negative vote."""
        result = {}
        for name in _NAMES:
            if not self.opts[name]:
                continue
            entry = self.evidence.get((name, feature["key"], record["key"], form))
            info = self.summary.get(name, {})
            if entry:
                result[name] = entry
            elif name == "ms2query" and feature["key"] in info.get("neighbors", {}):
                result[name] = dict(
                    status="neutral",
                    detail="No qualifying MS2Query neighbor agrees with this structure and ion form. Review the neighbors separately.",
                )
            else:
                result[name] = dict(
                    status="missing",
                    detail=info.get("reason")
                    or (
                        "No compatible measured MS² spectrum."
                        if feature["key"] not in self.scans
                        else f"No usable {_NAMES[name]} result for this candidate."
                    ),
                )
        return result
