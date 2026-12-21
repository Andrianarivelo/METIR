"""Pair-specific, additive ordinary least squares with HC3 uncertainty.

The coefficient is the comparison minus reference difference at equal nuisance
values. Inference uses independent rows and a residual-df t approximation.
The PCA and heatmap display the observed, transformed pair, without residualizing.
"""

from dataclasses import dataclass

import numpy as np
from scipy.special import stdtr, stdtrit

from . import design, stats
from .study_pca import _text

# Reject numerically singular leave-one-out fits before dividing by 1 - h.
LEVERAGE_TOL = 1e-10
HIGH_LEVERAGE = 0.8
SMALL_DF = 10
CONFIDENCE = 0.95


@dataclass
class _Contrast:
    """Keep the fitted basis out of the portable diagnostic report."""

    pair: dict
    labels: list
    adjust: list
    report: dict
    basis: np.ndarray
    weight: np.ndarray
    leverage: np.ndarray


def _pair(metadata, factor, contrasts):
    """Select the comparison before checking nuisance values or peak areas."""
    if (
        not isinstance(factor, str)
        or not factor.strip()
        or not isinstance(contrasts, (list, tuple))
        or len(contrasts) != 2
    ):
        raise ValueError("Choose a grouping field and two distinct groups.")
    labels = [_text(c) for c in contrasts]
    if not all(labels) or labels[0] == labels[1]:
        raise ValueError("Choose two distinct nonempty groups.")
    biological = {
        name: row
        for name, row in metadata.items()
        if _text(row.get("sample_type")).casefold() not in {"qc", "blank", "exclude"}
    }
    groups = design._values(biological.values(), factor)
    pair = {
        name: {**row, factor: group}
        for (name, row), group in zip(biological.items(), groups)
        if group in labels
    }
    counts = [sum(row[factor] == label for row in pair.values()) for label in labels]
    if min(counts) < 2:
        raise ValueError("Each selected group needs at least two independent samples.")
    if len(pair) > design.MAX_SAMPLES:
        raise ValueError(f"Use at most {design.MAX_SAMPLES:,} samples per contrast.")
    for field in ("sample_id", "rat_id", "subject_id", "participant_id"):
        ids = [_text(row.get(field)) for row in pair.values()]
        if any(ids) and (not all(ids) or len(set(ids)) != len(ids)):
            raise ValueError(
                f"Missing or repeated {field}. HC3 requires independent samples."
            )
    return pair, labels, counts


def _design(metadata, factor, contrasts, adjust, covariates):
    """Validate the design and share its decomposition across all feature tests."""
    pair, labels, counts = _pair(metadata, factor, contrasts)
    adjust = design._names(adjust, "categorical adjustment")
    covariates = design._names(covariates, "numeric covariate")
    if len(adjust) >= design.MAX_FACTORS or len(covariates) > design.MAX_COVARIATES:
        raise ValueError(
            f"Choose up to {design.MAX_FACTORS - 1} categorical adjustments "
            f"and {design.MAX_COVARIATES} numeric covariates."
        )
    names = [factor, *adjust, *covariates]
    if len(set(names)) != len(names):
        raise ValueError("Choose distinct fields for the contrast and all adjustments.")
    rows = list(pair.values())
    n = len(rows)
    # Apply the same marginal and conditional injection-block checks as ASCA+.
    # These are warnings about design support, without imposing permutations.
    report = dict(covariates=covariates, warnings=[], orderWarnings=[])
    warnings = report["warnings"]
    categories = {key: design._values(rows, key) for key in [factor, *adjust]}
    design._order_check(rows, categories, report)
    if adjust:
        strata = [
            {tuple(row[k] for k in adjust) for row in rows if row[factor] == label}
            for label in labels
        ]
        if strata[0] != strata[1]:
            warnings.append(
                "Some adjustment strata contain only one group. The contrast assumes "
                "a common additive group effect across strata."
            )
    # Treatment coding makes coefficient 1 the signed difference itself.
    group = np.array([s[factor] == labels[1] for s in rows])
    columns = [np.ones(n), group]
    for field in adjust:
        try:
            columns.append(design._code(categories[field]))
        except ValueError:
            raise ValueError(
                f"Check {field}. Each adjustment needs 2 to {design.MAX_LEVELS} nonempty levels in this pair."
            ) from None
    for field in covariates:
        values = design._numeric(rows, field)
        if field != "injection_order" and (
            values[group].max() < values[~group].min()
            or values[~group].max() < values[group].min()
        ):
            warnings.append(
                f"The {field} ranges do not overlap. The estimate relies on extrapolation."
            )
        columns.append(values)
    x = np.column_stack(columns)
    p = x.shape[1]
    if p >= n:
        raise ValueError(
            "No residual degrees of freedom. Reduce the adjustment fields."
        )

    # The left singular vectors span the fitted space. Row-wise sums of squares
    # give leverage without building an n by n hat matrix.
    u, s, vt = np.linalg.svd(x, full_matrices=False)
    rank = int(np.sum(s > s[0] * max(x.shape) * np.finfo(float).eps))
    if rank != p:
        raise ValueError("Rank-deficient design. Check confounded or redundant fields.")
    leverage = (u**2).sum(axis=1)
    highest = float(leverage.max())
    if highest >= 1 - LEVERAGE_TOL:
        raise ValueError(
            "Unit leverage makes HC3 undefined. Check singleton levels or extreme covariates."
        )
    if highest >= HIGH_LEVERAGE:
        warnings.append("High leverage. Individual samples may dominate the estimate.")
    if n - p < SMALL_DF:
        warnings.append(
            "Few residual degrees of freedom. HC3 t tests and intervals are approximate."
        )
    condition = float(s[0] / s[-1])
    if condition >= design.REJECT_CONDITION:
        raise ValueError(
            "The design is too ill-conditioned. Remove near-collinear terms."
        )
    inverse = (vt.T / s) @ u.T
    spread = ((x[:, 1:] - x[:, 1:].mean(axis=0)) ** 2).sum(axis=0)
    max_vif = float((spread * (inverse[1:] ** 2).sum(axis=1)).max())
    if condition >= design.WARN_CONDITION or max_vif >= design.WARN_VIF:
        warnings.append(
            f"Possible collinearity. Condition number {condition:.3g}, "
            f"maximum coding-column VIF {max_vif:.3g}."
        )
    report.update(
        n=n,
        counts=counts,
        columns=p,
        rank=rank,
        df=n - rank,
        maxLeverage=highest,
        condition=condition,
        maxVif=max_vif,
    )
    return _Contrast(pair, labels, adjust, report, u, inverse[1], leverage)


