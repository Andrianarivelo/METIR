"""Build a reversible sample sheet around the original area-column keys."""

import base64
import csv
import io
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zipfile import ZipFile

from . import tables
from .chem import normal

# The RPPOS naming rules are restricted to recognized QC filenames. All other
# studies can supply their own sample types, factors and dilution definitions.
DILUTIONS = {"A": ("pur", "1"), "B": ("1/3", str(1 / 3)), "C": ("1/6", str(1 / 6))}
CORE = ("sample_id", "injection_order", "sample_type")
TECHNICAL = ("dilution", "dilution_factor", "replicate")
ALIASES = {
    normal(k): k
    for k in (
        *CORE,
        *TECHNICAL,
        "rat_id",
        "rat_number",
        "sex",
        "group",
        "phase",
        "score_test",
        "score_rechute",
        "series",
        "raw_filename",
        "sample_group",
    )
}
LIMIT_ROWS = 50000
LIMIT_CELLS = 1_000_000


def cell(value):
    """Use lossless textual factor labels, ISO dates and explicit empty cells."""
    if value is None:
        return ""
    if isinstance(value, date):
        return value.isoformat()
    return str(value).strip()


def identifier(value):
    """Only remove known acquisition extensions and terminal method labels."""
    stem = re.split(r"[/\\]", cell(value))[-1]
    stem = re.sub(
        r"\.(?:mzml|mzxml|mzdata|cdf|nc|raw|csv|tsv)(?:\.gz)?$", "", stem, flags=re.I
    )
    return re.sub(r"_(?:RPPOS|RPNEG|HILICPOS|HILICNEG|POS|NEG)$", "", stem, flags=re.I)


def _unique(values, field):
    """Ambiguity must fail before any changes reach the application."""
    seen = set()
    for value in values:
        if not value:
            raise ValueError(f"Missing {field}. Every source row needs a value.")
        if value in seen:
            raise ValueError(f"Duplicate {field} '{value}'. Check the source mapping.")
        seen.add(value)


def order(value):
    """Reject missing, fractional, nonfinite, zero and negative orders."""
    try:
        n = Decimal(value)
        if n.is_finite() and 0 < n <= 2**53 - 1 and n == n.to_integral_value():
            return str(int(n))
    except InvalidOperation:
        pass
    raise ValueError(f"Invalid injection order '{value}'. Use positive whole numbers.")


def initialize(names, existing=None, previous=None):
    """Keep immutable area keys, even when two stems would otherwise collide."""
    existing = existing or {}
    _unique(names, "area column")
    stems = [identifier(k) for k in names]
    if len(set(stems)) != len(names) or not all(stems):
        stems = names[:]
    theo = any(re.fullmatch(r"CQ-RPOS-\d+-[ABC]", k, re.I) for k in stems)
    samples = {}
    for key, stem in zip(names, stems):
        kind = "Plasma" if theo and re.fullmatch(r"[FM]\d+", stem) else "Sample"
        sample = dict(sample_id=stem, sample_type=kind, injection_order="")
        if qc := re.fullmatch(r"CQ-RPOS-(\d+)-([ABC])", stem, re.I):
            label, factor = DILUTIONS[qc[2].upper()]
            sample.update(
                sample_type="QC",
                dilution=label,
                dilution_factor=factor,
                replicate=str(int(qc[1])),
            )
        sample.update({k: cell(v) for k, v in existing.get(key, {}).items()})
        samples[key] = sample
    if existing.keys() - samples.keys():
        raise ValueError("Existing sample keys do not match these area columns.")
    sheet = dict(imports=[], factors=[], columns=list(CORE))
    if previous:
        # Re-alignment of the same study (sample manager): keep the import
        # history, the column order and the factors that still have values.
        kept = {k for s in samples.values() for k in s}
        sheet.update(
            imports=list(previous.get("imports") or []),
            columns=list(previous.get("columns") or CORE),
            factors=[f for f in previous.get("factors") or [] if f in kept],
        )
    return finalize(samples, sheet)


def finalize(samples, sheet):
    """Maintain the same factor definitions for the grid and exported design."""
    columns = list(
        dict.fromkeys([*sheet["columns"], *(k for s in samples.values() for k in s)])
    )
    fields = [k for k in columns if k not in (*CORE, *TECHNICAL, "sample_group")]
    sheet["columns"] = [*CORE, *fields, *TECHNICAL, "sample_group"]
    for s in samples.values():
        for k in sheet["columns"]:
            s.setdefault(k, "")
        if s["sample_type"].casefold() == "qc":
            s["sample_group"] = ("QC-" + s["dilution"]).rstrip("-")
        else:
            s["sample_group"] = "-".join(s.get(k, "") for k in sheet["factors"]).strip(
                "-"
            )
    return dict(samples=samples, sheet=sheet)


