"""QC trajectories and independent PCA fits for biological sample subsets.

The inputs stay in memory and unmodified. Keep only the scores, variance and
diagnostics in the project, even when comparing several thousand features.
"""

from itertools import permutations
from math import factorial

import numpy as np

from .design import draw_count, exchangeability, permutation_batches
from .stats import _bh

# These match the study notebook's log and scaling choices. A seeded permutation
# test supplements its large-sample Spearman approximation for smaller strata.
DEFAULTS = dict(
    transform="Log10",
    scaling="Unit variance",
    missing="Complete only",
    replacement=0.5,
    components=10,
    permutations=1999,
    orderBlock="",
)
SEED = 82
MAX_MODELS = 64


def _scores(matrix, components, scaling):
    """Center each feature and solve on the smaller side of the data matrix."""
    # Checking the range before subtracting the mean avoids standardizing
    # tiny floating-point roundoff on columns of repeated decimal numbers.
    x = np.asarray(matrix[:, np.ptp(matrix, axis=0) > 0], dtype=float)
    if not x.shape[1]:
        raise ValueError("No varying features remain in this subset.")
    x -= x.mean(axis=0)
    if scaling != "Center only":
        sd = x.std(axis=0, ddof=0)
        x /= np.sqrt(sd) if scaling == "Pareto" else sd

    # For 100 injections x 2,400 peaks, the sample Gram matrix is just
    # 100 x 100. Its eigenvalues are squared singular values of the matrix.
    wide = x.shape[0] <= x.shape[1]
    values, vectors = np.linalg.eigh(x @ x.T if wide else x.T @ x)
    total = values.sum()
    # Omit numerical null axes to avoid interpreting rounding noise as a PC.
    rank = np.count_nonzero(values > values[-1] * np.finfo(float).eps * max(x.shape))
    k = min(components, rank, len(x) - 1)
    if not k or not np.isfinite(total) or total <= 0:
        raise ValueError("No finite PCA axes. Inspect the input peak areas.")
    axes = vectors[:, ::-1][:, :k]
    variance = values[::-1][:k]
    if wide:
        scores = axes * np.sqrt(variance)
        loadings = x.T @ axes
    else:
        scores = x @ axes
        loadings = axes
    # PCA signs are arbitrary. Choose positive largest-magnitude loadings
    # to make signed order correlations reproducible across repeated fits.
    # In a two-feature standardized block both absolute loadings tie.
    # LAPACK implementations can disagree on the last bit, so orient by
    # the first feature among numerical ties rather than a strict argmax.
    magnitude = np.abs(loadings)
    near_max = magnitude >= magnitude.max(axis=0) * (1 - 1e-12)
    anchor = near_max.argmax(axis=0)
    scores *= np.sign(loadings[anchor, np.arange(k)])
    return scores, (100 * variance / total).tolist(), x.shape[1]


def quality(matrix, names, pure_qc_mask, all_qc_mask):
    """Fit the two QC-only views while a preprocessing stage is in memory."""
    result = {}
    for key, mask in (("all", all_qc_mask), ("pure", pure_qc_mask)):
        mask = np.asarray(mask, dtype=bool)
        ids = np.asarray(names, dtype=object)[mask].tolist()
        view = result[key] = dict(
            ids=ids, scores=[], variance=[], input=matrix.shape[1], used=0
        )
        if len(ids) < 3:
            view["warning"] = "At least three QC injections are needed."
            continue
        # Notebook 02 fills missing QC entries with zero for these plots only.
        qc = matrix[mask]
        view["filled"] = int(np.isnan(qc).sum())
        qc[np.isnan(qc)] = 0
        try:
            scores, variance, used = _scores(qc, 2, "Unit variance")
        except ValueError as exc:
            view["warning"] = str(exc)
            continue
        view.update(scores=scores.tolist(), variance=variance, used=used)
        if len(variance) < 2:
            view["warning"] = "Only one nonzero QC component."
    return result


