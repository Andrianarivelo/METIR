"""Build the offline help viewer and refresh its actual interface recordings.

Run check_figures.py --shots <empty folder>, then this script with the same
--shots argument. Rebuilding the HTML alone only requires Python-Markdown.
The application ships with these outputs and needs no documentation tools.
"""

import argparse
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from markdown import Markdown

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "metir/static"


def video(folder):
    """Use a shared palette for legible small labels and stable colors."""

    def ff(*args):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)

    with TemporaryDirectory() as work:
        frames = sorted(folder.glob("*.png"))
        if len(frames) < 2:
            raise ValueError(f"No recording in {folder}")
        for i, frame in enumerate(frames):
            note = frame.with_suffix(".txt").read_text(encoding="utf-8")
            Path(work, "note").write_text(note, encoding="utf-8")
            # Leave the full application visible, including the download bar.
            caption = f"drawtext=font=DejaVuSans:fontsize=19:fontcolor=0x5ff5d3:x=20:y=16:text='{i + 1:02}  /  {len(frames):02}',drawtext=font=DejaVuSans:fontsize=18:fontcolor=white:x=138:y=16:textfile={work}/note:expansion=none"
            ff(
                "-i",
                frame,
                "-vf",
                f"scale=1060:-2:flags=lanczos,pad=iw:ih+50:0:50:0x152940,{caption}",
                Path(work, frame.name),
            )
        ff(
            "-framerate",
            "1/3",
            "-i",
            Path(work, "%02d.png"),
            "-filter_complex",
            "split[a][b];[a]palettegen=stats_mode=full[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle",
            "-loop",
            "0",
            STATIC / ("guide-" + folder.name + ".gif"),
        )


def manual():
    text = (ROOT / "docs/MANUAL.md").read_text(encoding="utf-8")
    text = text.replace("../metir/static/", "")
    # Keep the packaged reader entirely local, with no external requests.
    text = re.sub(r"(?<!!)\[([^\]]+)\]\((?!#)[^)]+\)", r"\1", text)
    parser = Markdown(
        extensions=["toc", "tables", "fenced_code"],
        extension_configs={"toc": {"toc_depth": "2-2"}},
    )
    body = parser.convert(text).replace("<img ", '<img loading="lazy" ')
    html = (
        """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>METIR Studio · Field guide</title>
<link rel="stylesheet" href="manual.css"></head>
<body><aside><strong>METIR &nbsp; / &nbsp; FIELD GUIDE</strong>
<input type="search" aria-label="Find a topic" placeholder="Search chapters…">
<nav>"""
        + parser.toc
        + """</nav></aside><main>"""
        + body
        + """
<p id="no-match" hidden>No matching chapter. Try “sample”, “PCA” or “spectrum”.</p>
</main><script src="manual.js"></script></body></html>"""
    )
    (STATIC / "manual.html").write_text(html + "\n", encoding="utf-8")


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--shots", type=Path)
    opt = args.parse_args()
    if opt.shots:
        for folder in sorted(opt.shots.iterdir()):
            if folder.is_dir():
                video(folder)
    manual()
