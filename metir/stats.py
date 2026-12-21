"""Partial ASCA+ using sum-to-zero GLM terms and reduced-model permutations."""

import numpy as np


from .design import (
    MAX_SAMPLES,
    _code as _code,
    _prepare,
    draw_count,
    permutation_batches,
)

# Approximate limits on input floats, output feature/term pairs and multiply-add
# operations. Avoid dispatching a multi-gigabyte result or an unbounded job.
MAX_RESPONSE_CELLS = 8_000_000
MAX_OUTPUT_PAIRS = 2_000_000
MAX_PERMUTATION_WORK = 50_000_000_000


# Missing peak areas for ASCA+. "Complete only" keeps features measured in every
# biological sample. "Replace missing" keeps features missing in at most
# maxMissing percent of samples and fills each gap with replacement × the
# feature's smallest positive area. Both rules ignore the design labels, so the
# filled matrix is identical under every row permutation and the permutation
# test keeps its exchangeability. A missing peak is never treated as zero.
MISSING_POLICIES = ("Replace missing", "Complete only")
MISSING_DEFAULTS = dict(policy="Replace missing", replacement=0.5, maxMissing=50.0)


def missing_settings(value):
    """Validate a missing-area policy. Extra keys from a saved fit are ignored."""
    cfg = {**MISSING_DEFAULTS, **{k: value[k] for k in MISSING_DEFAULTS if k in value}}
    numbers = (cfg["replacement"], cfg["maxMissing"])
    if (
        cfg["policy"] not in MISSING_POLICIES
        or any(type(x) not in (int, float) for x in numbers)
        or not 0 < cfg["replacement"] <= 1
        or not 0 <= cfg["maxMissing"] <= 90
    ):
        raise ValueError(
            "Missing areas: choose a policy, a replacement fraction in (0, 1] "
            "and a maximum missing share from 0 to 90%."
        )
    return dict(
        policy=cfg["policy"],
        replacement=float(cfg["replacement"]),
        maxMissing=float(cfg["maxMissing"]),
    )


def response(features, ids, missing=None):
    """Build the samples × features log₂(1 + area) matrix used by ASCA+.

    Returns (y, kept, info). kept indexes the input features that enter the
    model and info summarizes the missing-area policy. With missing=None
    (legacy fits and callers) any absent area is rejected, as before.
    """
    raw = np.array([[f["areas"][s] for s in ids] for f in features], dtype=float).T
    if np.isinf(raw).any() or (raw < 0).any():
        raise ValueError("Peak areas must be nonnegative and finite.")
    absent = np.isnan(raw)
    if missing is None:
        if absent.any():
            raise ValueError(
                "Missing areas. Choose a missing area policy before fitting."
            )
        np.log2(1 + raw, out=raw)
        return raw, np.arange(raw.shape[1]), None
    cfg = missing_settings(missing)
    count = absent.sum(axis=0)
    gaps = count > 0
    if cfg["policy"] == "Complete only":
        usable = ~gaps
    else:
        # Compare counts, not floating shares: 6 of 12 equals exactly 50%.
        usable = 100 * count <= cfg["maxMissing"] * len(ids)
        # A feature needs one positive area to define its replacement floor.
        floor = np.min(raw, where=raw > 0, initial=np.inf, axis=0)
        usable &= ~gaps | np.isfinite(floor)
    kept = np.flatnonzero(usable)
    if not len(kept):
        raise ValueError(
            "No features pass the missing area policy. Allow replacement or a higher missing share."
        )
    raw = raw[:, kept]
    replace = np.isnan(raw)
    if replace.any():
        np.copyto(raw, cfg["replacement"] * floor[kept], where=replace)
    np.log2(1 + raw, out=raw)
    info = dict(
        **cfg,
        input=len(features),
        kept=len(kept),
        excluded=len(features) - len(kept),
        withGaps=int(gaps[kept].sum()),
        replaced=int(replace.sum()),
        cells=int(raw.size),
    )
    return raw, kept, info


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


