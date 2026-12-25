"""Local comparison of metabolite sets with auditable membership and denominators.

All filtering and grouping precedes hypothesis testing. The sample (or pair)
is the unit for score comparisons. Only the separate overrepresentation test
counts compounds/features. Neither statistic estimates pathway flux.
"""

import re
from collections import defaultdict
from functools import lru_cache

import numpy as np
from scipy import stats

from . import bundled
from .io import analysis_inputs
from .stats import _bh


def _crosswalk():
    """Leave missing mappings uncached so the next successful repair takes effect."""
    try:
        return _read_crosswalk()
    except OSError:
        return {}


@lru_cache(maxsize=1)
def _read_crosswalk():
    """Keep only unambiguous links within the verified ChEBI release."""
    from .reference import _read_index

    keys = defaultdict(set)
    for row in _read_index()[0]:
        if row["key"] and re.fullmatch("C[0-9]{5}", row["kegg"]):
            keys[row["key"]].add(row["kegg"])
    # Full InChIKey only. Neither an exact mass nor a shared connectivity
    # layer can disambiguate positional isomers or stereochemistry.
    return {k: next(iter(v)) for k, v in keys.items() if len(v) == 1}


def _candidate(f):
    hits = f.get("candidates", [])
    i = f.get("choice") or 0
    return hits[i] if isinstance(i, int) and 0 <= i < len(hits) else {}


def _label(f):
    """Mirror display() in the UI without using names to establish identity."""
    pin = f.get("reference") or {}
    if pin.get("name"):
        return {
            "name": pin["name"],
            "pin_method": pin.get("method") or "manual",
            "pin_source": pin.get("source") or "ChEBI",
            "pin_accession": pin.get("id"),
            "pin_score": pin.get("score"),
            "pin_score_type": ""
            if pin.get("score") is None
            else "confidence %"
            if pin.get("workflow") == "odds"
            else "points / 100",
        }
    hit = _candidate(f)
    name = hit.get("name") or hit.get("iupac") or hit.get("formula")
    preview = f.get("matchPreview") or {}
    if not name and preview.get("name"):
        return {"name": "? " + preview["name"], "preview_score": preview.get("score")}
    return {"name": name or f.get("annotation") or ""}


def _preferred_name(rows):
    """Choose one label for shared units, keeping individual labels in the audit."""
    names = [r for r in rows if r.get("name")]
    for r in names:
        if r.get("pin_method"):
            return r["name"]
    for r in names:
        if "preview_score" not in r:
            return r["name"]
    return names[0]["name"] if names else ""


def _identity(f, allow_pins):
    if (f.get("reference") or {}).get("kind") == "shared":
        return None, "MS² shared name has no exact structure assignment"
    c = _candidate(f)
    if c.get("warning") or (
        f.get("ranking") in ("Tied leaders", "Unresolved order")
        and f.get("choice") is None
    ):
        return None, "Conflicting or unresolved candidate"
    key = c.get("inchikey", "").upper()
    pin = f.get("reference") or {}
    pk = pin.get("inchikey", "").upper()
    if key and pk and pk != key:
        return None, "Candidate and pin disagree"
    if key:
        code = _crosswalk().get(key)
        return code, "Candidate key" if code else "No unique KEGG cross-reference"
    if allow_pins and pk:
        code = _crosswalk().get(pk)
        return (
            code,
            "Pinned hypothesis" if code else "Pin has no unique KEGG cross-reference",
        )
    return None, "Pin disabled" if pk else "No structure key"


