"""Model construction and preflight checks shared by the ASCA+ preview and fit.

The public report contains only portable JSON values. Matrix algebra and sample
indices stay local, and no feature measurements are needed to inspect a design.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations, permutations, product
import math

import numpy as np


# Bound interactive workload *before* allocating Cartesian product columns.
MAX_FACTORS = 5
MAX_COVARIATES = 8
MAX_COLUMNS = 256
MAX_SAMPLES = 2000
MAX_LEVELS = 24
MAX_CELL_ROWS = 48
WARN_CONDITION = 30.0
REJECT_CONDITION = 1e8
WARN_VIF = 10.0


@dataclass
class Design:
    """Linear algebra from the validated design, shared across term tests."""

    matrix: np.ndarray
    inverse: np.ndarray
    basis: np.ndarray
    slices: dict
    labels: dict
    groups: list


def _names(values, role):
    """Check role names before using them as metadata keys or term labels."""
    if values is None:
        return []
    if (
        not isinstance(values, (tuple, list))
        or any(not isinstance(x, str) or not x.strip() for x in values)
        or len(set(values)) != len(values)
    ):
        raise ValueError(f"Select distinct {role} columns.")
    return list(values)


def _values(rows, field):
    """Keep legitimate zero labels, and reject blank or nonfinite values."""
    result = []
    for row in rows:
        raw = row.get(field)
        label = "" if raw is None else str(raw).strip()
        if not label or (isinstance(raw, float) and not math.isfinite(raw)):
            raise ValueError(f"Missing values in {field}. Complete the metadata first.")
        result.append(label)
    return result


def _code(values):
    """Sum contrasts, with the last sorted level represented by minus ones."""
    levels, index = np.unique(values, return_inverse=True)
    if not 2 <= len(levels) <= MAX_LEVELS or any(not v for v in levels):
        raise ValueError(f"Each factor needs 2–{MAX_LEVELS} nonempty levels.")
    codes = np.vstack([np.eye(len(levels) - 1), -np.ones(len(levels) - 1)])
    return codes[index]


def _check_subjects(rows):
    """Reject known repeated subjects, even in a direct ASCA+ API call.

    An entirely blank optional ID field carries no information. When the
    investigator has supplied IDs, a partially filled field or duplicate
    cannot safely be treated as evidence of independent biological units.
    """
    for field in ("rat_id", "subject_id", "participant_id"):
        ids = [row.get(field) for row in rows]
        if not any(value is not None and str(value).strip() for value in ids):
            continue
        if len(set(_values(rows, field))) != len(rows):
            raise ValueError(
                f"Repeated {field} values require a repeated-measures model. "
                "Restricting permutations alone cannot make samples independent."
            )


def _numeric(rows, field):
    """Z-score a continuous nuisance variable, preserving the original units in metadata."""
    values = _values(rows, field)
    try:
        x = np.asarray([v.replace(",", ".") for v in values], dtype=float)
    except ValueError as exc:
        raise ValueError(f"Use numeric values for covariate {field}.") from exc
    if not np.isfinite(x).all():
        raise ValueError(f"Use finite values for covariate {field}.")
    # A common initial scale prevents overflow on large, finite input values.
    x /= np.max(np.abs(x)) or 1.0
    x -= x.mean()
    sd = x.std()
    if sd <= np.finfo(float).eps:
        raise ValueError(f"Covariate {field} is constant or has negligible spread.")
    return x / sd


def _order_check(rows, labels, report):
    """Find nonoverlapping runs globally and inside combinations of other factors."""
    field = next(
        (
            name
            for row in rows
            for name in row
            if name.casefold().replace("_", "").replace(" ", "") == "injectionorder"
        ),
        None,
    )
    if not field or not any(str(row.get(field) or "").strip() for row in rows):
        return
    adjusted = field in report["covariates"]
    try:
        order = np.asarray(_values(rows, field), dtype=float)
        valid = (
            np.isfinite(order).all()
            and (order > 0).all()
            and (order < 2**53).all()
            and (order == np.floor(order)).all()
            and len(set(order)) == len(rows)
        )
    except ValueError:
        valid = False
    if not valid:
        message = (
            "Injection order needs a distinct positive integer per biological sample."
        )
        if adjusted:
            raise ValueError(message)
        report["warnings"].append(message + " Order confounding was not assessed.")
        return

    # Report the simplest conditioning set revealing each factor's separation.
    # An overall overlap can conceal blocks within, for instance, sex and phase.
    for factor, values in labels.items():
        others = [key for key in labels if key != factor]
        found = False
        for size in range(len(others) + 1):
            for keys in combinations(others, size):
                by_stratum = defaultdict(lambda: defaultdict(list))
                for i, level in enumerate(values):
                    key = tuple(labels[k][i] for k in keys)
                    by_stratum[key][level].append(int(order[i]))
                for key, groups in by_stratum.items():
                    if len(groups) < 2 or min(map(len, groups.values())) < 2:
                        continue
                    ranges = sorted((min(v), max(v), k) for k, v in groups.items())
                    if all(a[1] < b[0] for a, b in zip(ranges, ranges[1:])):
                        within = ", ".join(f"{k} = {v}" for k, v in zip(keys, key))
                        context = f" within {within}" if keys else ""
                        bounds = ", ".join(f"{k} {a}–{b}" for a, b, k in ranges)
                        report["orderWarnings"].append(
                            f"Separate injection ranges for {factor}{context} ({bounds})."
                        )
                        found = True
                        break
                if found:
                    break
            if found:
                break
    if report["orderWarnings"]:
        report["warnings"].append(
            "Acquisition drift and biological effects may be confounded. "
            "Linear adjustment for injection order cannot separate arbitrary drift "
            "from effects in nonoverlapping runs."
        )
    elif adjusted:
        report["warnings"].append(
            "A linear order covariate assumes a common slope. Check residual drift."
        )
    return order.astype(np.int64).tolist()


def _cell_view(labels, counts, order):
    """Keep a bounded, anonymous summary of support for each design cell.

    The inference uses every row. The visual preview prioritizes missing
    combinations, then small groups. It never expands a large Cartesian
    product just to find absent combinations.
    """
    columns = [sorted(set(values)) for values in labels.values()]
    missing = []
    for cell in product(*columns):
        if cell not in counts:
            missing.append(cell)
            if len(missing) == 8:
                break
    positions = defaultdict(list)
    if order:
        for cell, value in zip(zip(*labels.values()), order):
            positions[cell].append(value)
    kept = sorted(counts, key=lambda cell: (counts[cell], cell))[
        : MAX_CELL_ROWS - len(missing)
    ]
    if order:
        kept.sort(key=lambda cell: min(positions[cell]))
    return dict(
        span=[min(order), max(order)] if order else [],
        rows=[
            dict(levels=list(cell), n=counts[cell], orders=sorted(positions[cell]))
            for cell in missing + kept
        ],
    )


def _strata(rows, report):
    """Intersect blocking fields and count the finite row-permutation group."""
    fields = report["blocks"]
    assignment = defaultdict(list)
    columns = [_values(rows, field) for field in fields]
    for i in range(len(rows)):
        assignment[tuple(column[i] for column in columns)].append(i)
    groups = [np.asarray(g) for g in assignment.values() if len(g) > 1]
    available = 1
    for group in groups:
        if len(group) > 18 or available * math.factorial(len(group)) > 2**53 - 1:
            available = None
            break
        available *= math.factorial(len(group))
    movable = sum(map(len, groups))
    report.update(
        blockCount=len(assignment), movable=movable, permutationsAvailable=available
    )
    if fields:
        if len(assignment) == 1:
            report["warnings"].append(
                "Only one exchangeability stratum. Shuffling is unrestricted."
            )
        if movable < len(rows):
            report["warnings"].append(
                f"{len(rows) - movable} singleton strata cannot be shuffled."
            )
        if set(fields) - set(report["factors"]):
            report["warnings"].append(
                "Blocking restricts permutations. It does not add block means to the fitted model."
            )
    if available is not None and 1 < available <= 100:
        report["warnings"].append(
            f"Only {available} row permutations including the observed order. "
            f"The minimum exhaustive p value is {1 / available:.4g}."
        )
    return groups


def exchangeability(metadata, blocks=None):
    """Return movable index groups and permutation-space size, including identity.

    Indices refer to metadata insertion order. Singleton positions are fixed.
    A size of None means the exact integer would not round-trip through JSON.
    """
    report = dict(blocks=_names(blocks, "block"), factors=[], warnings=[])
    groups = _strata(list(metadata.values()), report)
    return groups, report["permutationsAvailable"]


def draw_count(available, requested):
    """Exhaust small groups including identity, otherwise use Monte Carlo."""
    if available is not None and available <= 1:
        raise ValueError("No row can be shuffled within the requested blocks.")
    if available is not None and available <= requested + 1:
        return available, True
    return requested, False


def permutation_batches(n, groups, available, requested, rng, batch_size=128):
    """Yield arrays of row indices for independent within-block shuffles.

    Exhaustive enumeration is used only when its total size fits the draw
    budget. In the Monte Carlo case every draw is uniform with replacement.
    """
    count, exact = draw_count(available, requested)
    identity = np.arange(n)
    if exact:
        # Exhaustive products of the non-singleton groups alone avoid an
        # enormous tuple of singleton permutations when most rows are fixed.
        choices = product(*(permutations(group) for group in groups))
    for start in range(0, count, batch_size):
        size = min(count - start, batch_size)
        indices = np.broadcast_to(identity, (size, n)).copy()
        if exact:
            for row in indices:
                for group, permuted in zip(groups, next(choices)):
                    row[group] = permuted
        else:
            for group in groups:
                base = np.broadcast_to(group, (size, len(group)))
                indices[:, group] = rng.permuted(base, axis=1)
        yield indices


def _check_terms(matrix, groups, slices, report):
    """Check each joint hypothesis after removing exchangeability-block means.

    Within-block centering annihilates every column constant in a block.
    A coefficient is estimable from the remaining variation exactly when its
    coordinate is orthogonal to the centered design's right null space. A
    multicolumn factor or interaction must pass this check for *all* its df.
    """
    null = None
    if report["blocks"]:
        centered = np.zeros_like(matrix)
        for indices in groups:
            x = matrix[indices]
            centered[indices] = x - x.mean(axis=0)
        _, s, vt = np.linalg.svd(centered, full_matrices=False)
        # Reference the original scale, so rounding on constant blocks cannot
        # manufacture a within-block direction. Also guard unstable directions.
        threshold = max(np.sqrt(len(matrix)), s[0]) / REJECT_CONDITION
        rank = int(np.count_nonzero(s > threshold))
        null = vt[rank:]
        report["withinRank"] = rank
        report["withinDf"] = len(matrix) - report["blockCount"] - rank
        if report["withinDf"] <= 0:
            report["errors"].append(
                "No residual degrees of freedom within blocks. Use fewer terms or a valid coarser scheme."
            )
    for term in report["terms"]:
        reason = ""
        if report["blocks"] and report["withinDf"] <= 0:
            reason = "No residual degrees of freedom within blocks."
        elif null is not None and np.linalg.norm(null[:, slices[term["term"]]]) > 1e-7:
            reason = "This term is not fully estimable from variation within the exchangeability blocks."
        term.update(testable=not reason, reason=reason)
    if not any(t["testable"] for t in report["terms"]):
        report["errors"].append(
            "No testable terms remain under the requested block restrictions."
        )
    elif any(not t["testable"] for t in report["terms"]):
        report["warnings"].append(
            "Terms without within-block support are descriptive only and excluded from BH adjustment."
        )


def _construct(metadata, factors, covariates, blocks, depth, report):
    """Compile the full design once and capture diagnostics for invalid designs."""
    factors = _names(factors, "factor")
    covariates = _names(covariates, "covariate")
    blocks = _names(blocks, "block")
    rows = list(metadata.values())
    n = len(rows)
    report.update(factors=factors, covariates=covariates, blocks=blocks)
    if not n or n > MAX_SAMPLES:
        raise ValueError(f"Use between 1 and {MAX_SAMPLES:,} biological samples.")
    _check_subjects(rows)
    if not 1 <= len(factors) <= MAX_FACTORS:
        raise ValueError(f"Select one to {MAX_FACTORS} distinct categorical factors.")
    if len(covariates) > MAX_COVARIATES:
        raise ValueError(f"Use up to {MAX_COVARIATES} continuous covariates.")
    if set(covariates) & set(factors):
        raise ValueError(
            "A column cannot be both a categorical factor and a continuous covariate."
        )
    if depth is None:
        depth = 2
    elif depth == "full":
        depth = len(factors)
    elif isinstance(depth, str) and depth.isdecimal():
        depth = int(depth)
    if type(depth) is not int or not 1 <= depth <= MAX_FACTORS:
        raise ValueError(
            "Choose main effects, an interaction depth, or full interactions."
        )
    depth = min(depth, len(factors))
    report["depth"] = depth
    labels = {key: _values(rows, key) for key in factors}
    sizes = {k: len(set(v)) for k, v in labels.items()}
    counts = Counter(zip(*labels.values()))
    cells = math.prod(sizes.values())
    report.update(
        levels=sizes,
        cells=cells,
        observedCells=len(counts),
        emptyCells=cells - len(counts),
        singletonCells=sum(v == 1 for v in counts.values()),
        minCell=min(counts.values()) if len(counts) == cells else 0,
        maxCell=max(counts.values()),
    )
    if report["emptyCells"]:
        report["warnings"].append(
            f"{report['emptyCells']} factor combinations are empty. Estimates can depend on model assumptions."
        )
    # Show the actual labels so the analyst can see which levels are compared.
    report["levelCounts"] = {
        key: sorted(Counter(values).items()) for key, values in labels.items()
    }
    if report["singletonCells"]:
        single = sorted(" / ".join(cell) for cell, n in counts.items() if n == 1)
        shown = ", ".join(single[:4]) + (" …" if len(single) > 4 else "")
        plural = report["singletonCells"] != 1
        report["warnings"].append(
            f"{report['singletonCells']} factor combination{'s' if plural else ''} "
            f"{'have' if plural else 'has'} only one sample ({shown}). "
            "Its interaction estimate rests on that single injection."
        )
    groups = _strata(rows, report)
    for name, count in sizes.items():
        if not 2 <= count <= MAX_LEVELS:
            raise ValueError(f"Factor {name} needs 2–{MAX_LEVELS} nonempty levels.")
    order = _order_check(rows, labels, report)
    report["cellView"] = _cell_view(labels, counts, order)
    # Enumerate hierarchical terms without allocating interaction products
    # until both the degrees of freedom and the memory ceiling are known.
    definitions = {}
    slices = {}
    column = 1 + len(covariates)
    for size in range(1, depth + 1):
        for keys in combinations(factors, size):
            name = " × ".join(keys)
            if name in definitions:
                raise ValueError(
                    f"Ambiguous interaction name {name}. Rename the factor."
                )
            definitions[name] = keys
            width = math.prod(sizes[k] - 1 for k in keys)
            slices[name] = slice(column, column + width)
            report["terms"].append(
                dict(term=name, df=width, testable=False, reason="Invalid design.")
            )
            column += width
    report["columns"] = column
    if column > MAX_COLUMNS:
        raise ValueError(
            f"This design needs {column} columns. Reduce interaction depth or levels below {MAX_COLUMNS + 1}."
        )
    codes = {key: _code(values) for key, values in labels.items()}
    columns = [np.ones(n), *(_numeric(rows, key) for key in covariates)]
    display = {}
    for name, keys in definitions.items():
        product = codes[keys[0]]
        for key in keys[1:]:
            product = (product[:, :, None] * codes[key][:, None, :]).reshape(n, -1)
        columns.append(product)
        display[name] = [
            " / ".join(parts) for parts in zip(*(labels[key] for key in keys))
        ]
    matrix = np.column_stack(columns)
    u, s, vt = np.linalg.svd(matrix, full_matrices=False)
    rank = int(np.count_nonzero(s > s[0] * np.finfo(float).eps * max(matrix.shape)))
    report.update(rank=rank, residualDf=n - rank)
    if rank != column:
        raise ValueError(
            "Factors or covariates are confounded or design cells are missing. Check metadata."
        )
    if n - rank < 2:
        raise ValueError(
            "Insufficient replication. At least two residual degrees of freedom required."
        )
    condition = float(s[0] / s[-1])
    report["condition"] = condition
    if condition >= REJECT_CONDITION:
        raise ValueError(
            "The design is too ill-conditioned. Remove near-collinear terms."
        )
    inverse = (vt.T / s) @ u.T
    # VIF for each non-intercept coordinate in the actual sum-coded basis.
    ss = np.sum((matrix[:, 1:] - matrix[:, 1:].mean(axis=0)) ** 2, axis=0)
    vif = float(np.max(ss * np.sum(inverse[1:] ** 2, axis=1)))
    report["maxVif"] = vif
    if condition >= WARN_CONDITION or vif >= WARN_VIF:
        report["warnings"].append(
            f"Possible collinearity. Condition number {condition:.3g}, maximum coding-column VIF {vif:.3g}. "
            "Check sensitivity to the adjustment variables."
        )
    _check_terms(matrix, groups, slices, report)
    return Design(matrix, inverse, u, slices, display, groups)


def _prepare(metadata, factors, *, covariates=None, blocks=None, depth=None):
    """Return a stable JSON schema, even when validation stops at an early stage."""
    report = dict(
        ok=False,
        errors=[],
        warnings=[],
        n=len(metadata),
        factors=[],
        covariates=[],
        blocks=[],
        depth=0,
        rank=0,
        columns=0,
        residualDf=0,
        condition=None,
        maxVif=None,
        levels={},
        cells=0,
        observedCells=0,
        emptyCells=0,
        singletonCells=0,
        minCell=0,
        maxCell=0,
        blockCount=0,
        movable=0,
        permutationsAvailable=None,
        withinDf=None,
        withinRank=None,
        orderWarnings=[],
        terms=[],
    )
    try:
        model = _construct(metadata, factors, covariates, blocks, depth, report)
    except ValueError as exc:
        report["errors"].append(str(exc))
        model = None
    report["ok"] = not report["errors"]
    return report, model


def diagnose(metadata, factors, *, covariates=None, blocks=None, depth=None):
    """Preview cells, rank, run-order separation and within-block estimability."""
    report, _ = _prepare(
        metadata, factors, covariates=covariates, blocks=blocks, depth=depth
    )
    return report
