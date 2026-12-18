"""Partial ASCA+ using sum-to-zero GLM terms and reduced-model permutations."""

import numpy as np


def _code(values):
    levels = sorted(set(values))
    if not 2 <= len(levels) <= 24 or any(not v for v in levels):
        raise ValueError("Each factor needs 2–24 nonempty levels.")
    return np.array(
        [[float(x == l) - float(x == levels[-1]) for l in levels[:-1]] for x in values]
    )


def _bh(ps):
    q = np.ones(len(ps))
    last = 1.0
    for i, index in reversed(list(enumerate(np.argsort(ps)))):
        last = min(last, ps[index] * len(ps) / (i + 1))
        q[index] = last
    return q.tolist()


def _axes(matrix, dimensions=None):
    """Return the leading sample axes without forming an unused wide V matrix.

    The Gram eigenvalues are squared singular values. Fall back to the
    direct SVD when the requested loading would involve dividing by noise.
    """
    if matrix.shape[1] > 2 * len(matrix):
        values, u = np.linalg.eigh(matrix @ matrix.T)
        if dimensions is None or values[-dimensions] > values[-1] * 1e-12:
            s = np.sqrt(np.maximum(values[::-1], 0))
            u = u[:, ::-1]
            v = None
            if dimensions:
                v = (u[:, :dimensions].T @ matrix) / s[:dimensions, None]
            return u, s, v
    return np.linalg.svd(matrix, full_matrices=False)


