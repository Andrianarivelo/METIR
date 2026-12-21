"""Local MS² model evidence. Keep neighboring spectra separate from identities."""

from collections import defaultdict, OrderedDict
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


def _oversized_ion(tool, key, scan, mode, cfg, progress):
    """Reunite one exceptionally large ion before comparing any MIST scores.

    The worker has a per-request memory bound. Each prediction depends on
    the spectrum, formula and adduct, so splitting the structure list is safe.
    Never keep a partial family when a worker fails or a user cancels.
    """
    candidates = scan["candidates"]
    limit = tool.MAX_CANDIDATES
    hits, warnings, stats = [], [], defaultdict(int)
    for start in range(0, len(candidates), limit):
        subset = candidates[start : start + limit]

        def part(n, msg):
            progress((100 * start + len(subset) * n) / len(candidates), msg)

        result = tool.search({key: dict(scan, candidates=subset)}, mode, cfg, part)
        hits.extend(result["hits"].get(key, []))
        warnings.extend(result.get("warnings", []))
        for field, value in result["stats"].items():
            if type(value) is int:
                stats[field] += value
    hits.sort(key=lambda hit: (-hit["score"], hit["key"], hit["adduct"]))
    for i, hit in enumerate(hits):
        hit["rank"] = (
            hits[i - 1]["rank"] if i and hit["score"] == hits[i - 1]["score"] else i + 1
        )
    stats.update(scans=1, scored=int(bool(hits)))
    return dict(hits={key: hits}, stats=dict(stats), warnings=warnings)


def _search(tool, name, scans, mode, opts, info, progress, cache=None):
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
    # Disk cache lives under the local desktop library only. Its keys bind
    # every model input, including full MIST candidate families. Recompute
    # evidence, thresholds, rivals and all decisions from these raw outputs.
    if cache is not None:
        hits.update(cache.read({k: v for k, v in keys.items() if k not in hits}))
    missing = {key: scan for key, scan in scans.items() if key not in hits}
    cached = len(hits)
    if cached and progress:
        progress(0, f"Reusing {cached:,} verified {_NAMES[name]} inputs locally")
    stats, warnings = {}, []
    if missing:
        key, first = next(iter(missing.items()))
        if (
            name == "mist"
            and len(missing) == 1
            and len(first["candidates"]) > tool.MAX_CANDIDATES
        ):
            result = _oversized_ion(tool, key, first, mode, cfg, progress)
        else:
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
        if cache is not None:
            cache.write((keys[key], hits[key]) for key in missing)
    stats.update(
        requested=len(scans),
        cached=cached,
        matched=sum(bool(h) for h in hits.values()),
        hits=sum(map(len, hits.values())),
        version=info["version"],
        mode=mode,
    )
    return {k: v for k, v in hits.items() if v}, stats, warnings


def _competitors(rows):
    """Find the best different connectivity within each formula and adduct.

    The model predicts a different fingerprint for each formula/ion pair.
    Keep just the first two distinct maxima per pair for linear-time lookups.
    Never count another stereochemical label as an independent alternative.
    """
    groups = defaultdict(dict)
    for hit in rows:
        group = groups[hit.get("formula"), hit["adduct"]]
        connectivity = hit["key"][:14]
        group[connectivity] = max(group.get(connectivity, 0), hit["score"])
    return {
        group: sorted(scores.items(), key=lambda item: -item[1])[:2]
        for group, scores in groups.items()
    }