def _order_blocks(ids, order, metadata, strata):
    """Flag non-overlapping order ranges for replicated design factors."""
    notes = []
    fields = dict.fromkeys(
        [*strata, "sex", "phase", "group", "treatment", "batch", "series"]
    )
    for field in fields:
        groups = {}
        for sample, position in zip(ids, order):
            level = _text(metadata[sample].get(field))
            groups.setdefault(level, []).append(int(position))
        if (
            "" in groups
            or not 2 <= len(groups) <= 24
            or min(map(len, groups.values())) < 2
        ):
            continue
        ranges = sorted((min(v), max(v), k) for k, v in groups.items())
        if all(a[1] < b[0] for a, b in zip(ranges, ranges[1:])):
            labels = ", ".join(f"{k} {a}–{b}" for a, b, k in ranges)
            notes.append(f"{field} ({labels})")
    return notes


def _order_tests(model, metadata, settings, rng):
    """Test monotone association with order across all PCs in one subset."""
    field, subject = settings["order"], settings["subject"]
    if not field:
        model["order_note"] = "Injection order analysis is off."
        return
    ids = model["ids"]
    n = len(ids)
    try:
        order = np.asarray([metadata[s].get(field) for s in ids], dtype=float)
    except (TypeError, ValueError):
        order = None
    if (
        order is None
        or not np.isfinite(order).all()
        or (order <= 0).any()
        or (order >= 2**53).any()
        or (order != np.floor(order)).any()
        or len(set(order)) != n
    ):
        model["order_note"] = "Order needs one distinct positive integer per injection."
        return

    # Spearman rho is the dot product of normalized centered rank vectors.
    # Tied scores receive their average rank. Nonzero PCs cannot be constant.
    from scipy.special import stdtr
    from scipy.stats import rankdata

    ranks = rankdata(model["scores"], axis=0) - (n + 1) / 2
    ranks /= np.linalg.norm(ranks, axis=0)
    sequence = rankdata(order) - (n + 1) / 2
    sequence /= np.linalg.norm(sequence)
    rho = np.clip(sequence @ ranks, -1.0, 1.0)
    model["order"] = order.tolist()
    model["blocks"] = _order_blocks(ids, order, metadata, settings["strata"])
    model["tests"] = [dict(rho=float(r)) for r in rho]
    if subject:
        subjects = [_text(metadata[s].get(subject)) for s in ids]
        if not all(subjects) or len(set(subjects)) != n:
            model["order_note"] = (
                "Missing or repeated subject IDs. Only descriptive correlations "
                "are shown because independent rows cannot be assumed."
            )
    if settings["orderBlock"]:
        _conditional_order(model, metadata, settings, ranks, sequence, rng)
        return
    if model.get("order_note"):
        return

    # Match the notebook's two-sided Student t approximation for comparison.
    with np.errstate(divide="ignore"):
        t = np.abs(rho) * np.sqrt((n - 2) / ((1 + rho) * (1 - rho)))
    asymptotic = 2 * stdtr(n - 2, -t)

    # Shuffle order labels only. Scores are fit without those labels. Share
    # permutations between PCs and add one to Monte Carlo counts, never to an
    # exhaustive null distribution that already contains the observed order.
    exact = n <= 7
    count = factorial(n) if exact else settings["permutations"]
    if exact:
        draws = np.array(list(permutations(sequence)))
        extreme = np.sum(np.abs(draws @ ranks) >= np.abs(rho) - 1e-12, axis=0)
        p = extreme / count
    else:
        extreme = np.zeros(len(rho), dtype=int)
        for start in range(0, count, 512):
            batch = np.broadcast_to(sequence, (min(512, count - start), n))
            draws = rng.permuted(batch, axis=1)
            extreme += np.sum(np.abs(draws @ ranks) >= np.abs(rho) - 1e-12, axis=0)
        p = (extreme + 1) / (count + 1)
    model.update(draws=count, exact=exact)
    for test, approx, observed in zip(model["tests"], asymptotic, p):
        test.update(asymptotic=float(approx), p=float(observed))