def read_table(name, content, sheet=None, *, first_sheet=False):
    """Read one selected worksheet. Use cached formula values, never run macros."""
    suffix = Path(name).suffix.lower()
    if suffix in (".json", ".jsonl", ".ndjson"):
        return _table(tables.json_rows(content, suffix != ".json"), "", [])
    if suffix == ".ods":
        return _table(*tables.ods(content, sheet))
    if suffix == ".xlsx":
        import openpyxl

        stream = io.BytesIO(content)
        with ZipFile(stream) as z:
            if sum(f.file_size for f in z.infolist()) > 128 * 1024**2:
                raise ValueError("Expanded sample workbook exceeds 128 MiB.")
        book = openpyxl.load_workbook(
            stream, read_only=True, data_only=True, keep_links=False
        )
        try:
            tabs = book.sheetnames
            chosen = (
                tabs[0]
                if first_sheet
                else sheet
                or next(
                    (
                        s
                        for s in tabs
                        if normal(s) in {"metadata", "injectionorder", "samplemetadata"}
                    ),
                    tabs[0],
                )
            )
            if chosen not in tabs:
                raise ValueError("Choose a worksheet in this file.")
            ws = book[chosen]
            if (ws.max_column or 0) > 1024:
                raise ValueError("Sample worksheet has too many columns.")
            # Some instrument workbooks omit worksheet dimensions entirely.
            return _table(ws.iter_rows(values_only=True), chosen, tabs)
        finally:
            book.close()
    text = tables.decode(content)
    first = next((s for s in text.splitlines() if s.strip()), "")
    return _table(
        csv.reader(io.StringIO(text), delimiter=max("\t;,", key=first.count)), "", []
    )


def _table(rows, sheet, tabs):
    """Validate a rectangular header, retaining blank data fields and leading IDs."""
    names, items = [], []
    for i, row in enumerate(rows):
        if i > LIMIT_ROWS or i * len(names) > LIMIT_CELLS:
            raise ValueError("Metadata exceeds 50,000 rows or one million cells.")
        values = [cell(v) for v in row]
        if len(values) > 1024:
            raise ValueError("Table exceeds 1024 columns.")
        if not any(values):
            continue
        if not names:
            while not values[-1]:
                values.pop()
            _unique(values, "column header")
            names = values
            continue
        if any(values[len(names) :]):
            raise ValueError(f"Missing column header above row {i + 1}.")
        items.append(dict(zip(names, values + [""] * (len(names) - len(values)))))
    if not items:
        raise ValueError("No sample rows in this sheet. Choose a table with a header.")
    key = next(
        (
            n
            for n in names
            if normal(n) in ("sampleid", "sample", "rawfilename", "filename")
        ),
        names[0],
    )
    order_field = next((n for n in names if normal(n) == "injectionorder"), "")
    return dict(
        columns=names, rows=items, tabs=tabs, tab=sheet, key=key, order=order_field
    )


def _hits(value, ids, samples):
    """Project sample keys named by one source value.

    Match the literal sample ID or area/file key first. Only try the stem
    without extension and polarity label when the literal value finds nothing.
    """
    hits = {k for k in (ids.get(value), value if value in samples else None) if k}
    if not hits and identifier(value) in ids:
        hits.add(ids[identifier(value)])
    return hits


def suggest(samples, table):
    """For every column, count the injections of this study that it names.

    Read-only. Lets the dialog show what each column would match before the
    user picks one, using exactly the rule that merge() applies.
    """
    ids = {s["sample_id"]: raw for raw, s in samples.items()}
    columns = []
    for name in table["columns"]:
        values = [row[name] for row in table["rows"] if row[name]]
        named = set()
        for value in values:
            named |= _hits(value, ids, samples)
        columns.append(
            dict(
                column=name,
                matched=len(named),
                examples=list(dict.fromkeys(values))[:4],
            )
        )
    best = max(columns, key=lambda c: c["matched"], default=None)
    return dict(
        injections=len(samples),
        columns=columns,
        best=best["column"] if best and best["matched"] else "",
    )


def linked(samples, sheet):
    """Project sample keys already described by an earlier metadata file.

    Imports record the keys they matched. Older imports only stored counts,
    so for those a sample counts as linked when it holds a value in one of
    the columns that import mapped (sample ID and type always have one).
    """
    keys = set()
    for item in sheet.get("imports") or []:
        if "linked" in item:
            keys.update(k for k in item["linked"] if k in samples)
            continue
        fields = [
            f
            for f in (item.get("fields") or {}).values()
            if f not in ("sample_id", "sample_type")
        ]
        keys.update(k for k, s in samples.items() if any(s.get(f) for f in fields))
    return keys