def _permutation_p(
    residual, model, term_basis, partial, error, available, requested, rng, report
):
    """Freedman–Lane pseudo-F test using orthogonal projections in sample space.

    The reduced fit belongs to the full design and is orthogonal to the unique
    term subspace. Thus both sums of squares depend only on the permuted
    reduced-model residual. Its Frobenius norm is invariant to row permutation.
    """
    count, exact = draw_count(available, requested)
    energy = float(np.sum(residual**2))
    basis = np.vstack([model.basis.T, term_basis.T])
    cut = model.basis.shape[1]
    # Bound indexed residual copies and their coefficient arrays per worker.
    n, width = residual.shape
    batch = max(1, min(64, 1_000_000 // ((n + len(basis)) * width)))
    # Compare normalized cross products, avoiding division by a near-zero
    # permuted residual SS. The tolerance only covers numerical ties.
    fraction = partial / (partial + error)
    tolerance = 64 * np.finfo(float).eps * n * energy
    extreme = completed = 0
    for indices in permutation_batches(
        n, model.groups, available, requested, rng, batch_size=batch
    ):
        report(completed, count)
        coefficients = basis @ residual[indices]
        sums = np.einsum("ijk,ijk->ij", coefficients, coefficients)
        full_error = np.maximum(0.0, energy - sums[:, :cut].sum(axis=1))
        extra = sums[:, cut:].sum(axis=1)
        extreme += int(
            np.sum((1.0 - fraction) * extra >= fraction * full_error - tolerance)
        )
        completed += len(indices)
    if exact:
        # Identity already appears exactly once in the enumerated group.
        return extreme / count
    return (extreme + 1) / (count + 1)


def _effect_summary(columns, estimates, residual, total):
    """Compute loadings, contributions and PC1 scores without a wide effect SVD."""
    # The left orthogonal factor of X_j preserves the effect's right singular
    # vectors and feature energies. Decompose a df_j by features matrix.
    small = np.linalg.qr(columns, mode="r") @ estimates
    ss = np.einsum("ij,ij->j", small, small)
    energy = float(ss.sum())
    if energy > total * 1e-14:
        _, singular, vectors = np.linalg.svd(small, full_matrices=False)
        loading = vectors[0]
        loading *= np.sign(loading[np.argmax(abs(loading))])
        share = 100 * ss / energy
        pc = float(100 * singular[0] ** 2 / energy)
    else:
        loading = share = np.zeros(len(ss))
        pc = 0.0
    # Show within-cell scatter by including the full model's residuals.
    scores = columns @ (estimates @ loading) + residual @ loading
    return dict(
        pc=pc,
        scores=scores.tolist(),
        loadings=loading.tolist(),
        contributions=share.tolist(),
    )


def fit(
    features,
    metadata,
    factors,
    permutations=199,
    seed=82,
    scaling="Unit variance",
    progress=None,
    *,
    covariates=None,
    blocks=None,
    depth=None,
    missing=None,
):
    """Fit hierarchical ASCA+ using continuous nuisance terms and optional blocks.

    missing selects the missing-area policy (see missing_settings). Each
    result carries the policy summary and a private "_kept" index list that
    maps its loadings back to the input features.
    """
    if (
        not isinstance(permutations, (int, np.integer))
        or not 19 <= permutations <= 4999
    ):
        raise ValueError("Use 19–4999 permutations.")
    if (
        not isinstance(seed, (int, np.integer))
        or isinstance(seed, bool)
        or not 0 <= seed < 2**53
    ):
        raise ValueError("Choose a nonnegative integer random seed below 2⁵³.")
    permutations, seed = int(permutations), int(seed)
    ids = list(metadata)
    n, features_count = len(ids), len(features)
    if not ids or not features:
        raise ValueError("Load a peak area matrix and sample metadata first.")
    if n > MAX_SAMPLES:
        raise ValueError(
            f"This desktop fit supports up to {MAX_SAMPLES:,} independent samples."
        )
    if n * features_count > MAX_RESPONSE_CELLS:
        raise ValueError(
            "This area matrix exceeds the ASCA+ memory budget. Filter features first."
        )
    names = set(ids)
    for f in features:
        if names != f["areas"].keys():
            extra = sorted(names ^ f["areas"].keys())
            raise ValueError(
                "Sample names must match exactly. Check " + ", ".join(extra[:5])
            )

    design, model = _prepare(
        metadata, factors, covariates=covariates, blocks=blocks, depth=depth
    )
    if not design["ok"]:
        raise ValueError(" ".join(design["errors"]))
    terms = design["terms"]
    available = design["permutationsAvailable"]
    if progress:
        progress(4, "Applying the missing area policy")
    y, kept, missing_info = response(features, ids, missing)
    features_count = len(kept)
    kept_list = kept.tolist()
    draws, exact = draw_count(available, permutations)
    # Account for the actual number of tested terms and compressed responses.
    projected_columns = sum(design["columns"] + t["df"] for t in terms if t["testable"])
    work = draws * n * min(n, features_count) * projected_columns
    if work > MAX_PERMUTATION_WORK or len(terms) * features_count > MAX_OUTPUT_PAIRS:
        raise ValueError(
            "This ASCA+ fit exceeds the desktop budget. Reduce interactions, features or permutations."
        )
    if progress:
        progress(5, "Centering peak areas and fitting the full model")
    y -= y.mean(axis=0)
    sd = y.std(axis=0, ddof=1)
    if not (sd > 1e-12).any():
        raise ValueError("No varying features were found.")
    y[:, sd <= 1e-12] = 0
    if scaling == "Unit variance":
        y /= np.where(sd > 1e-12, sd, 1)
    elif scaling != "Center only":
        raise ValueError("Unknown scaling method.")

    X = model.matrix
    beta = model.inverse @ y
    residual = y - X @ beta
    error = float(np.sum(residual**2))
    total = float(np.sum(y**2))
    if error <= 1e-14 * total:
        raise ValueError(
            "Residual variation is too small to estimate a test statistic."
        )
    # For wide matrices, Y = RᵀQᵀ. The common right orthogonal factor cancels
    # from every permuted sum of squares. A thin QR avoids storing right PCs.
    short = np.linalg.qr(y.T, mode="r").T if features_count > n else y
    short_error = short - model.basis @ (model.basis.T @ short)
    df = design["residualDf"]
    rng = np.random.default_rng(seed)
    fits = []
    for index, info in enumerate(terms):
        name = info["term"]
        section = model.slices[name]
        # The dual columns are orthogonal to every nuisance column and span
        # the part of the full model lost by dropping just the tested term.
        basis = np.linalg.qr(model.inverse[section].T)[0]
        projection = basis.T @ short
        partial = float(np.sum(projection**2))
        stat = partial / error * df / info["df"]

        def update(done, count):
            """Provide frequent cooperative cancellation points during resampling."""
            if progress:
                progress(
                    10 + 87 * (index + done / count) / len(terms),
                    f"{name} · permutation {done + 1} of {count}",
                )

        probability = None
        if info["testable"]:
            reduced = short_error + basis @ projection
            probability = _permutation_p(
                reduced,
                model,
                basis,
                partial,
                error,
                available,
                permutations,
                rng,
                update,
            )
        fits.append(
            dict(
                term=name,
                source="fit",
                design=design,
                testable=info["testable"],
                reason=info["reason"],
                partial=100 * partial / total,
                F=stat,
                df=[info["df"], df],
                p=probability,
                q=None,
                group=model.labels[name],
                ids=ids,
                permutations=draws if info["testable"] else 0,
                requestedPermutations=permutations,
                exact=bool(exact and info["testable"]),
                seed=seed,
                scaling=scaling,
                missing=missing_info,
                _kept=kept_list,
                **_effect_summary(X[:, section], beta[section], residual, total),
            )
        )
    tested = [result for result in fits if result["testable"]]
    for result, q in zip(tested, _bh([item["p"] for item in tested])):
        result["q"] = q
    if progress:
        progress(100, f"Tested {len(tested)} of {len(fits)} ASCA+ terms")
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
    *,
    test=None,
):
    """Share filtering, transformation, PCA, BH and heatmap ranking across tests."""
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
    if progress:
        progress(72, "Testing groups and controlling false discoveries")
    if test is not None:
        # Adjusted contrasts use exactly the same transformed matrix as the plots.
        delta, valid, ps = test(y)
    else:
        base, other = [y[np.array(groups) == g] for g in contrasts]
        delta = other.mean(axis=0) - base.mean(axis=0)
        valid = (base.std(axis=0) + other.std(axis=0)) > 1e-11
        # Include untestable groups at p=1 for conservative multiplicity
        # correction, leaving their test cells blank on export.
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
