"""Reversible, single-batch peak area preprocessing for one aligned list.

The source feature dictionaries and metadata are read only. The result contains
the sample permutation, scale denominators, LOWESS knots, corrected areas and
per-feature decisions so each stage can be inspected without repeating the fit.
"""

import math
from collections import defaultdict
from decimal import Decimal, InvalidOperation

import numpy as np

# Numeric cutoffs are inclusive for the retained range except for Pearson r,
# which must strictly exceed pearsonMin. Set optional thresholds to None to
# disable them. Select an internal standard explicitly for each aligned list.
DEFAULTS = dict(
    standard="",
    useQC=True,
    qcLabel="QC",
    referenceLabel="pur",
    minQC=10,
    correct=True,
    fraction=0.75,
    iterations=3,
    rsdStarMax=30.0,
    rsdMax=None,
    pearsonMin=0.0,
    removeUndefined=False,
    factorMin=0.2,
    factorMax=5.0,
)
MAD_SCALE = 1.4826
RSD_DIAGNOSTIC_LIMIT = 30.0
EDGE_QCS = 3
# Limit the working set of each local regression tensor to about 8 MiB.
MAX_WEIGHTS = 1_000_000


def _text(value):
    """Keep numeric zero distinct from a missing metadata cell."""
    return "" if value is None else str(value).strip()


def _settings(options):
    """Validate all UI and saved-project values before calculating anything."""
    cfg = {**DEFAULTS, **(options or {})}
    unknown = cfg.keys() - DEFAULTS.keys()
    if unknown:
        raise ValueError(f"Unknown processing option: {min(unknown)}")
    for key in ("standard", "qcLabel", "referenceLabel"):
        cfg[key] = _text(cfg[key])
    for key in ("useQC", "correct", "removeUndefined"):
        if not isinstance(cfg[key], bool):
            raise ValueError(f"Set {key} to true or false.")
    if cfg["useQC"] and cfg["qcLabel"].casefold() in {"", "blank", "exclude"}:
        raise ValueError("Specify a distinct sample type for the QC injections.")
    for key in (
        "minQC",
        "iterations",
        "fraction",
        "rsdStarMax",
        "rsdMax",
        "pearsonMin",
        "factorMin",
        "factorMax",
    ):
        value = cfg[key]
        if value is None and key not in {"minQC", "iterations", "fraction"}:
            continue
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ValueError(f"Enter a finite number for {key}.")
        if key in {"minQC", "iterations"}:
            if value < 0 or value != int(value):
                raise ValueError(f"Enter a nonnegative integer for {key}.")
            cfg[key] = int(value)
        if key.startswith("rsd") and value < 0:
            raise ValueError("RSD thresholds cannot be negative.")
        if key.startswith("factor") and value <= 0:
            raise ValueError("Correction factor thresholds must be positive.")
    if not 0 < cfg["fraction"] <= 1 or cfg["iterations"] > 20:
        raise ValueError("Use a LOWESS fraction in (0, 1] and 0 to 20 iterations.")
    if cfg["pearsonMin"] is not None and not -1 <= cfg["pearsonMin"] <= 1:
        raise ValueError("Pearson r must be between -1 and 1.")
    if (
        cfg["factorMin"] is not None
        and cfg["factorMax"] is not None
        and cfg["factorMin"] > cfg["factorMax"]
    ):
        raise ValueError("The minimum correction factor exceeds the maximum.")
    return cfg