def fit(
    features,
    metadata,
    factors,
    permutations=199,
    seed=82,
    scaling="Unit variance",
    progress=None,
):
    """Fit one polarity only. Reject non-identifiable or unmatched designs."""
    if len(factors) not in (1, 2) or len(set(factors)) != len(factors):
        raise ValueError("Select one or two distinct categorical factors.")
    if not 19 <= permutations <= 4999:
        raise ValueError("Use 19–4999 permutations.")
    ids = list(metadata)
    if not ids or not features:
        raise ValueError("Load a peak area matrix and sample metadata first.")
    if len(ids) > 2000:
        raise ValueError("This desktop fit supports up to 2,000 independent samples.")
    matrix = []
    for f in features:
        if set(ids) != set(f["areas"]):
            extra = sorted(set(f["areas"]) ^ set(ids))
            raise ValueError(
                "Sample names must match exactly. Check " + ", ".join(extra[:5])
            )
        matrix.append([f["areas"][s] for s in ids])
    raw = np.array(matrix, float).T
    if not np.isfinite(raw).all() or (raw < 0).any():
        raise ValueError(
            "Missing or negative areas. Resolve absent values before fitting."
        )
    y = np.log2(1 + raw)
    y -= y.mean(axis=0)
    sd = y.std(axis=0, ddof=1)
    if not (sd > 1e-12).any():
        raise ValueError("No varying features were found.")
    y[:, sd <= 1e-12] = 0
    if scaling == "Unit variance":
        y /= np.where(sd > 1e-12, sd, 1)
    elif scaling != "Center only":
        raise ValueError("Unknown scaling method.")
    terms = {}
    groups = {}
    for factor in factors:
        groups[factor] = [metadata[i][factor] for i in ids]
        terms[factor] = _code(groups[factor])
    if len(terms) == 2:
        a, b = terms.values()
        name = " × ".join(factors)
        terms[name] = (a[:, :, None] * b[:, None, :]).reshape(len(y), -1)
        groups[name] = [" / ".join(pair) for pair in zip(*groups.values())]
    X = np.column_stack([np.ones(len(y)), *terms.values()])
    if np.linalg.matrix_rank(X) < X.shape[1]:
        raise ValueError(
            "Factors are confounded or design cells are missing. Check metadata."
        )
    df = len(y) - X.shape[1]
    if df < 2:
        raise ValueError(
            "Insufficient replication. At least two residual degrees of freedom required."
        )
    # All projections and permutations can be evaluated in sample space.
    # Multiplication by the right singular vectors preserves Frobenius norms.
    # This avoids moving thousands of feature columns in every permutation.
    u, s, _ = _axes(y)
    short = u * s
    pinv = np.linalg.pinv(X)
    beta = pinv @ y
    residual = y - X @ beta
    error = float(np.sum(residual**2))
    total = float(np.sum(y**2))
    if error <= 1e-14 * total:
        raise ValueError(
            "Residual variation is too small to estimate a test statistic."
        )
    rng = np.random.default_rng(seed)
    start = 1
    fits = []
    Q = np.linalg.qr(X)[0]
    for index, (name, columns) in enumerate(terms.items()):
        end = start + columns.shape[1]
        effect = columns @ beta[start:end]
        X0 = np.delete(X, np.s_[start:end], axis=1)
        Q0 = np.linalg.qr(X0)[0]
        H0 = Q0 @ (Q0.T @ short)
        r0 = short - H0
        partial = max(0.0, float(np.sum(r0**2) - error))
        stat = partial / error * df / columns.shape[1]
        count = 0
        # The reduced residual is orthogonal to the nuisance design. Its
        # squared norm is unchanged when rows are permuted. Work with the
        # small orthogonal projections instead of building two n x n fits.
        residual_ss = float(np.sum(r0**2))
        # Freedman–Lane keeps nuisance terms fixed and permutes reduced-model
        # residual rows as whole sample vectors. This requires exchangeability.
        for i in range(permutations):
            if progress and i % 25 == 0:
                progress(
                    10 + 87 * (index + i / permutations) / len(terms),
                    f"{name} · permutation {i + 1} of {permutations}",
                )
            permuted = rng.permutation(r0)
            full_ss = residual_ss - np.sum((Q.T @ permuted) ** 2)
            red_ss = residual_ss - np.sum((Q0.T @ permuted) ** 2)
            count += int(
                (red_ss - full_ss) * df >= (stat - 1e-10) * columns.shape[1] * full_ss
            )
        # ASCA scores are projected with residuals to display within-cell scatter.
        # The term's basis spans its effect. For a binary factor this
        # reduces the decomposition to a single row, even in a wide study.
        basis = np.linalg.qr(columns)[0]
        axes, singular, _ = _axes(basis.T @ effect)
        U = basis @ axes
        energy = float(np.sum(effect**2))
        if energy > total * 1e-14:
            loading = (U[:, 0] @ effect) / singular[0]
            loading *= np.sign(loading[np.argmax(abs(loading))])
            share = 100 * np.sum(effect**2, axis=0) / energy
            pc = float(100 * singular[0] ** 2 / energy)
        else:
            loading = share = np.zeros(len(features))
            pc = 0.0
        fits.append(
            dict(
                term=name,
                source="fit",
                partial=100 * partial / total,
                pc=pc,
                F=stat,
                df=[columns.shape[1], df],
                p=(1 + count) / (permutations + 1),
                scores=((effect + residual) @ loading).tolist(),
                group=groups[name],
                ids=ids,
                permutations=permutations,
                seed=seed,
                scaling=scaling,
                loadings=loading.tolist(),
                contributions=share.tolist(),
            )
        )
        start = end
    for result, q in zip(fits, _bh([f["p"] for f in fits])):
        result["q"] = q
    return fits