def diagnose(metadata, factor, contrasts, *, adjust=None, covariates=None):
    """Preview pair size, rank, residual degrees of freedom and model warnings."""
    return _design(metadata, factor, contrasts, adjust, covariates).report


def explore(
    features,
    metadata,
    factor,
    contrasts,
    normalization,
    missing,
    scaling,
    *,
    progress=None,
    adjust=None,
    covariates=None,
):
    """Test transformed peak areas and rank the descriptive heatmap by HC3 p."""
    model = _design(metadata, factor, contrasts, adjust, covariates)
    pair, report = model.pair, model.report
    if scaling not in ("Unit variance", "Center only"):
        raise ValueError("Unknown PCA scaling method.")
    selected = []
    for feature in features:
        areas = feature["areas"]
        if not pair.keys() <= areas.keys() <= metadata.keys():
            raise ValueError(
                "Area names must match the sample sheet for this contrast."
            )
        selected.append(dict(key=feature["key"], areas={k: areas[k] for k in pair}))

    df = report["df"]
    critical = stdtrit(df, (1 + CONFIDENCE) / 2)
    intervals = []

    def hc3(y):
        """Evaluate the contrast and diagonal HC3 sandwich for all columns."""
        # Centering the response changes only the intercept and protects the
        # residual calculation from large common feature offsets.
        centered = y - y.mean(axis=0)
        delta = model.weight @ centered
        residual = centered - model.basis @ (model.basis.T @ centered)
        influence = residual * (model.weight / (1 - model.leverage))[:, None]
        se = np.linalg.norm(influence, axis=0)
        # A perfect fit has no estimable sampling variability. Keep it in the
        # BH family with p=1 while suppressing its intervals and significance.
        size = np.linalg.norm(centered, axis=0) * np.linalg.norm(model.weight)
        valid = np.isfinite(se) & (se > 1e-12 * size)
        ps = np.ones(len(delta))
        ps[valid] = 2 * stdtr(df, -np.abs(delta[valid] / se[valid]))
        for value, error, ok in zip(delta, se, valid):
            intervals.append(
                (float(value - critical * error), float(value + critical * error))
                if ok
                else (None, None)
            )
        return delta, valid, ps

    # Share filtering, normalization, log transform, PCA, BH adjustment and
    # heatmap clustering with Welch after restricting the full matrix to the pair.
    result = stats.explore(
        selected,
        pair,
        factor,
        model.labels,
        normalization,
        missing,
        scaling,
        progress=progress,
        test=hc3,
    )
    for row, (low, high) in zip(result["tests"], intervals, strict=True):
        row.update(low=low, high=high)
    warnings = [*report["warnings"], *report["orderWarnings"]]
    skipped = sum(not row["valid"] for row in result["tests"])
    if skipped:
        warnings.append(
            f"{skipped} features lack estimable uncertainty. Counted at p=1 for BH."
        )
    result.update(
        method="OLS HC3",
        adjust=model.adjust,
        covariates=report["covariates"],
        design=report,
        df=df,
        warnings=warnings,
    )
    return result