def _sequence(features, metadata, cfg):
    """Join on exact area keys first, then order injections without closing gaps."""
    names = list(features[0]["areas"])
    if not names:
        raise ValueError("Load a feature table containing injection peak areas.")
    expected = set(names)
    if any(f["areas"].keys() != expected for f in features):
        raise ValueError("All aligned features must have the same area columns.")
    if metadata.keys() != expected and (cfg["useQC"] or metadata):
        unmatched = sorted(expected ^ metadata.keys())
        raise ValueError(
            "Match the sample sheet to peak areas. Check " + ", ".join(unmatched[:5])
        )

    orders = {}
    seen = set()
    sample_ids = set()
    for name in names:
        row = metadata.get(name, {})
        kind = _text(row.get("sample_type")).casefold()
        if kind in {"blank", "exclude"}:
            continue
        if "sample_id" in row:
            sample_id = _text(row["sample_id"])
            if not sample_id or sample_id in sample_ids:
                raise ValueError(f"Missing or duplicate sample ID for {name}.")
            sample_ids.add(sample_id)
        if cfg["useQC"] and not kind:
            raise ValueError(f"Set the sample type for {name} before QC processing.")
        order = _text(row.get("injection_order"))
        if not order and not (cfg["useQC"] and cfg["correct"]):
            orders[name] = None
            continue
        try:
            position = Decimal(order)
        except InvalidOperation:
            position = Decimal(0)
        if not (
            position.is_finite()
            and 0 < position < 2**53
            and position == position.to_integral_value()
        ):
            raise ValueError(
                f"Missing or invalid injection order for {name}. Use positive integers."
            )
        if position in seen:
            raise ValueError(
                f"Duplicate injection order {int(position)}. Resolve it in the sample sheet."
            )
        seen.add(position)
        orders[name] = int(position)
    if not orders:
        raise ValueError("Include at least one injection.")

    # Unordered samples may be inspected when drift correction is disabled.
    names = sorted(orders, key=lambda name: orders[name] or math.inf)
    rows = [metadata.get(name, {}) for name in names]
    kinds = [_text(row.get("sample_type")) or "Sample" for row in rows]
    labels = [_text(row.get("dilution")) for row in rows]
    qc = np.array([s.casefold() == cfg["qcLabel"].casefold() for s in kinds])
    pure = qc & [s.casefold() == cfg["referenceLabel"].casefold() for s in labels]
    groups = [
        f"{kind} {label}".strip() if is_qc else kind
        for kind, label, is_qc in zip(kinds, labels, qc)
    ]
    if cfg["useQC"]:
        if not pure.any():
            raise ValueError(
                "No matching reference QCs. Check the sample type and dilution labels or disable QC processing."
            )
        if cfg["minQC"] > pure.sum():
            raise ValueError(
                f"Only {pure.sum()} reference QCs. Lower minimum detection or revise the sample sheet."
            )
    return names, rows, [orders[name] for name in names], groups, qc, pure


def _series(rows, qc, pure):
    """Use complete concentration series only, retaining the original raw areas.

    A replicate identifier links the same QC across concentrations. Reference
    QCs without diluted partners still inform drift and precision estimates.
    """
    concentrations = {}
    series = defaultdict(list)
    for i in np.flatnonzero(qc):
        row = rows[i]
        factor = _text(row.get("dilution_factor"))
        label = _text(row.get("dilution"))
        try:
            # Support numeric metadata and conventional fraction labels.
            text = (factor or ("1" if pure[i] else label)).replace(",", ".")
            numerator, separator, denominator = text.partition("/")
            value = float(numerator)
            if separator:
                value /= float(denominator)
            if value <= 0 or not math.isfinite(value):
                raise ValueError
        except (ValueError, ZeroDivisionError, OverflowError):
            if not factor:
                continue
            raise ValueError(
                f"Invalid dilution factor {factor}. Use a positive concentration."
            ) from None
        concentrations[i] = value
        replicate = _text(row.get("replicate"))
        if replicate:
            series[replicate].append(i)

    levels = set(concentrations.values())
    indices = []
    if len(levels) >= 3:
        for members in series.values():
            if (
                len(members) == len(levels)
                and {concentrations[i] for i in members} == levels
            ):
                indices.extend(members)
    return indices, np.array([concentrations[i] for i in indices], dtype=float)


def _finite(value):
    """Encode unestimable diagnostics as JSON null, never as zero."""
    return float(value) if math.isfinite(value) else None


def _standard_report(scale, groups):
    """Summarize the internal standard in each biological or QC dilution group."""
    report = []
    members = defaultdict(list)
    for i, group in enumerate(groups):
        members[group].append(i)
    for group, indices in members.items():
        values = scale[indices]
        mean = values.mean()
        report.append(
            dict(
                group=group,
                n=len(values),
                detected=int((values > 0).sum()),
                mean=float(mean),
                median=float(np.median(values)),
                rsd=_finite(100 * values.std(ddof=1) / mean)
                if len(values) > 1
                else None,
            )
        )
    return report