def _catalog(kind, text):
    if kind == "panels":
        try:
            lines = (
                bundled.resolve("panels.tsv").read_text(encoding="utf-8").splitlines()
            )
        except OSError as error:
            raise ValueError(
                "Pathway panels unavailable. Run Auto-match with ChEBI and downloads enabled to restore them."
            ) from error
        return [
            (name, number, codes.split(), note)
            for name, number, codes, note in (line.split("\t") for line in lines)
        ]
    # Each custom library uses one identifier space so a compound cannot
    # enter the same set once as a KEGG compound and again as a peak.
    if len(text) > 300000:
        raise ValueError("Keep the custom library below 300,000 characters.")
    output = []
    names = set()
    for i, line in enumerate(text.lstrip("\ufeff").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        fields = [s.strip() for s in line.split("\t")]
        name = fields[0]
        if (
            len(fields) < 4
            or not fields[1]
            or not name
            or name in names
            or len(name) > 100
        ):
            raise ValueError(
                f"Line {i} needs a unique name, a description and at least two tab-separated IDs."
            )
        members = list(dict.fromkeys(fields[2:]))
        if len(members) < 2 or "" in members:
            raise ValueError(f"Check duplicate or missing IDs on line {i}.")
        if kind == "gmt" and any(not re.fullmatch(r"C\d{5}", k) for k in members):
            raise ValueError(
                f"Expected KEGG C numbers on line {i}. Choose Feature GMT for local IDs."
            )
        names.add(name)
        output.append((name, "", members, fields[1][:500]))
    if not 1 <= len(output) <= 250:
        raise ValueError("Paste 1–250 sets in GMT format. See the example.")
    return output


def _design(meta, opts):
    factor = opts.get("factor")
    method = opts.get("method", "Welch")
    if method not in ("Welch", "Paired", "Kruskal–Wallis"):
        raise ValueError("Choose a supported comparison.")
    if (
        not factor
        or not meta
        or any(not str(s.get(factor) or "").strip() for s in meta.values())
    ):
        raise ValueError("Choose a complete biological group column in Metadata.")
    levels = (
        sorted({s[factor] for s in meta.values()})
        if method == "Kruskal–Wallis"
        else opts.get("levels", [])
    )
    if (
        not 2 <= len(levels) <= 24
        or len(set(levels)) != len(levels)
        or (method != "Kruskal–Wallis" and len(levels) != 2)
    ):
        raise ValueError("Choose distinct groups. Up to 24 groups are supported.")
    groups = [[k for k, s in meta.items() if s[factor] == v] for v in levels]
    pair_ids = []
    if method == "Paired":
        field = opts.get("pair")

        def index(group):
            pairs = {}
            for key in group:
                label = str(meta[key].get(field) or "").strip()
                if (
                    label.casefold() in ("", "na", "n/a", "null", "nan")
                    or label in pairs
                ):
                    raise ValueError(
                        "Each subject needs one unique, nonempty ID in each group."
                    )
                pairs[label] = key
            return pairs

        a, b = map(index, groups)
        if a.keys() != b.keys():
            raise ValueError(
                "Subject IDs must match across groups. Resolve incomplete pairs in Metadata."
            )
        pair_ids = sorted(a)
        groups = [[g[k] for k in pair_ids] for g in (a, b)]
        # Never silently reuse an animal under two different pairing labels.
        rats = set()
        for x, y in zip(*groups):
            ids = {str(meta[s].get("rat_id") or "").strip() for s in (x, y)}
            ids.discard("")
            if len(ids) > 1 or rats.intersection(ids):
                raise ValueError(
                    "Pair labels conflict with rat_id. Check subject identities."
                )
            rats.update(ids)
    counts = list(map(len, groups))
    if min(counts) < (5 if method == "Kruskal–Wallis" else 3):
        raise ValueError(
            "Use at least three per group or three pairs. Kruskal–Wallis needs five per group."
        )
    return levels, counts, [k for group in groups for k in group], pair_ids


def _tests(matrix, counts, method):
    """Vectorized two-sided tests. Untestable scores count as p=1 for BH."""
    groups = np.split(matrix, np.cumsum(counts)[:-1], axis=0)
    means = np.asarray([g.mean(axis=0) for g in groups])
    results = [
        {
            "means": m.tolist(),
            "delta": None,
            "low": None,
            "high": None,
            "p": None,
            "q": None,
        }
        for m in means.T
    ]
    if method == "Kruskal–Wallis":
        # Vectorized, tie-corrected rank sum statistic across features.
        ranks = stats.rankdata(matrix, axis=0)
        n = len(ranks)
        rank_groups = np.split(ranks, np.cumsum(counts)[:-1], axis=0)
        between = sum(len(g) * (g.mean(axis=0) - (n + 1) / 2) ** 2 for g in rank_groups)
        total = ((ranks - (n + 1) / 2) ** 2).sum(axis=0)
        valid = total > 1e-12
        h = (n - 1) * between / np.where(valid, total, 1)
        p = stats.chi2.sf(h, len(counts) - 1)
        for row, x in zip(results, h):
            row["H"] = float(x)
    else:
        delta = means[1] - means[0]
        a, b = groups
        if method == "Paired":
            se = (b - a).std(axis=0, ddof=1) / np.sqrt(len(a))
            df = len(a) - 1
        else:
            va, vb = [g.var(axis=0, ddof=1) / len(g) for g in groups]
            se = np.sqrt(va + vb)
            denominator = va**2 / (len(a) - 1) + vb**2 / (len(b) - 1)
            df = (va + vb) ** 2 / np.where(denominator > 0, denominator, 1)
        valid = se > 1e-12
        p = 2 * stats.t.sf(abs(delta) / np.where(valid, se, 1), df)
        radius = stats.t.ppf(0.975, df) * se
        for row, change, width, ok in zip(results, delta, radius, valid):
            row["delta"] = float(change)
            if ok:
                row.update(low=float(change - width), high=float(change + width))
    valid = valid & np.isfinite(p)
    for row, x, q, ok in zip(results, p, _bh(np.where(valid, p, 1)), valid):
        if ok:
            row.update(p=float(x), q=q)
    return results


def _modules(matrix, kind, k, progress):
    """Learn similar profiles without using the group labels or p-values."""
    if not 2 <= k <= 24 or k >= matrix.shape[1]:
        raise ValueError("Choose 2–24 groups and fewer groups than varying features.")
    if kind == "tree":
        from scipy.cluster.hierarchy import cut_tree, linkage

        if matrix.shape[1] > 3500:
            raise ValueError(
                "For more than 3,500 features use the neural map to limit distance-matrix memory."
            )
        ranks = stats.rankdata(matrix, axis=0)
        tree = linkage(ranks.T, method="average", metric="correlation")
        return cut_tree(tree, n_clusters=k).ravel()
    # A one-dimensional batch Kohonen network. Adjacent prototypes share
    # updates early on. Bounded deterministic training keeps wide data cheap.
    x = matrix.T
    rng = np.random.default_rng(42)
    train = x[rng.choice(len(x), min(len(x), 2048), replace=False)]
    w = train[:k].copy()
    distance = (np.arange(k)[:, None] - np.arange(k)) ** 2
    for epoch, sigma in enumerate(np.geomspace(max(1.5, k / 3), 0.42, 24)):
        if epoch % 3 == 0:
            progress(
                30 + epoch,
                "Learning profile neighborhoods · pass " + str(epoch + 1) + " of 24",
            )
        winner = np.argmax(train @ w.T, axis=1)
        # Accumulate by winner, then share updates over nearby map units.
        sums = np.zeros_like(w)
        np.add.at(sums, winner, train)
        w = np.exp(-distance / (2 * sigma**2)) @ sums
        w /= np.maximum(np.linalg.norm(w, axis=1, keepdims=True), 1e-12)
    return np.argmax(x @ w.T, axis=1)


def run(project, mode, opts, progress=lambda *_: None):
    """Compare predefined or discovered sets on the same eligible samples."""
    kind = opts.get("kind", "panels")
    method = opts.get("method", "Welch")
    scale = opts.get("scale", "Standardized")
    minimum = int(opts.get("min", 2))
    alpha = float(opts.get("alpha", 0.05))
    if kind not in ("panels", "gmt", "ids", "blocks", "tree", "som"):
        raise ValueError("Choose a supported grouping method.")
    if (
        not 2 <= minimum <= 100
        or not 0 < alpha <= 1
        or scale not in ("Standardized", "Log area")
    ):
        raise ValueError("Check score units, minimum membership and q threshold.")
    features, meta = analysis_inputs(project, mode, paired=method == "Paired")
    levels, counts, ids, pairs = _design(meta, opts)
    if len(ids) > 2000 or len(features) > 50000 or len(features) * len(ids) > 5_000_000:
        raise ValueError(
            "Select up to 2,000 samples, 50,000 features and 5 million areas."
        )
    if not features or any(f["areas"].keys() != meta.keys() for f in features):
        raise ValueError("Check that all aligned areas match your sample sheet.")
    progress(9, "Checking sample coverage and biological groups")
    raw = np.array([[f["areas"][k] for k in ids] for f in features], float)
    if np.isinf(raw).any() or np.any(raw < 0):
        raise ValueError("Resolve negative or infinite areas before comparison.")
    complete = np.isfinite(raw).all(axis=1)
    valid = complete & (np.ptp(np.log2(1 + raw), axis=1) > 1e-10)
    compound = kind in ("panels", "gmt")
    if compound and not _crosswalk():
        raise ValueError(
            "ChEBI mappings unavailable. Run Auto-match with ChEBI and downloads enabled or choose Feature GMT."
        )
    progress(
        16, "Matching structure keys" if compound else "Reading feature membership"
    )
    mapping = []
    buckets = defaultdict(list)
    for i, f in enumerate(features):
        code, reason = (None, "")
        if not valid[i]:
            reason = "Constant" if complete[i] else "Missing area"
        elif f.get("status") == "Exclude":
            reason = "Excluded in review"
        elif compound:
            code, reason = _identity(f, opts.get("pins", False))
        else:
            code, reason = f["id"], "Feature ID"
        if code:
            buckets[code].append(i)
        mapping.append(
            {
                "id": f["id"],
                "key": f["key"],
                **_label(f),
                "unit": code,
                "reason": reason,
            }
        )
    if not buckets:
        if compound:
            raise ValueError(
                "No complete, uniquely mapped candidates. Check full InChIKeys or try Blocks, Feature GMT or the neural map."
            )
        raise ValueError(
            "No complete varying features. Check your selected groups and missing areas."
        )
    units = list(buckets)
    positions = {u: i for i, u in enumerate(units)}
    # Replicate candidate ions are a single observation per compound per sample.
    # Keep every source ID in the audit even after aggregation.
    log = np.log2(1 + raw)
    matrix = np.vstack(
        [
            np.median(log[idx], axis=0) if len(idx) > 1 else log[idx[0]]
            for idx in buckets.values()
        ]
    ).T
    nonconstant = matrix.std(axis=0, ddof=1) > 1e-12
    if not nonconstant.all():
        rejected = {u for u, keep in zip(units, nonconstant) if not keep}
        for item in mapping:
            if item["unit"] in rejected:
                item.update(unit=None, reason="Constant after collapsing ions")
        matrix = matrix[:, nonconstant]
        units = [u for u in units if u not in rejected]
        positions = {u: i for i, u in enumerate(units)}
    if not units:
        raise ValueError(
            "No varying compound profiles after collapsing duplicate ions."
        )
    z = (matrix - matrix.mean(axis=0)) / matrix.std(axis=0, ddof=1)
    progress(27, "Constructing sets before testing")
    if kind in ("tree", "som", "blocks"):
        sets = defaultdict(list)
        if kind == "blocks":
            for u in units:
                f = features[buckets[u][0]]
                name = (f.get("block") or {}).get("name") or opts.get(
                    "families", {}
                ).get(f["key"])
                if name:
                    sets[name].append(u)
        else:
            labels = _modules(z, kind, int(opts.get("k", 6)), progress)
            for u, label in zip(units, labels):
                sets[
                    ("Profile" if kind == "tree" else "Neuron") + f" {label + 1:02}"
                ].append(u)
        if not sets:
            raise ValueError(
                "Assign molecular families or custom blocks first, or learn groups from the area matrix."
            )
        if len(sets) > 1000:
            raise ValueError(
                "Combine sparse categories into at most 1,000 named blocks."
            )
        catalog = [(name, "", members, "") for name, members in sorted(sets.items())]
    else:
        catalog = _catalog(kind, opts.get("gmt", ""))
    progress(57, "Comparing individual profiles and correcting member tests")
    members = _tests(matrix, counts, method)
    for u, r in zip(units, members):
        src = [mapping[i] for i in buckets[u]]
        r.update(
            unit=u,
            ids=[f["id"] for f in src],
            name=_preferred_name(src) or u,
            keys=[f["key"] for f in src],
            evidence=", ".join(sorted({f["reason"] for f in src})),
        )
    # The ORA universe is every testable unit, including eligible units that
    # fall outside every panel. It is never the entire external database.
    tested = sum(r["q"] is not None for r in members)
    is_hit = np.array([r["q"] is not None and r["q"] < alpha for r in members])
    hits = int(is_hit.sum())
    selected = z if scale == "Standardized" else matrix
    results = []
    scores = []
    eligible = []
    enriched = []
    progress(68, "Calculating sample scores and membership coverage")
    for name, map_id, expected, context in catalog:
        ix = [positions[k] for k in expected if k in positions]
        row = {
            "name": name,
            "map": map_id,
            "context": context,
            "expected": len(expected),
            "indices": ix,
            "absent": [u for u in expected if u not in positions],
            "size": len(ix),
            "hits": int(is_hit[ix].sum()),
            "tested": sum(members[i]["q"] is not None for i in ix),
            "q": None,
            "p": None,
            "delta": None,
            "low": None,
            "high": None,
            "ora": None,
            "oraQ": None,
            "loo": None,
            "scores": [],
            "means": [],
            "coherence": None,
        }
        results.append(row)
        if len(ix) < minimum:
            continue
        eligible.append(row)
        scores.append(selected[:, ix].mean(axis=1))
        # Average pairwise correlation from the norm of the mean avoids
        # materializing a quadratic member-by-member correlation matrix.
        n = len(ix)
        row["coherence"] = float((n * z[:, ix].mean(axis=1).var(ddof=1) - 1) / (n - 1))
        if minimum <= row["tested"] < tested and 0 < hits < tested:
            row["ora"] = float(
                stats.hypergeom.sf(row["hits"] - 1, tested, hits, row["tested"])
            )
            enriched.append(row)
    if eligible:
        progress(81, "Comparing sample scores and adjusting across eligible sets")
        comparisons = _tests(np.column_stack(scores), counts, method)
        for row, values, test in zip(eligible, scores, comparisons):
            row.update(**test, scores=values.tolist())
            if method != "Kruskal–Wallis":
                # Directional sensitivity, not a resampled p-value.
                x = selected[:, row["indices"]]
                delta = x[counts[0] :].mean(0) - x[: counts[0]].mean(0)
                changes = (delta.sum() - delta) / (len(delta) - 1)
                row["loo"] = [float(changes.min()), float(changes.max())]
        for row, q in zip(enriched, _bh([r["ora"] for r in enriched])):
            row["oraQ"] = q
    progress(95, "Preparing interpretation checks and the mapping audit")
    results.sort(
        key=lambda r: (r["q"] if r["q"] is not None else 2, -r["size"], r["name"])
    )
    return {
        "kind": kind,
        "scale": scale,
        "method": method,
        "levels": levels,
        "counts": counts,
        "ids": ids,
        "pairs": pairs,
        "omitted": len(meta) - len(ids),
        "factor": opts["factor"],
        "alpha": alpha,
        "minimum": minimum,
        "source": "Retained · processed"
        if project.get("processing", {}).get(mode)
        else "Original",
        "members": members,
        "mapping": mapping,
        "results": results,
        "eligible": len(eligible),
        "tested": tested,
        "hits": hits,
        "matched": sum(m["unit"] is not None for m in mapping),
        "compound": compound,
        "settings": {k: v for k, v in opts.items() if k != "families"},
    }
