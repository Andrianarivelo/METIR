"""Read saved Jupyter outputs as data only, including notebook attachments from .eml."""

import base64
import json
import re
from email.parser import BytesParser
from email.policy import default
from html.parser import HTMLParser

from .chem import normal

HEADING = re.compile(
    r"^\s*(?:[#*=-]+\s*)*(?:section\s*)?(\d{1,2})\s*(bis|ter)?(?=$|[.\s:)_*—–-])", re.I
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
    if "RNEG" in filename.upper():
        mode = "NEG"
    elif "RPPOS" in filename.upper():
        mode = "POS"
    return extract(json.loads(content), mode, filename)