def _precision(data, include_robust=True):
    """Compute classical and median-based QC dispersion by row, retaining zeros."""
    n = len(data)
    mean, rsd, robust = np.full((3, n), np.nan)
    finite = np.isfinite(data)
    count = finite.sum(axis=1)
    use = count > 0
    if use.any():
        mean[use] = np.nansum(data[use], axis=1) / count[use]
        multiple = (count > 1) & (mean > 0)
        rsd[multiple] = 100 * np.nanstd(data[multiple], axis=1, ddof=1) / mean[multiple]
    if include_robust and use.any():
        # Ignore absent values, but let genuine zeros affect the median and MAD.
        median = np.nanmedian(data[use], axis=1)
        mad = np.nanmedian(np.abs(data[use] - median[:, None]), axis=1)
        robust[use] = 100 * MAD_SCALE * mad / np.where(median > 0, median, np.nan)
    return mean, rsd, robust


def _dilution(y, concentration):
    """Pearson r is a descriptive QC screen, with no inference on replicates."""
    valid = np.isfinite(y)
    n = valid.sum(axis=1)
    levels = np.zeros(len(y), dtype=int)
    for level in np.unique(concentration):
        levels += valid[:, concentration == level].any(axis=1)
    r = np.full(len(y), np.nan)
    use = levels >= 3
    if use.any():
        # Center each row on its own observed pairs to handle missing areas.
        x = np.where(valid[use], concentration, np.nan)
        y = y[use]
        varying = np.nanmax(y, axis=1) > np.nanmin(y, axis=1)
        dx = np.nan_to_num(x - np.nanmean(x, axis=1, keepdims=True))
        dy = np.nan_to_num(y - np.nanmean(y, axis=1, keepdims=True))
        scale = np.linalg.norm(dx, axis=1) * np.linalg.norm(dy, axis=1)
        cov = (dx * dy).sum(axis=1)
        r[use] = np.clip(cov / np.where(varying & (scale > 0), scale, np.nan), -1, 1)
    return n, levels, r


