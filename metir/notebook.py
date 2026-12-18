"""Read saved Jupyter outputs as data only, including notebook attachments from .eml."""

import base64
import json
import math
import re
from email.parser import BytesParser
from email.policy import default
from html.parser import HTMLParser

from .chem import normal

# Use a single linear prefix scan. A repeated group over repeated dashes
# can stall an import on ordinary notebook divider comments.
HEADING = re.compile(
    r"^[\s#*=%-]*(?:section\s*)?(\d{1,2})\s*(bis|ter)?(?=$|[.\s:)_*—–-])", re.I
)
TARGETS = {"8", "9", "9bis", "9ter"}
IDS = {
    "rowid",
    "id",
    "featureid",
    "feature",
    "featureids",
    "mappingfeatureid",
    "variable",
    "features",
}


def parse_id(value):
    m = re.fullmatch(
        r"(?:feature|id|f|#)?[\s_#:.-]*(\d+)(?:\.0+)?", str(value).strip(), re.I
    )
    return m[1] if m else None


class Tables(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = ""

    def handle_data(self, data):
        if self.cell is not None:
            self.cell += data

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.row is not None:
            self.row.append((self.cell or "").strip())
            self.cell = None
        if tag == "tr" and self.row:
            self.rows.append(self.row)
            self.row = None


def labels(rows):
    index = None
    for row in rows:
        for i, x in enumerate(row):
            if normal(x) in IDS:
                index = i
                break
        else:
            if index is not None and index < len(row):
                label = parse_id(row[index])
                if label:
                    yield label


def saved_tables(notebook):
    """Select only saved statistics. Never use the source as an executable model."""
    result = {}
    formats = {
        "effects": (
            "Effect",
            "DF",
            "Adjusted_SS_percent",
            "Partial_R2",
            "Permutation_p",
            "Permutation_BH",
            "N_features_BH_F",
            "Adjusted_SS_percent_with_order",
            "Feature_rank_rho_with_order",
        ),
        "contrasts": (
            "Contrast",
            "N_features",
            "N_BH_below_alpha",
            "N_robust",
            "Min_p",
        ),
    }
    for cell in notebook["cells"]:
        for out in cell.get("outputs", []):
            html = out.get("data", {}).get("text/html")
            if not html:
                continue
            table = Tables()
            table.feed("".join(html))
            if not table.rows:
                continue
            header = table.rows[0]
            for name, fields in formats.items():
                if name in result or not set(fields[:5]).issubset(header):
                    continue
                rows = []
                for raw in table.rows[1:]:
                    record = dict(zip(header, raw))
                    key = record.get(fields[0], "")
                    if not key or key == "...":
                        continue
                    item = {fields[0]: key}
                    for col in fields[1:]:
                        try:
                            value = float(record.get(col, ""))
                            item[col] = value if math.isfinite(value) else None
                        except ValueError:
                            item[col] = None
                    rows.append(item)
                if rows:
                    result[name] = rows
    return result


def extract(notebook, mode, filename):
    figures = []
    section = None
    title = ""
    for n, cell in enumerate(notebook["cells"], 1):
        for line in "".join(cell.get("source", [])).splitlines():
            if cell["cell_type"] == "code" and not line.lstrip().startswith("#"):
                continue
            found = HEADING.match(line)
            if found:
                section = found[1] + (found[2] or "").lower()
                title = line.strip("#* -=")[:120]
        if section not in TARGETS:
            continue
        for j, out in enumerate(cell.get("outputs", []), 1):
            if out.get("name") == "stderr" or out.get("output_type") == "error":
                continue
            data = out.get("data", {})
            table = Tables()
            table.feed("".join(data.get("text/html", [])))
            plain = "".join(out.get("text", data.get("text/plain", "")))
            found = list(labels(table.rows))
            if not found:
                found.extend(
                    labels(
                        [
                            re.split(r"\s+|[,;]", line.strip())
                            for line in plain.splitlines()
                        ]
                    )
                )
                found.extend(
                    re.findall(
                        r"(?i)\b(?:feature|row)[ _-]*(?:id)?[ _:#=-]+(\d+)\b(?!\.\d)",
                        plain,
                    )
                )
                for line in plain.splitlines():
                    m = re.match(
                        r"(?i)^\s*features?(?: ids?)?\s*[:=]\s*\[?([\d, ;]+)\]?$",
                        line.strip(),
                    )
                    if m:
                        found.extend(re.findall(r"\d+", m[1]))
            image = ""
            for mime in ("image/png", "image/jpeg"):
                if mime in data:
                    raw = base64.b64decode("".join(data[mime]))
                    if not raw.startswith((b"\x89PNG", b"\xff\xd8")):
                        raise ValueError("Invalid raster figure in notebook.")
                    image = f"data:{mime};base64," + base64.b64encode(raw).decode()
                    break
            if not plain and table.rows:
                plain = "\n".join("  ".join(r) for r in table.rows)
            if image and plain.startswith("<Figure size "):
                plain = ""
            if image or plain or found:
                figures.append(
                    dict(
                        mode=mode,
                        section=section,
                        title=title,
                        file=filename,
                        cell=n,
                        output=j,
                        image=image,
                        caption=plain[:6000],
                        proposed=list(dict.fromkeys(found)),
                        confirmed=[],
                    )
                )
    if not figures:
        raise ValueError(
            "No saved text, PNG or JPEG output found in sections 8, 9, 9bis or 9ter. Check headings and save notebook outputs, or import an ASCA table."
        )
    # Preserve text-only selections, suppress empty logging in graphical sections.
    if any(f["image"] for f in figures):
        figures = [f for f in figures if f["image"] or f["proposed"]]
    figures[0]["summary"] = saved_tables(notebook)
    return figures


def notebooks(content, filename, mode):
    if filename.lower().endswith(".eml"):
        message = BytesParser(policy=default).parsebytes(content)
        figures = []
        for part in message.walk():
            name = part.get_filename() or ""
            if name.lower().endswith(".ipynb"):
                figures.extend(notebooks(part.get_payload(decode=True), name, mode))
        if not figures:
            raise ValueError("No attached .ipynb files found in this message.")
        return figures
    if re.search(r"RP?NEG", filename, re.I):
        mode = "NEG"
    elif re.search(r"RP?POS", filename, re.I):
        mode = "POS"
    return extract(json.loads(content), mode, filename)
