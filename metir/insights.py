"""Two-group sensitivity analyses on the current biological matrix.

Abundance, detection, within-design association and chemical class enrichment
answer different questions. Each has its own testing family. None replaces the
global ASCA+ effects. The project is read only and source areas stay intact.
"""

from collections import Counter
from functools import lru_cache

import numpy as np
from scipy.stats import fisher_exact, rankdata, t

from .io import analysis_inputs
from .stats import _bh


def _design(samples, group, block, order):
    """A group coefficient adjusted for additive stratum and acquisition drift."""
    n = len(samples)
    columns = [np.ones(n), group]
    if block:
        labels = [s.get(block) for s in samples]
        if not all(labels) or not 2 <= len(set(labels)) <= 12:
            raise ValueError("Adjustment requires 2–12 populated levels.")
        columns.extend(np.array(labels) == v for v in sorted(set(labels))[1:])
    if order:
        try:
            seq = np.array([float(s.get("injection_order", "")) for s in samples])
        except (ValueError, TypeError):
            raise ValueError(
                "Fill original injection numbers to adjust for drift."
            ) from None
        if (
            not np.isfinite(seq).all()
            or np.any(seq <= 0)
            or np.any(seq % 1)
            or len(set(seq)) != n
        ):
            raise ValueError("Use unique, positive integer injection numbers.")
        columns.append((seq - seq.mean()) / seq.std())
    x = np.column_stack(columns)
    if np.linalg.matrix_rank(x) != x.shape[1] or n - x.shape[1] < 3:
        raise ValueError(
            "Adjustment is confounded or unreplicated. Inspect the group design and injection order."
        )
    pinv = np.linalg.pinv(x)
    h = (x * pinv.T).sum(axis=1)
    if max(h) >= 1 - 1e-8:
        raise ValueError(
            "An observation has no replication in this design. Check sparse strata."
        )
    return x, pinv, h


def _effects(y, x, pinv, h):
    """HC3 sandwich standard errors protect against unequal residual variances."""
    coef = pinv @ y
    residual = y - x @ coef
    se = np.sqrt(((pinv[1] / (1 - h)) ** 2) @ (residual**2))
    df = len(y) - len(coef)
    valid = se > 1e-10
    p = np.ones(y.shape[1])
    p[valid] = 2 * t.sf(abs(coef[1, valid] / se[valid]), df)
    width = t.ppf(0.975, df) * se
    rows = []
    for j, q in enumerate(_bh(p)):
        delta = float(coef[1, j])
        row = dict(
            delta=delta, mean=float(y[:, j].mean()), low=None, high=None, p=None, q=None
        )
        if valid[j]:
            row.update(
                low=float(delta - width[j]),
                high=float(delta + width[j]),
                p=float(p[j]),
                q=q,
            )
        rows.append(row)
    return rows


@lru_cache(maxsize=16384)
def _fisher(a, b, c, d, alternative="two-sided"):
    # Counts often repeat over thousands of ions.
    return float(fisher_exact([[a, b], [c, d]], alternative=alternative).pvalue)


def _detection(raw, group, features):
    """Treat absent and zero as undetected, keeping the full group denominators."""
    a, b = [(raw[group == k] > 0).sum(axis=0) for k in (0, 1)]
    na, nb = map(int, np.bincount(group))
    ps = [_fisher(int(i), na - int(i), int(j), nb - int(j)) for i, j in zip(a, b)]
    return [
        dict(
            key=f["key"],
            a=int(a[i]),
            b=int(b[i]),
            change=float(b[i] / nb - a[i] / na),
            p=ps[i],
            q=q,
        )
        for i, (f, q) in enumerate(zip(features, _bh(ps)))
    ]


def _enrichment(rows):
    """Condition on tested, class-assigned features. Never use mass-only hits."""
    labels = [r["family"] for r in rows if r["family"] and r["q"] is not None]
    hits = [
        r["family"]
        for r in rows
        if r["family"] and r["q"] is not None and r["q"] < 0.05
    ]
    groups = []
    hit_counts, totals = Counter(hits), Counter(labels)
    for name in sorted(totals):
        k, n = hit_counts[name], totals[name]
        other = len(hits) - k
        prob = _fisher(k, n - k, other, len(labels) - n - other, "greater")
        groups.append(dict(family=name, hits=k, size=n, p=prob))
    for row, q in zip(groups, _bh([r["p"] for r in groups])):
        row["q"] = q
    return dict(
        total=len(labels), hits=len(hits), rows=sorted(groups, key=lambda r: r["p"])
    )


def _association(y, keys, x, pinv, anchor=None, score=None):
    """Correlate residual ranks with an ion or a continuous sample measure."""
    ranks = rankdata(y, axis=0)
    centered = ranks - x @ (pinv @ ranks)
    norms = np.linalg.norm(centered, axis=0)
    valid = np.flatnonzero(norms > 1e-9)
    if score is not None:
        target = rankdata(score)
        target -= x @ (pinv @ target)
    else:
        pos = keys.index(anchor)
        target = centered[:, pos]
        valid = valid[valid != pos]
    length = np.linalg.norm(target)
    if length < 1e-9:
        return []
    rho = np.clip((target @ centered[:, valid]) / (length * norms[valid]), -1, 1)
    df = len(y) - x.shape[1] - 1
    p = 2 * t.sf(abs(rho) * np.sqrt(df / np.maximum(1e-16, 1 - rho**2)), df)
    rows = [
        dict(key=keys[j], rho=float(rho[i]), p=float(p[i]), q=q)
        for i, (j, q) in enumerate(zip(valid, _bh(p)))
    ]
    return sorted(rows, key=lambda r: -abs(r["rho"]))