def _conditional_order(model, metadata, settings, ranks, sequence, rng):
    """Correlate global ranks after projecting out each block's mean rank.

    The pooled correlation remains descriptive. Permutations preserve each
    block's score and order distributions, including any between-block trend.
    """
    field = settings["orderBlock"]
    ids = model["ids"]
    model["orderBlock"] = field
    for test in model["tests"]:
        test["conditionalRho"] = None
    try:
        groups, available = exchangeability({s: metadata[s] for s in ids}, [field])
    except ValueError as exc:
        model["order_note"] = f"{exc} Only descriptive correlations are shown."
        return
    movable = sum(map(len, groups))
    model.update(
        blockCount=len(groups) + len(ids) - movable,
        movable=movable,
        permutationsAvailable=available,
    )
    if not groups:
        model["order_note"] = (
            f"No injections can be shuffled within {field}. Only descriptive correlations are shown."
        )
        return

    # Singleton strata contribute no within-block variation. Centering global
    # ranks is different from ranking observations separately in each block.
    scores = np.zeros_like(ranks)
    order = np.zeros_like(sequence)
    for group in groups:
        scores[group] = ranks[group] - ranks[group].mean(axis=0)
        order[group] = sequence[group] - sequence[group].mean()
    norms = np.linalg.norm(scores, axis=0)
    valid = np.flatnonzero(norms > len(ids) * np.finfo(float).eps)
    if not len(valid):
        model["order_note"] = (
            f"No PC score varies within {field}. Only descriptive correlations are shown."
        )
        return
    order /= np.linalg.norm(order)
    scores = scores[:, valid] / norms[valid]
    rho = np.clip(order @ scores, -1.0, 1.0)
    for axis, value in zip(valid, rho):
        model["tests"][axis]["conditionalRho"] = float(value)
    if model.get("order_note"):
        return  # Repeated or missing subject IDs prevent independent-row inference.

    requested = settings["permutations"]
    count, exact = draw_count(available, requested)
    extreme = np.zeros(len(valid), dtype=int)
    for indices in permutation_batches(len(ids), groups, available, requested, rng):
        extreme += np.sum(
            np.abs(order[indices] @ scores) >= np.abs(rho) - 1e-12, axis=0
        )
    probability = extreme / count if exact else (extreme + 1) / (count + 1)
    model.update(draws=count, exact=exact)
    for axis, value in zip(valid, probability):
        model["tests"][axis]["p"] = float(value)
    if len(valid) < len(model["tests"]):
        model["order_note"] = "Scores constant within blocks have no conditional test."


def _text(value):
    """Normalize strings for comparisons without changing the sample sheet."""
    return "" if value is None else str(value).strip()


def _options(settings, rows):
    """Validate metadata references and bounded numerical choices before work."""
    columns = {key for row in rows for key, value in row.items() if _text(value)}
    defaults = {
        **DEFAULTS,
        "order": "injection_order" if "injection_order" in columns else "",
        "subject": "rat_id" if "rat_id" in columns else "",
        "strata": [s for s in ("sex", "phase") if s in columns],
    }
    opts = {**defaults, **(settings or {})}
    if (
        opts.keys() != defaults.keys()
        or opts["transform"] not in ("Log10", "None")
        or opts["scaling"] not in ("Unit variance", "Pareto", "Center only")
        or opts["missing"] not in ("Complete only", "Replace missing")
        or not isinstance(opts["replacement"], (int, float))
        or isinstance(opts["replacement"], bool)
        or not 0 < opts["replacement"] <= 1
        or not isinstance(opts["components"], int)
        or not 2 <= opts["components"] <= 25
        or not isinstance(opts["permutations"], int)
        or not 99 <= opts["permutations"] <= 9999
    ):
        raise ValueError("Check PCA settings, replacement fraction and permutations.")
    strata = opts["strata"]
    if (
        not isinstance(strata, list)
        or len(strata) > 2
        or any(not isinstance(key, str) or not key for key in strata)
        or len(set(strata)) != len(strata)
    ):
        raise ValueError("Choose up to two distinct stratification factors.")
    for key in [*strata, opts["order"], opts["subject"], opts["orderBlock"]]:
        if not isinstance(key, str) or (key and key not in columns):
            raise ValueError(f"No data in {key}. Check the PCA settings.")
    return opts