def explore(
    features,
    metadata,
    factor,
    contrasts,
    normalization,
    missing,
    scaling,
    progress=None,
):
    """Descriptive PCA, hierarchical heatmap, two-group Welch tests and BH."""
    from scipy.stats import ttest_ind
    from scipy.cluster.hierarchy import linkage, leaves_list

    if not metadata or not features:
        raise ValueError("Load a peak area matrix and sample metadata first.")
    ids = list(metadata)
    if any(set(f["areas"]) != set(ids) for f in features):
        raise ValueError("Area names must match the sample sheet exactly.")
    groups = [metadata[i][factor] for i in ids]
    if (
        len(contrasts) != 2
        or len(set(contrasts)) != 2
        or any(groups.count(c) < 2 for c in contrasts)
    ):
        raise ValueError("Choose two distinct groups with at least two samples each.")
    if any(not x for x in groups):
        raise ValueError("Resolve empty group labels.")
    keys = np.array([f["key"] for f in features])
    raw = np.array([[f["areas"][s] for s in ids] for f in features], float).T
    if (raw < 0).any() or np.isinf(raw).any():
        raise ValueError("Areas must be non-negative and finite.")
    missing_rate = (~np.isfinite(raw)).mean(axis=0)
    if missing == "Half minimum":
        raw[raw == 0] = np.nan
        missing_rate = np.isnan(raw).mean(axis=0)
        keep = missing_rate <= 0.2
        raw = raw[:, keep]
        raw = np.where(np.isnan(raw), np.nanmin(raw, axis=0) * 0.5, raw)
    elif missing == "Complete only":
        keep = missing_rate == 0
        raw = raw[:, keep]
    else:
        raise ValueError("Unknown missing value policy.")
    keys = keys[keep]
    if not len(keys):
        raise ValueError("No features passed the missing value filter.")
    totals = raw.sum(axis=1)
    if np.min(totals) <= 0:
        raise ValueError("Empty sample after filtering. Check the original file.")
    if normalization == "Total area":
        raw = raw / totals[:, None] * np.median(totals)
    elif normalization != "None":
        raise ValueError("Unknown normalization.")
    y = np.log2(1 + raw)
    sd = y.std(axis=0, ddof=1)
    vary = sd > 1e-10
    keys, y, sd = keys[vary], y[:, vary], sd[vary]
    if len(keys) < 2:
        raise ValueError("PCA requires at least two varying features.")
    z = (y - y.mean(axis=0)) / sd
    mat = z if scaling == "Unit variance" else y - y.mean(axis=0)
    if progress:
        progress(53, "Projecting sample scores and feature loadings")
    u, s, v = _axes(mat, 2)
    score = u[:, :2] * s[:2]
    base, other = [y[np.array(groups) == g] for g in contrasts]
    delta = other.mean(axis=0) - base.mean(axis=0)
    valid = (base.std(axis=0) + other.std(axis=0)) > 1e-11
    # Constant groups are untestable. Include them at p=1 for conservative
    # multiplicity correction, but leave their test cells blank on export.
    if progress:
        progress(72, "Testing groups and controlling false discoveries")
    ps = np.ones(len(keys))
    ps[valid] = ttest_ind(
        other[:, valid], base[:, valid], axis=0, equal_var=False
    ).pvalue
    ps = np.nan_to_num(ps, nan=1.0)
    qs = _bh(ps)
    order = np.argsort(ps, kind="stable")[:25]
    if progress:
        progress(90, "Clustering the leading features")
    heat = z[:, order].T
    order = order[leaves_list(linkage(heat, method="average", optimal_ordering=True))]
    return dict(
        ids=ids,
        groups=groups,
        factor=factor,
        contrasts=contrasts,
        normalization=normalization,
        missing=missing,
        scaling=scaling,
        total=totals.tolist(),
        excluded=len(features) - len(keys),
        scores=score.tolist(),
        variances=(100 * s[:2] ** 2 / (s @ s)).tolist(),
        tests=[
            dict(
                key=str(key),
                delta=float(delta[i]),
                p=float(ps[i]),
                q=q,
                valid=bool(valid[i]),
                pc1=float(v[0, i]),
                pc2=float(v[1, i]),
            )
            for i, (key, q) in enumerate(zip(keys, qs))
        ],
        heat=[dict(key=str(keys[i]), values=z[:, i].tolist()) for i in order],
    )