def _scores(y, keys, samples, group, options):
    """Restrict the score fit only to measured scores. Do not impute animal behavior."""
    from .io import number

    name = options["score"]
    try:
        values = [number(s.get(name)) for s in samples]
    except ValueError:
        return dict(
            field=name,
            reason="Use numeric scores with empty cells for missing observations.",
        )
    observed = [i for i, v in enumerate(values) if v is not None]
    sub = group[observed]
    result = dict(field=name, values=values, n=len(observed))
    if min(np.bincount(sub, minlength=2)) < 3:
        return dict(
            **result, reason="At least three measured scores per group are needed."
        )
    try:
        x, pinv, _ = _design(
            [samples[i] for i in observed],
            sub,
            options.get("block", ""),
            options.get("order"),
        )
    except ValueError as exc:
        return dict(**result, reason=str(exc))
    rows = _association(y[observed], keys, x, pinv, score=[values[i] for i in observed])
    if not rows:
        return dict(
            **result,
            reason="No remaining rank variation after adjusting for the study design.",
        )
    return dict(**result, rows=rows)


def run(project, mode, options, progress=lambda *_: None):
    """Fit the same two independent groups in each view, without imputation."""
    features, meta = analysis_inputs(project, mode)
    factor = options.get("factor")
    levels = options.get("levels", [])
    block = options.get("block", "")
    adjust = bool(options.get("order"))
    if not factor or len(levels) != 2 or not all(levels) or levels[0] == levels[1]:
        raise ValueError("Choose a factor and two different groups.")
    if not features or not meta or any(not s.get(factor) for s in meta.values()):
        raise ValueError(
            "Load a biological matrix and complete the group field in Metadata."
        )
    ids = [k for k, s in meta.items() if s[factor] in levels]
    samples = [meta[k] for k in ids]
    group = np.array([levels.index(s[factor]) for s in samples], dtype=int)
    counts = np.bincount(group, minlength=2)
    if min(counts) < 3:
        raise ValueError(
            "Choose at least three independent biological samples per group."
        )
    if len(ids) > 2000 or len(features) > 50000 or len(ids) * len(features) > 5_000_000:
        raise ValueError(
            "Use at most 2,000 samples, 50,000 features and 5 million areas."
        )
    if any(set(f["areas"]) != set(meta) for f in features):
        raise ValueError("Review unmatched sample names in Metadata.")
    x, pinv, h = _design(samples, group, block, adjust)
    progress(10, "Comparing detection rates across all features")
    raw = np.array([[f["areas"][k] for k in ids] for f in features], float).T
    if np.isinf(raw).any() or np.any(raw < 0):
        raise ValueError("Areas must be non-negative, finite or missing.")
    detection = _detection(raw, group, features)
    state = dict(
        factor=factor,
        levels=levels,
        block=block,
        order=adjust,
        ids=ids,
        groups=group.tolist(),
        counts=counts.tolist(),
        strata=[s.get(block, "") if block else "" for s in samples],
        source="Retained · processed"
        if project.get("processing", {}).get(mode)
        else "Original",
        detection=detection,
        df=len(ids) - x.shape[1],
        rows=[],
        neighbors=[],
        anchor="",
        enrichment=dict(total=0, hits=0, rows=[]),
    )
    keep = np.flatnonzero(np.isfinite(raw).all(axis=0))
    keep = keep[np.log2(1 + raw[:, keep]).std(axis=0) > 1e-10]
    if not len(keep):
        state["neural"] = dict(
            reason="No complete varying features. Inspect detection rates."
        )
        return state
    y = np.log2(1 + raw[:, keep])
    progress(20, "Estimating group differences and HC3 confidence intervals")
    rows = _effects(y, x, pinv, h)
    plain = y[group == 1].mean(axis=0) - y[group == 0].mean(axis=0)
    for i, j in enumerate(keep):
        f = features[j]
        rows[i].update(key=f["key"], raw=float(plain[i]), family=f.get("family", ""))
    rows.sort(key=lambda r: r["p"] if r["p"] is not None else 2)
    keys = [features[j]["key"] for j in keep]
    anchor = options.get("anchor")
    if anchor not in keys:
        anchor = rows[0]["key"]
    progress(37, "Finding rank associations after group adjustment")
    state.update(
        rows=rows,
        anchor=anchor,
        neighbors=_association(y, keys, x, pinv, anchor=anchor),
        enrichment=_enrichment(rows),
    )
    if options.get("score"):
        state["score"] = _scores(y, keys, samples, group, options)
    if options.get("neural"):
        from .neural import analyze

        state["neural"] = analyze(y, keys, group, progress)
    return state
