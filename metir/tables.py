"""Small, bounded adapters for sample sheets and analytical tables.

Keep cell values as text until the target importer defines their meaning.
No spreadsheet formula, macro, external reference or script is evaluated.
"""

import json
from io import BytesIO
from zipfile import ZipFile

from defusedxml import ElementTree

FORMATS = {".json", ".jsonl", ".ndjson", ".ods", ".xlsx"}
MAX_CELLS = 1_000_000


def decode(content):
    """Recognize tab-delimited Unicode text exported by desktop spreadsheets."""
    return content.decode(
        "utf-16" if content.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    )


def _object(pairs):
    if len(pairs) != len(dict(pairs)):
        raise ValueError("Duplicate JSON field. Use unique column headers.")
    return dict(pairs)


def json_rows(content, lines):
    """Take a union of fields and retain row order for sparse records."""
    text = decode(content)

    def invalid_number(_):
        raise ValueError("Use null for missing values.")

    def parse(value):
        return json.loads(
            value, object_pairs_hook=_object, parse_constant=invalid_number
        )

    data = (
        (parse(line) for line in text.splitlines() if line.strip())
        if lines
        else parse(text)
    )
    if not lines and not isinstance(data, list):
        raise ValueError("Use a JSON array of flat row objects or a .jsonl file.")
    fields = {}
    items = []
    for row in data:
        if (
            not isinstance(row, dict)
            or not row
            or any(isinstance(v, (list, dict)) for v in row.values())
        ):
            raise ValueError("Each JSON row must be a flat object with named fields.")
        fields.update(dict.fromkeys(row))
        items.append(row)
        if (
            len(fields) > 1024
            or len(items) * len(fields) > MAX_CELLS
            or len(items) > 50000
        ):
            raise ValueError("JSON table exceeds the row or cell limit.")
    yield list(fields)
    for row in items:
        yield [row.get(k) for k in fields]


def ods(content, tab):
    """Read cached ODF values. Bound repeated empty cells before expanding."""
    t = "{urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
    o = "{urn:oasis:names:tc:opendocument:xmlns:office:1.0}"
    paragraph = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}p"
    with ZipFile(BytesIO(content)) as z:
        if z.getinfo("content.xml").file_size > 32 * 1024**2:
            raise ValueError("Expanded ODS content exceeds 32 MiB.")
        root = ElementTree.fromstring(z.read("content.xml"))
    tables = {
        el.get(t + "name"): el
        for el in root.findall(f"./{o}body/{o}spreadsheet/{t}table")
    }
    if not tables or (tab and tab not in tables):
        raise ValueError("Choose a worksheet in this ODS file.")
    name = tab or next(iter(tables))

    def rows():
        count = 0
        for row in tables[name].iter(t + "table-row"):
            values = []
            blanks = 0
            for cell in row:
                if cell.tag not in (t + "table-cell", t + "covered-table-cell"):
                    continue
                copies = int(cell.get(t + "number-columns-repeated", "1"))
                if copies <= 0:
                    raise ValueError("Invalid ODS column repetition.")
                content = next(
                    (
                        cell.get(o + attr)
                        for attr in (
                            "date-value",
                            "value",
                            "boolean-value",
                            "string-value",
                        )
                        if cell.get(o + attr) is not None
                    ),
                    None,
                )
                if content is None:
                    content = " ".join(
                        "".join(p.itertext()) for p in cell.findall(paragraph)
                    )
                if not content:
                    blanks += copies
                    continue
                if len(values) + blanks + copies > 1024:
                    raise ValueError("ODS worksheet exceeds 1024 columns.")
                values += [""] * blanks + [content] * copies
                blanks = 0
            if values:
                n = int(row.get(t + "number-rows-repeated", "1"))
                count += n * len(values)
                if not 1 <= n <= 50000 or count > MAX_CELLS:
                    raise ValueError("ODS row repetition or cell limit exceeded.")
                for _ in range(n):
                    yield values

    return rows(), name, list(tables)
