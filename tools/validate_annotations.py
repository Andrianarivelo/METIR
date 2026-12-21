"""Compare saved Good calls to a blinded panel, offline.

Run in the METIR environment with a new output directory, for example
python tools/validate_annotations.py study.metir truth.csv --mode POS --out outputs/audit
The CSV or TSV needs exactly two columns named feature_key and inchikey.
"""

import argparse
import csv
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _csv(path, rows):
    """Keep missing values blank and guard all existing files against replacement."""
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def main(argv=None):
    """Read only the frozen report and save the panel audit separately."""
    from metir.match_validation import validate

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("truth", type=Path)
    parser.add_argument("--mode", choices=("POS", "NEG"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        project = json.loads(args.project.read_text(encoding="utf-8-sig"))
        reports = project.get("matching") if isinstance(project, dict) else None
        report = reports.get(args.mode) if isinstance(reports, dict) else None
        if not isinstance(report, dict) or report.get("mode") != args.mode:
            raise ValueError(f"No saved Auto-match run for {args.mode}.")
        audit = validate(report, args.truth.read_text(encoding="utf-8-sig"))
        metrics = [
            dict(metric=name, **audit[name])
            for name in ("coverage", "precision", "connectivityPrecision")
        ]
        args.out.mkdir(parents=True, exist_ok=True)
        paths = [
            args.out / f"validation-{args.mode}{suffix}"
            for suffix in (".json", ".csv", "-metrics.csv")
        ]
        if any(path.exists() for path in paths):
            raise ValueError(
                "Choose a directory without an existing audit for this mode."
            )
        with paths[0].open("x", encoding="utf-8") as file:
            json.dump(audit, file, ensure_ascii=False, allow_nan=False, indent=2)
        _csv(paths[1], audit["rows"])
        _csv(paths[2], metrics)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(
        f"{audit['accepted']} Good of {audit['total']} validation features, "
        f"{audit['correct']} correct full keys. See {paths[0]} for assumptions."
    )


if __name__ == "__main__":
    main()
