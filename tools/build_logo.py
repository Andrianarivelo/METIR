"""Record the app's original SVG at a deterministic frame rate for the README.

Run from source with Playwright, Chromium and ffmpeg. The SVG stays live and
honors reduced motion in the desktop app. The GIF works in GitHub's image proxy.
"""

import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
svg = (root / "metir/static/pulse.svg").read_text()
with TemporaryDirectory() as work, sync_playwright() as pw:
    browser = pw.chromium.launch(
        executable_path=os.getenv("METIR_CHROMIUM") or shutil.which("chromium")
    )
    page = browser.new_page(viewport={"width": 192, "height": 192})
    page.set_content(
        """<style>body{margin:0;background:#0e1929}svg{width:192px;height:192px}</style>"""
        + svg
    )
    page.evaluate("document.getAnimations().forEach(a=>a.pause())")
    for frame in range(80):
        page.evaluate(
            "ms=>document.getAnimations().forEach(a=>a.currentTime=ms)", frame * 50
        )
        page.screenshot(path=Path(work) / f"{frame:02d}.png")
    browser.close()
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-framerate",
            "20",
            "-i",
            Path(work) / "%02d.png",
            "-filter_complex",
            "split[a][b];[a]palettegen[p];[b][p]paletteuse=dither=bayer:bayer_scale=3",
            "-loop",
            "0",
            root / "docs/metir.gif",
        ],
        check=True,
    )
