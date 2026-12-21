"""Audit frozen Auto-match decisions against an independently blinded panel.

The only input from METIR is a completed search report. This module has no
access to pins, parameter tuning, model inference, project storage or uploads.
"""

import csv
from io import StringIO
import re

from scipy.stats import binomtest

from .match_library import KEY

CONFIDENCE_LEVEL = 0.95
FEATURE = re.compile(r"(POS|NEG)/[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}")
LIMITATIONS = (
    "Lock settings and select one feature per distinct connectivity before "
    "seeing results. Include errors, unmatched ions and abstentions.",
    "Use independent ground truth. Exclude self-matches and standards used to "
    "fit or tune the rule. Check for overlap with model training records.",
    "Two-sided 95% exact binomial intervals assume independent, representative "
    "trials. Shared batches and chemical families can violate this assumption.",
    "These estimates describe the validation panel only. Study-wide false "
    "discovery rates and individual identity probabilities remain unknown.",
)


def _rate(successes, trials):
    """Keep uncertainty undefined when a rule makes no accepted predictions."""
    estimate = lower = upper = None
    if trials:
        estimate = successes / trials
        interval = binomtest(successes, trials).proportion_ci(
            confidence_level=CONFIDENCE_LEVEL, method="exact"
        )
        lower, upper = float(interval.low), float(interval.high)
    return dict(
        successes=successes, trials=trials, estimate=estimate, lower=lower, upper=upper
    )


def _leaders(report):
    """Index the frozen scope, keeping explicitly unmatched ions in the panel."""
    if (
        not isinstance(report, dict)
        or report.get("mode") not in ("POS", "NEG")
        or not isinstance(report.get("version"), str)
        or not isinstance(report.get("rows"), list)
        or not isinstance(report.get("unmatched"), list)
        or type(report.get("scanned")) is not int
    ):
        raise ValueError("Choose a completed Auto-match report with a scorer version.")
    leaders, candidates = {}, set()
    for row in report["rows"]:
        if (
            not isinstance(row, dict)
            or type(row.get("rank")) is not int
            or row["rank"] < 1
        ):
            raise ValueError("Missing candidate rank in the saved report.")
        key = row.get("key")
        if not isinstance(key, str):
            raise ValueError("Missing candidate feature key in the report.")
        candidates.add(key)
        if row["rank"] != 1:
            continue
        if key in leaders:
            raise ValueError("An ambiguous feature has multiple rank-one candidates.")
        if row.get("confidence") not in ("Good", "Average", "Poor"):
            raise ValueError("Run Auto-match again to save explicit confidence grades.")
        ref = row.get("ref")
        if not isinstance(ref, str) or not KEY.fullmatch(ref):
            raise ValueError("Each leader needs a full InChIKey in the report.")
        leaders[key] = row
    if candidates != leaders.keys():
        raise ValueError("A ranked feature has no leader in the report.")
    for key in report["unmatched"]:
        if not isinstance(key, str) or key in leaders:
            raise ValueError("Missing or ambiguous unmatched feature in the report.")
        leaders[key] = None
    if len(leaders) != report["scanned"] or any(
        not FEATURE.fullmatch(key) or not key.startswith(report["mode"] + "/")
        for key in leaders
    ):
        raise ValueError("The saved search scope is incomplete.")
    return leaders


def _truth(text):
    """Reject duplicate targets, including stereoisomers and repeated adducts."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Provide a nonempty CSV or TSV with feature_key and inchikey.")
    text = text.lstrip("\ufeff").strip("\r\n")
    delimiter = "\t" if "\t" in text.partition("\n")[0] else ","
    reader = csv.reader(StringIO(text, newline=""), delimiter=delimiter, strict=True)
    seen, structures = set(), set()
    try:
        header = [h.strip().lower() for h in next(reader, [])]
        if len(header) != 2 or set(header) != {"feature_key", "inchikey"}:
            raise ValueError("Use exactly two columns named feature_key and inchikey.")
        for fields in reader:
            if not fields:
                continue
            if len(fields) != 2:
                raise ValueError(f"Expected two fields on line {reader.line_num}.")
            key = fields[header.index("feature_key")].strip()
            truth = fields[header.index("inchikey")].strip().upper()
            if not FEATURE.fullmatch(key) or not KEY.fullmatch(truth):
                raise ValueError(
                    f"Line {reader.line_num} needs a feature key such as POS/74 "
                    "and a full 27-character InChIKey."
                )
            if key in seen:
                raise ValueError(f"Duplicate validation feature {key}.")
            if truth[:14] in structures:
                raise ValueError(
                    f"Repeated connectivity on line {reader.line_num}. "
                    "Preselect one feature per distinct structure."
                )
            seen.add(key)
            structures.add(truth[:14])
            yield key, truth
    except csv.Error as exc:
        raise ValueError(
            f"Malformed validation table on line {reader.line_num}."
        ) from exc
    if not seen:
        raise ValueError("Provide at least one independent validation feature.")


def validate(report, truth_text):
    """Estimate coverage across supplied standards and precision among Good calls.

    Full-key agreement is primary. A shared 14-character connectivity block
    earns credit only in the secondary analysis. Manual assignments never enter
    the calculation. Every supplied feature must belong to this exact run.
    """
    leaders = _leaders(report)
    rows = []
    for key, truth in _truth(truth_text):
        if key not in leaders:
            raise ValueError(f"{key} was outside this Auto-match run.")
        leader = leaders[key] or {}
        grade = leader.get("confidence", "Unmatched")
        predicted = leader.get("ref", "")
        accepted = grade == "Good"
        rows.append(
            dict(
                feature_key=key,
                truth=truth,
                leader=predicted,
                grade=grade,
                accepted=accepted,
                correct=predicted == truth if accepted else None,
                connectivity_correct=predicted[:14] == truth[:14] if accepted else None,
            )
        )
    total = len(rows)
    accepted = sum(row["accepted"] for row in rows)
    correct = sum(row["correct"] is True for row in rows)
    connected = sum(row["connectivity_correct"] is True for row in rows)
    return dict(
        version=report["version"],
        mode=report["mode"],
        scanned=report["scanned"],
        total=total,
        accepted=accepted,
        correct=correct,
        incorrect=accepted - correct,
        abstained=total - accepted,
        coverage=_rate(accepted, total),
        precision=_rate(correct, accepted),
        connectivityPrecision=_rate(connected, accepted),
        limitations=list(LIMITATIONS),
        rows=rows,
    )