def _lowess(x, y, fraction, iterations):
    """Fit robust local linear regressions to rows of sorted positive QC logs.

    Fit many ions together, with a different set of valid QC orders per row.
    Within each local neighborhood the linear prediction at x0 is the weighted
    mean of y plus (x0 - mean_x) times the weighted regression slope. Combining
    these into projection weights avoids solving a separate linear system at
    each QC. Only the residual weights change during robustification.
    """
    batch, n = y.shape
    k = max(2, int(n * fraction + 1e-10))
    stride = max(1, MAX_WEIGHTS // (batch * n))
    robust = np.ones_like(y)
    fitted = np.empty_like(y)
    base = None
    for step in range(iterations + 1):
        for start in range(0, n, stride):
            targets = slice(start, start + stride)
            center = x[:, targets, None]
            if base is None or stride < n:
                # The kth distance sets the kernel radius. The weight there
                # is exactly zero, including any neighbors tied at that edge.
                distance = np.abs(center - x[:, None, :])
                radius = np.partition(distance, k - 1, axis=2)[:, :, k - 1, None]
                u = np.minimum(distance / radius, 1.0)
                w = 1 - u * u * u
                base = w * w * w
            weights = base * robust[:, None, :]
            usable = (weights > 1e-12).sum(axis=2) >= 2
            total = weights.sum(axis=2, keepdims=True)
            weights /= np.where(total > 0, total, 1)
            mean = np.sum(weights * x[:, None, :], axis=2, keepdims=True)
            dx = x[:, None, :] - mean
            var = np.sum(weights * dx**2, axis=2, keepdims=True)
            weights *= 1 + (center - mean) * dx / np.maximum(var, 1e-12)
            predicted = np.sum(weights * y[:, None, :], axis=2)
            # With fewer than two effective neighbors no slope is identifiable.
            fitted[:, targets] = np.where(usable, predicted, y[:, targets])
        if step < iterations:
            residual = np.abs(y - fitted)
            scale = 6 * np.median(residual, axis=1, keepdims=True)
            relative = np.divide(
                residual, scale, out=(residual > 0).astype(float), where=scale > 0
            )
            robust = (1 - np.minimum(relative, 1.0) ** 2) ** 2
    return fitted


def _correct(data, ids, order, pure, detected, cfg, notify, warnings):
    """Apply QC-RLSC to sufficiently observed rows and retain fitted QC knots."""
    curves = {}
    effects = [
        dict(
            correction="Off",
            reference=None,
            first=None,
            last=None,
            minFactor=None,
            maxFactor=None,
            poorEdge=False,
        )
        for _ in data
    ]
    if not (cfg["useQC"] and cfg["correct"]):
        return data, curves, effects

    corrected = data.copy()
    positions = np.asarray(order, dtype=float)
    qc_positions = positions[pure]
    signal = data[:, pure]
    batches = defaultdict(list)
    sparse = 0
    for i, count in enumerate(detected):
        if not count:
            effects[i]["correction"] = "Undetected"
        elif count < cfg["minQC"]:
            effects[i]["correction"] = "Insufficient QC points"
        elif int(count * cfg["fraction"] + 1e-10) < 4:
            # With k <= 3 the outer tricube weight is zero. At most two points
            # inform a line and fitting through the target can erase all drift.
            effects[i]["correction"] = "Insufficient LOWESS span"
            sparse += 1
        else:
            batches[int(count)].append(i)
    if sparse:
        warnings.append(
            f"Skipped correction for {sparse} features with fewer than four QC points in the LOWESS span."
        )

    total = sum(map(len, batches.values()))
    done = 0
    for count, indices in batches.items():
        # Equal numbers of observed QCs allow rectangular batches, even when
        # the missing injections differ across features.
        size = min(512, max(1, MAX_WEIGHTS // count**2))
        for offset in range(0, len(indices), size):
            batch = indices[offset : offset + size]
            row, col = np.nonzero(signal[batch] > 0)
            x = qc_positions[col].reshape(-1, count)
            y = signal[batch][row, col].reshape(-1, count)
            log_fit = _lowess(x, np.log(y), cfg["fraction"], cfg["iterations"])
            reference = np.median(y, axis=1)
            # Interpolate in log space and hold the nearest end value outside
            # the measured QC range. No extrapolation of an end slope.
            prediction = np.array(
                [
                    np.interp(positions, knots, values)
                    for knots, values in zip(x, log_fit)
                ]
            )
            with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
                fitted = np.exp(log_fit)
                factors = reference[:, None] / np.exp(prediction)
                adjusted = data[batch] * factors
            valid = (np.isfinite(factors) & (factors > 0)).all(axis=1)
            valid &= np.isfinite(adjusted).sum(axis=1) == np.isfinite(data[batch]).sum(
                axis=1
            )
            low, high = factors.min(axis=1), factors.max(axis=1)
            for j, i in enumerate(batch):
                if not valid[j]:
                    effects[i]["correction"] = "Invalid correction factors"
                    continue
                corrected[i] = adjusted[j]
                curves[ids[i]] = np.column_stack((x[j], fitted[j])).tolist()
                first, last = int(x[j, 0]), int(x[j, -1])
                effects[i].update(
                    correction="Corrected",
                    reference=float(reference[j]),
                    first=first,
                    last=last,
                    minFactor=float(low[j]),
                    maxFactor=float(high[j]),
                    poorEdge=bool(
                        first > qc_positions[EDGE_QCS - 1]
                        or last < qc_positions[-EDGE_QCS]
                    ),
                )
            done += len(batch)
            notify(
                24 + int(43 * done / total),
                f"Correcting QC drift · {done:,} / {total:,}",
            )
    return corrected, curves, effects


def _screen(ids, data, corrected, pure, effects, dilution, cfg):
    """Return all QC diagnostics and count each exclusion and their union."""
    n_qc = int(pure.sum())
    mean, rsd, robust = _precision(corrected[:, pure])
    if corrected is data:
        before = rsd
    else:
        mean, before, _ = _precision(data[:, pure], include_robust=False)
    detected = (data[:, pure] > 0).sum(axis=1)
    points, levels, r = dilution
    use = cfg["useQC"]
    # The first detectability step only asks for a positive QC mean. The
    # minimum positive count is a separate rule in the later stability screen.
    initial = (mean > 0) if use else np.ones(len(ids), dtype=bool)
    reasons = [[] for _ in ids]
    metrics = []
    summary = dict(
        normalized=len(ids),
        detected=int(initial.sum()),
        corrected=0,
        referenceQCs=n_qc,
        failDetection=0,
        failRsd=0,
        failRsdStar=0,
        failDilution=0,
        extreme=0,
        additionalExtreme=0,
        retainedPoorEdge=0,
    )
    for i, label in enumerate(ids):
        effect = effects[i]
        causes = reasons[i]
        if not initial[i]:
            causes.append("No positive reference QC")
        elif use:
            if detected[i] < cfg["minQC"]:
                summary["failDetection"] += 1
                causes.append("QC detection")
            for values, cutoff, failure, label_rsd in (
                (robust, cfg["rsdStarMax"], "failRsdStar", "RSD*"),
                (rsd, cfg["rsdMax"], "failRsd", "RSD"),
            ):
                # The reference notebook reports classical RSD > 30% even
                # when it does not exclude on that basis.
                if not math.isfinite(values[i]) or values[i] > (
                    RSD_DIAGNOSTIC_LIMIT if cutoff is None else cutoff
                ):
                    summary[failure] += 1
                    if cutoff is not None:
                        causes.append(label_rsd)
            if cfg["pearsonMin"] is not None and (
                r[i] <= cfg["pearsonMin"]
                or (cfg["removeUndefined"] and not math.isfinite(r[i]))
            ):
                summary["failDilution"] += 1
                causes.append("Dilution response")
            if effect["correction"] == "Invalid correction factors":
                causes.append("Invalid correction")
            if effect["correction"] == "Corrected":
                summary["corrected"] += 1
                if (
                    cfg["factorMin"] is not None
                    and effect["minFactor"] < cfg["factorMin"]
                    or cfg["factorMax"] is not None
                    and effect["maxFactor"] > cfg["factorMax"]
                ):
                    summary["extreme"] += 1
                    summary["additionalExtreme"] += int(not causes)
                    causes.append("Extreme factor")
            if not causes and effect["poorEdge"]:
                summary["retainedPoorEdge"] += 1
        metrics.append(
            dict(
                id=label,
                detected=int(detected[i]),
                percent=100 * int(detected[i]) / n_qc if n_qc else None,
                mean=_finite(mean[i]),
                rsdBefore=_finite(before[i]),
                rsd=_finite(rsd[i]),
                rsdStar=_finite(robust[i]),
                pearson=_finite(r[i]),
                points=int(points[i]),
                levels=int(levels[i]),
                retained=not causes,
                reasons=causes,
                **effect,
            )
        )
    keep = np.array([not row for row in reasons])
    summary["retained"] = int(keep.sum())
    return metrics, summary, initial, keep


def run(project, mode, settings=None, progress=None):
    """Calculate all stages on the original areas and return a JSON-safe result.

    Pass a callback taking integer percent and a human-readable step. Raising
    from the callback cancels the run without touching the previous analysis.
    """
    from .study_pca import quality

    notify = progress or (lambda percent, step: None)
    notify(3, "Checking area columns and injection order")
    cfg = _settings(settings)
    features = [
        f
        for f in project["features"].values()
        if f["mode"] == mode and f.get("aligned")
    ]
    if not features:
        raise ValueError(f"Load a {mode} aligned peak area table before processing.")
    names, rows, order, groups, qc, pure = _sequence(
        features, project["samples"][mode], cfg
    )
    ids = [f["id"] for f in features]
    raw = np.array(
        [[f["areas"][name] for name in names] for f in features], dtype=float
    )
    if np.isinf(raw).any() or (raw < 0).any():
        raise ValueError(
            "Peak areas must be nonnegative and finite. Missing cells may be empty."
        )
    warnings = []
    if len(names) != len(features[0]["areas"]):
        warnings.append(
            f"Skipped {len(features[0]['areas']) - len(names)} blank or excluded injections."
        )

    notify(10, "Assessing the internal standard")
    scale = np.ones(len(names))
    report = []
    selected = np.ones(len(ids), dtype=bool)
    if cfg["standard"]:
        if cfg["standard"] not in ids:
            raise ValueError("Internal standard row ID missing from this aligned list.")
        index = ids.index(cfg["standard"])
        scale = raw[index]
        invalid = np.flatnonzero(~np.isfinite(scale) | (scale <= 0))
        if len(invalid):
            examples = ", ".join(names[i] for i in invalid[:5])
            raise ValueError(
                f"The internal standard needs a positive area in every injection. Check {examples}."
            )
        report = _standard_report(scale, groups)
        selected[index] = False
        ids.pop(index)
    if not ids:
        raise ValueError("Include at least one feature besides the internal standard.")
    normalized = raw
    if cfg["standard"]:
        # Boolean indexing makes a new array. Divide this copy in place to
        # avoid allocating a second full table during normalization.
        normalized = raw[selected]
        with np.errstate(over="ignore"):
            normalized /= scale
        if np.isinf(normalized).any():
            raise ValueError("Nonfinite normalized areas. Check the internal standard.")

    notify(19, "Checking reference QC detection")
    detected = (normalized[:, pure] > 0).sum(axis=1)
    corrected, curves, effects = _correct(
        normalized, ids, order, pure, detected, cfg, notify, warnings
    )
    notify(70, "Measuring QC stability and dilution response")
    indices, factors = _series(rows, qc, pure) if cfg["useQC"] else ([], np.array([]))
    if cfg["useQC"] and not indices and cfg["pearsonMin"] is not None:
        if cfg["removeUndefined"]:
            raise ValueError(
                "No complete QC dilution series. Check replicate and concentration labels or retain undefined correlations."
            )
        warnings.append(
            "No complete QC series with at least three concentrations. Dilution correlations are undefined."
        )
    # Keep concentrations aligned with the rest of the sheet for inspection.
    # Fetch only dilution columns before selecting feature rows.
    concentration = [None] * len(names)
    for column, factor in zip(indices, factors):
        concentration[column] = float(factor)
    dilution = _dilution(raw[:, indices][selected], factors)
    metrics, summary, initial, keep = _screen(
        ids, normalized, corrected, pure, effects, dilution, cfg
    )
    summary.update(input=len(features), dilutionQCs=len(indices))
    if not keep.any():
        warnings.append(
            "No features passed. Inspect the exclusion reasons before changing cutoffs."
        )

    # Retain QC-only scores at all four stages, without storing four copies of
    # the complete area matrix. Missing values are never filled in the result.
    qc_pca = {}
    for step, (label, matrix, mask) in enumerate(
        (
            ("Raw", raw, None),
            ("Normalized", normalized, None),
            ("Corrected", corrected, initial),
            ("Filtered", corrected, keep),
        )
    ):
        notify(76 + 5 * step, f"QC PCA · {label}")
        if mask is not None and not mask.all():
            matrix = matrix[mask]
        qc_pca[label] = quality(matrix.T, names, pure, qc)

    notify(96, "Preparing corrected areas and the feature audit")
    # A missing peak is not a measured zero. Use null in JSON at those indices.
    missing = np.isnan(corrected)
    if missing.any():
        corrected = corrected.astype(object)
        corrected[missing] = None
    result = dict(
        settings=cfg,
        samples=names,
        order=order,
        groups=groups,
        qc=qc.tolist(),
        reference=pure.tolist(),
        concentration=concentration,
        scale=scale.tolist(),
        standard=report,
        summary=summary,
        quality=qc_pca,
        curves=curves,
        metrics=metrics,
        matrix=dict(zip(ids, corrected.tolist())),
        warnings=warnings,
    )
    notify(100, f"Retained {summary['retained']:,} features")
    return result


def run_with_pca(project, mode, settings=None, pca_settings=None, progress=None):
    """Run both stages as one job, always deriving PCA from the new matrix.

    An ineligible Study PCA leaves a valid processing audit to inspect. A
    cancellation propagates out of either stage without publishing a result.
    """
    from . import study_pca

    def report(percent, message):
        if progress:
            progress(percent, message)

    result = run(
        project,
        mode,
        settings,
        lambda n, msg: report(2 + round(0.68 * n), f"1/2 · Processing · {msg}"),
    )
    if not result["summary"]["retained"]:
        result["pcaIssue"] = (
            "No features passed. Review the Feature audit in Processing."
        )
    else:
        # A shallow view shares the unmodified input observations. Replace the
        # old processing result only here, so no previous fit can leak through.
        study = {**project, "processing": {mode: result}}
        try:
            result["studyPca"] = study_pca.run(
                study,
                mode,
                pca_settings,
                lambda n, msg: report(70 + round(0.29 * n), f"2/2 · Study PCA · {msg}"),
            )
        except (ValueError, np.linalg.LinAlgError) as exc:
            result["pcaIssue"] = str(exc)
    if "pcaIssue" in result:
        report(100, "Processing complete · Study PCA skipped")
    else:
        report(100, "Processing and Study PCA complete")
    return result


def processed_features(project, mode, result=None):
    """Read corrected retained areas while preserving original IDs and evidence.

    Includes biological samples and QC injections. Downstream studies should
    select the relevant samples for each model, including its metadata rows.
    """
    if result is None:
        result = project.get("processing", {}).get(mode)
    if not result:
        return [
            f
            for f in project["features"].values()
            if f["mode"] == mode and f.get("aligned")
        ]
    output = []
    for row in result["metrics"]:
        if row["retained"]:
            label = row["id"]
            original = project["features"][f"{mode}/{label}"]
            areas = dict(zip(result["samples"], result["matrix"][label], strict=True))
            output.append(dict(original, areas=areas))
    return output