class Models:
    """Scope the spectral models to the measured scans used by library search."""

    def __init__(self, library, selected, mode, opts, desktop, warnings):
        self.opts, self.library, self.mode = opts, library, mode
        self.warnings = warnings
        self.summary, self.records, self.evidence = {}, {}, {}
        self.mist_checks = {}
        self.scans = {}
        self.ready = {}
        self.install_mist = None
        self.cache = None
        for name, label in _NAMES.items():
            if not opts[name]:
                continue
            if name == "mist" and mode != "POS":
                self.summary[name] = dict(reason="MIST supports positive ions only.")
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
            elif (
                name == "mist"
                and info["available"]
                and opts.get("autoDownload") is True
            ):
                # Defer setup until we find a measured query AND a structure.
                self.install_mist = tool, info
            else:
                reason = (
                    info.get("reason") or f"Install {label} for {mode} in SIRIUS & MS²."
                )
                self.summary[name] = dict(reason=reason)
                if opts.get("requireModel") == name:
                    raise ValueError(reason)
                if name == "mist" or opts.get("workflow") == "classic":
                    warnings.append(reason)
        # A missing model must never cause a measured POS ion to be treated
        # as a report-only hit and silently bypass the fingerprint check.
        if self.ready or mode == "POS":
            keys = {f["key"] for f in selected}
            self.scans = library.query_spectra(keys)
        self.prepare_mist = "mist" in self.ready or self.install_mist is not None

    def run(self, name, scans, progress):
        """Report model failures explicitly and retain other evidence for review."""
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
                tool, name, scans, self.mode, self.opts, info, progress, self.cache
            )
        except InterruptedError:
            raise
        except (ValueError, OSError) as exc:
            if self.opts.get("requireModel") == name:
                raise
            message = f"{_NAMES[name]} unavailable. {exc}"
            self.summary.setdefault(name, {})["reason"] = message
            self.warnings.append(message)
            return {}
        previous = self.summary.get(name, {})
        if name == "mist":
            # Aggregate work and coverage over all complete feature batches.
            stats["batches"] = 1
            for field, value in previous.get("stats", {}).items():
                if type(value) is int:
                    stats[field] = stats.get(field, 0) + value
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
        if not self.prepare_mist:
            return
        from .mist_worker import IONS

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
                if r.get("smiles")
                and form in IONS
                and (not scan["adduct"] or scan["adduct"] == form)
            ]
            if rows:
                scans[key] = dict(scan, candidates=rows)
        if not scans:
            self.summary.setdefault(
                "mist",
                dict(
                    reason="No compatible measured positive spectra with candidate structures in this scope."
                ),
            )
            return
        installing = self.install_mist is not None
        if installing:
            tool, info = self.install_mist
            self.install_mist = None
            # Only the version goes to the local installer. It downloads
            # pinned public artifacts, separately from offline inference.
            try:
                installed = tool.install(
                    self.mode,
                    {"confirm": info["version"]},
                    lambda n, msg: progress(0.65 * n, msg),
                )
            except InterruptedError:
                raise
            except (OSError, ValueError) as exc:
                if self.opts.get("requireModel") == "mist":
                    raise
                message = f"MIST setup failed. {exc}"
                self.summary["mist"] = dict(reason=message)
                self.prepare_mist = False
                self.warnings.append(message)
                return
            self.ready["mist"] = tool, installed

        def inference(n, msg):
            """Keep setup and worker progress in one monotone interval."""
            progress(65 + 0.35 * n if installing else n, msg)

        hits = self.run("mist", scans, inference)
        for key, rows in hits.items():
            groups = _competitors(rows)
            for hit in rows:
                score = hit["score"]
                assigned = hit.get("assigned", 0)
                passed = (
                    score >= self.opts["minMistScore"]
                    and assigned >= self.opts["mistMinPeaks"]
                )
                others = groups[hit.get("formula"), hit["adduct"]]
                rival = next((s for c, s in others if c != hit["key"][:14]), None)
                gap = score - rival if rival is not None else None
                separated = gap is not None and gap + 1e-12 >= self.opts["mistMargin"]
                comparison = (
                    "No scored same-formula competitor with different connectivity."
                    if gap is None
                    else f"Cosine lead {gap:+.3f} over the best other connectivity for this formula and ion. Required lead {self.opts['mistMargin']:g}."
                )
                self.mist_checks[("mist", key, hit["key"], hit["adduct"])] = dict(
                    measured=True,
                    status="support" if passed else "neutral",
                    strength=score if passed else 0,
                    score=score,
                    rank=hit.get("rank"),
                    assigned=assigned,
                    rival=rival,
                    gap=gap,
                    separated=separated,
                    detail=f"MIST fingerprint cosine {score:.3f} · minimum {self.opts['minMistScore']:g}. "
                    f"{assigned} assigned fragments. {comparison} The fingerprint cannot resolve stereochemistry.",
                )

    def evaluate(self, feature, record, form):
        """Missing or incompatible model coverage earns no positive or negative vote."""
        result = {}
        for name in _NAMES:
            if not self.opts[name]:
                continue
            entries = self.mist_checks if name == "mist" else self.evidence
            entry = entries.get((name, feature["key"], record["key"], form))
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
                if name == "mist":
                    result[name]["measured"] = (
                        self.mode == "POS" and feature["key"] in self.scans
                    )
        return result