def merge(samples, sheet, table, name, key, order_field="", mapping=None, keep=False):
    """Join by explicit sample ID or original filename, without positional matches.

    With keep=True, injections linked by an earlier file are left exactly as
    they are: their rows in this file are counted as kept, never applied, so
    a second file can complete the remaining injections only.
    """
    protected = linked(samples, sheet) if keep else set()
    if key not in table["columns"] or (
        order_field and order_field not in table["columns"]
    ):
        raise ValueError("Choose an ID column and a valid injection order column.")
    if order_field == key:
        raise ValueError("Use separate ID and injection order columns.")
    _unique((s["sample_id"] for s in samples.values()), "sample ID in project")
    ids = {s["sample_id"]: raw for raw, s in samples.items()}
    mapping = mapping or {}
    fields = {}
    for k in table["columns"]:
        if k == key:
            continue
        alias = (
            "injection_order"
            if k == order_field
            else mapping.get(k, ALIASES.get(normal(k), k))
        )
        if alias in ("", "sample_group", "raw_filename"):
            continue
        if alias in ("__proto__", "constructor", "prototype"):
            raise ValueError("Rename the reserved column " + alias)
        fields[k] = alias
    _unique(fields.values(), "mapped field")
    if not fields:
        raise ValueError("Include at least one metadata column in the mapping.")
    seen, matched, extra, conflicts, orders = set(), set(), [], [], []
    kept = []
    for row in table["rows"]:
        sid = row[key]
        if not sid or sid in seen:
            raise ValueError(f"Missing or duplicate sample ID '{sid}' in {name}.")
        seen.add(sid)
        hits = _hits(sid, ids, samples)
        values = {alias: row[k] for k, alias in fields.items()}
        if "injection_order" in values:
            values["injection_order"] = order(values["injection_order"])
            orders.append(values["injection_order"])
        if not hits:
            extra.append(row)
            continue
        raw = next(iter(hits))
        if len(hits) == 1 and raw in protected:
            kept.append(sid)
            continue
        if len(hits) > 1 or raw in matched:
            raise ValueError(f"Ambiguous match for {sid}. Check filenames and IDs.")
        matched.add(raw)
        sample = samples[raw]
        for col, value in values.items():
            if value:
                if sample.get(col) and sample[col] != value:
                    conflicts.append([sid, col, sample[col], value])
                sample[col] = value
    _unique(orders, "injection order")
    _unique((s["sample_id"] for s in samples.values()), "sample ID after mapping")
    _unique(
        (s["injection_order"] for s in samples.values() if s.get("injection_order")),
        "injection order in project",
    )
    if not matched and kept:
        raise ValueError(
            f"Every matching row of {name} describes an injection already linked "
            "by an earlier file. Untick Keep linked injections to replace them."
        )
    if not matched:
        given = ", ".join(row[key] for row in table["rows"][:3])
        names = ", ".join(list(ids)[:3])
        raise ValueError(
            f"No matching sample IDs. Column {key} holds {given}, while the "
            f"injections of this study are named {names}. Choose the column "
            "that holds these names, or check the current polarity."
        )
    missing = [
        s["sample_id"]
        for k, s in samples.items()
        if k not in matched
        and k not in protected
        and (orders or s["sample_type"].casefold() not in ("qc", "blank", "exclude"))
    ]
    info = dict(
        name=name,
        tab=table["tab"],
        key=key,
        fields=fields,
        matched=len(matched),
        total=len(seen),
        extra=extra,
        missing=missing,
        kept=kept,
        linked=sorted(matched),
    )
    sheet["imports"].append(info)
    sheet["columns"].extend(fields.values())
    if not sheet["factors"] and any(
        v not in (*CORE, *TECHNICAL) for v in fields.values()
    ):
        sheet["factors"] = [
            k for k in ("sex", "group", "phase") if k in sheet["columns"]
        ]
        if not sheet["factors"]:
            sheet["factors"] = [
                k
                for k in fields.values()
                if k not in (*CORE, *TECHNICAL)
                and 1 < len({s.get(k) for s in samples.values() if s.get(k)}) <= 12
            ][:2]
    return dict(**finalize(samples, sheet), conflicts=conflicts, info=info)


def prepare(data):
    """Preview is isolated from commit. The user can change keys or decline a join."""
    if data["action"] == "initialize":
        return initialize(data["names"], data.get("samples"), data.get("sheet"))
    if data["action"] == "suggest":
        return suggest(data["samples"], data["table"])
    if data["action"] == "read":
        return read_table(
            data["name"], base64.b64decode(data["bytes"]), data.get("tab")
        )
    return merge(
        data["samples"],
        data["sheet"],
        data["table"],
        data["name"],
        data["key"],
        data.get("order"),
        data.get("mapping"),
        bool(data.get("keep")),
    )