def _fit(model, x, settings):
    """Fit one subset from scratch, including its feature-specific floor."""
    if len(x) < 3:
        raise ValueError("At least three samples are needed for this subset.")
    if settings["missing"] == "Complete only":
        x = x[:, ~np.isnan(x).any(axis=0)]
    x = x[:, (x > 0).any(axis=0)]
    if not x.shape[1]:
        raise ValueError("No positive features remain. Check the missing area policy.")
    # A missing peak and a measured zero are distinct. Missing entries only
    # reach this branch if the analyst selected the replacement option.
    replace = np.isnan(x)
    if settings["transform"] == "Log10":
        replace |= x == 0
    if replace.any():
        floor = np.min(x, where=x > 0, initial=np.inf, axis=0)
        np.copyto(x, settings["replacement"] * floor, where=replace)
    if settings["transform"] == "Log10":
        np.log10(x, out=x)
    scores, variance, used = _scores(x, settings["components"], settings["scaling"])
    model.update(
        used=used,
        replaced=int(replace.sum()),
        scores=scores.tolist(),
        variance=variance,
    )


def run(project, mode, settings=None, progress=None):
    """Perform study-wide, within-factor and nested PCA on the active areas."""

    def report(percent, message):
        if progress:
            progress(percent, message)

    report(2, "Matching area columns and metadata")
    processed = project.get("processing", {}).get(mode)
    if processed:
        from .preprocess import processed_features

        features = processed_features(project, mode)
    else:
        features = [
            f
            for f in project["features"].values()
            if f["mode"] == mode and f.get("aligned")
        ]
    metadata = project["samples"][mode]
    if not features or not metadata:
        raise ValueError("Load a feature matrix and the matching sample sheet first.")
    names = list(features[0]["areas"])
    name_set = set(names)
    if not name_set <= metadata.keys() or any(
        f["areas"].keys() != name_set for f in features
    ):
        raise ValueError("Check sample names across the area matrix and metadata.")
    if len(names) > 2000:
        raise ValueError("This desktop PCA supports up to 2,000 injections.")
    opts = _options(settings, [metadata[s] for s in names])
    index = {name: i for i, name in enumerate(names)}
    # Follow the same QC definitions as the selected processing run. When
    # starting directly from an area table, use explicit dilution labels.
    reference, qc = {}, {}
    if processed:
        reference = dict(zip(processed["samples"], processed["reference"]))
        qc = dict(zip(processed["samples"], processed["qc"]))
    bio, pure = [], []
    for name in names:
        row = metadata[name]
        role = _text(row.get("sample_type")).casefold()
        if role in {"blank", "exclude"}:
            continue
        if role == "qc" or qc.get(name):
            undiluted = _text(row.get("dilution")).casefold() in {"pur", "pure", "1"}
            if reference.get(name, undiluted):
                pure.append(name)
        else:
            bio.append(name)
    if len(bio) < 3:
        raise ValueError(
            "At least three biological samples are needed. Check sample types."
        )
    matrix = np.asarray(
        [[f["areas"][s] for s in names] for f in features], dtype=float
    ).T
    if np.isinf(matrix).any() or (matrix < 0).any():
        raise ValueError(
            "PCA requires nonnegative, finite peak areas or missing entries."
        )

    # Each level is refit on its own samples. Never imply that a projection
    # of the global scores is the same as a separately centered subset PCA.
    subsets = [("Biological samples", bio, "study")]
    if pure:
        subsets.append(("Biological + reference QC", bio + pure, "combined"))
    notes = []
    for i in range(len(opts["strata"])):
        fields = opts["strata"][: i + 1]
        groups = {}
        missing = 0
        for name in bio:
            levels = tuple(_text(metadata[name].get(field)) for field in fields)
            if all(levels):
                groups.setdefault(levels, []).append(name)
            else:
                missing += 1
        if missing:
            notes.append(f"{missing} samples lack labels for {' × '.join(fields)}.")
        for levels, ids in sorted(groups.items()):
            title = " · ".join(f"{key} = {v}" for key, v in zip(fields, levels))
            subsets.append((title, ids, "stratum"))
    if len(subsets) > MAX_MODELS:
        raise ValueError(
            f"Choose categorical factors producing at most {MAX_MODELS} fits."
        )

    rng = np.random.default_rng(SEED)
    models, tests = [], []
    for i, (title, ids, kind) in enumerate(subsets):
        report(10 + 85 * i // len(subsets), f"PCA {i + 1}/{len(subsets)} · {title}")
        model = dict(
            title=title,
            ids=ids,
            kind=kind,
            input=len(features),
            used=0,
            scores=[],
            variance=[],
            tests=[],
        )
        models.append(model)
        try:
            _fit(model, matrix[[index[s] for s in ids]], opts)
        except ValueError as exc:
            if kind == "study":
                raise
            model["warning"] = str(exc)
            continue
        if kind != "combined":
            _order_tests(model, metadata, opts, rng)
            tests.extend(t for t in model["tests"] if "p" in t)
        else:
            model["order_note"] = "Order inference is restricted to biological samples."

    # Adjust as one exploratory family, including tests from nested subsets.
    for test, q in zip(tests, _bh([t["p"] for t in tests])):
        test["q"] = q
    report(100, "PCA and injection order checks complete")
    return dict(
        settings=opts,
        seed=SEED,
        source="Filtered" if processed else "Aligned",
        models=models,
        notes=notes,
        tests=len(tests),
    )


def block_scores(project, mode, keys, factor):
    """Describe the entire chosen block, before any significance filtering.

    Use the same biological sample and QC rules as Study PCA. The labels only
    color the plot. A variance-free second component cannot support an ellipse.
    """
    from .io import analysis_inputs

    rows, samples = analysis_inputs(project, mode)
    chosen = set(keys)
    rows = [f for f in rows if f["key"] in chosen]
    if len(samples) < 3 or len(rows) < 2:
        raise ValueError(
            "Choose a block with two retained features and three biological samples or more."
        )
    if len(samples) > 2000 or len(samples) * len(rows) > 5_000_000:
        raise ValueError("Use up to 2,000 samples and 5 million areas per block.")
    if factor and not all(s.get(factor) for s in samples.values()):
        raise ValueError("Complete the group column in Metadata.")
    areas = np.array(
        [[f["areas"].get(s) for s in samples] for f in rows], dtype=float
    ).T
    if np.isinf(areas).any() or np.any(areas < 0):
        raise ValueError("Use non-negative, finite areas or missing values.")
    keep = np.isfinite(areas).all(axis=0) & (np.ptp(areas, axis=0) > 0)
    if keep.sum() < 2:
        raise ValueError("This block needs two varying features with complete areas.")
    scores, variance, used = _scores(np.log2(1 + areas[:, keep]), 2, "Unit variance")
    if len(variance) < 2:
        raise ValueError("Only one independent component. Try a broader block.")
    return {
        "ids": list(samples),
        "groups": [
            str(s[factor]) if factor else "All samples" for s in samples.values()
        ],
        "keys": [row["key"] for row, ok in zip(rows, keep) if ok],
        "scores": scores.tolist(),
        "variance": variance,
        "used": used,
    }
