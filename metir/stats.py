"""Partial ASCA+ using sum-to-zero GLM terms and reduced-model permutations."""
import numpy as np


def _code(values):
    levels = sorted(set(values))
    if not 2 <= len(levels) <= 24 or any(not v for v in levels):
        raise ValueError("Each factor needs 2–24 nonempty levels.")
    return np.array([[float(x == l) - float(x == levels[-1]) for l in levels[:-1]]
                     for x in values])


def _bh(ps):
    q = np.ones(len(ps))
    last = 1.
    for i, index in reversed(list(enumerate(np.argsort(ps)))):
        last = min(last, ps[index]*len(ps)/(i+1))
        q[index] = last
    return q.tolist()


def fit(features, metadata, factors, permutations=199, seed=82, scaling="Unit variance"):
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
            raise ValueError("Sample names must match exactly. Check " + ", ".join(extra[:5]))
        matrix.append([f["areas"][s] for s in ids])
    raw = np.array(matrix, float).T
    if not np.isfinite(raw).all() or (raw < 0).any():
        raise ValueError("Missing or negative areas. Resolve absent values before fitting.")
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
        raise ValueError("Factors are confounded or design cells are missing. Check metadata.")
    df = len(y) - X.shape[1]
    if df < 2:
        raise ValueError("Insufficient replication. At least two residual degrees of freedom required.")
    # All projections and permutations can be evaluated in sample space.
    u, s, _ = np.linalg.svd(y, full_matrices=False)
    short = u*s
    pinv = np.linalg.pinv(X)
    beta = pinv @ y
    residual = y-X@beta
    error = float(np.sum(residual**2))
    total = float(np.sum(y**2))
    if error <= 1e-14 * total:
        raise ValueError("Residual variation is too small to estimate a test statistic.")
    rng = np.random.default_rng(seed)
    start = 1
    fits = []
    for name, columns in terms.items():
        end = start + columns.shape[1]
        effect = columns @ beta[start:end]
        X0 = np.delete(X, np.s_[start:end], axis=1)
        Q = np.linalg.qr(X)[0]
        Q0 = np.linalg.qr(X0)[0]
        H0 = Q0 @ (Q0.T @ short)
        r0 = short-H0
        partial = max(0., float(np.sum(r0**2)-error))
        stat = partial / error * df / columns.shape[1]
        count = 0
        for _ in range(permutations):
            yp = H0 + rng.permutation(r0)
            full_ss = np.sum((yp - Q @ (Q.T @ yp))**2)
            red_ss = np.sum((yp - Q0 @ (Q0.T @ yp))**2)
            count += int((red_ss-full_ss)*df >= (stat-1e-10)*columns.shape[1]*full_ss)
        # ASCA scores are projected with residuals to display within-cell scatter.
        U, singular, _ = np.linalg.svd(effect, full_matrices=False)
        energy = float(np.sum(effect**2))
        if energy > total * 1e-14:
            loading = (U[:, 0] @ effect) / singular[0]
            loading *= np.sign(loading[np.argmax(abs(loading))])
            share = 100 * np.sum(effect**2, axis=0) / energy
            pc = float(100*singular[0]**2 / energy)
        else:
            loading = share = np.zeros(len(features))
            pc = 0.
        fits.append(dict(term=name, source="fit", partial=100*partial/total,
                         pc=pc, F=stat, df=[columns.shape[1],df], p=(1+count)/(permutations+1),
                         scores=((effect+residual)@loading).tolist(), group=groups[name],
                         ids=ids, permutations=permutations, seed=seed, scaling=scaling,
                         loadings=loading.tolist(), contributions=share.tolist()))
        start = end
    for result, q in zip(fits, _bh([f["p"] for f in fits])):
        result["q"] = q
    return fits
