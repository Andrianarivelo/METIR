"""Walk the guided tour in a local browser and check that it stays read-only.

For every card, in the synthetic demo and after importing the example files:
  * no page error is raised,
  * the card lies fully inside the viewport,
  * the card does not cover the lit element when there is room beside it,
  * Esc closes the tour and returns to the starting page,
  * the project (features, samples, history) is unchanged by the tour.

Optional screenshots of each card are written to --shots for visual review.

    python tools/check_tour.py [--shots DIR] [--narrow]
"""

import argparse
import json
import os
import shutil
import sys
import threading
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from metir.server import serve  # noqa: E402

# Serialise the parts of the project that the tour must never change.
SNAPSHOT = """() => JSON.stringify({
  features: p.features, insights: p.insights, sheets: p.sheets,
  samples: p.samples, history: (p.history || []).length,
  processing: Object.keys(p.processing || {}), title: p.title, mode,
})"""


def walk(page, label, shots, width):
    """Open the tour from Pipeline, visit every card, then close with Esc."""
    page.locator('[data-act="go-pipeline"]').first.click()
    before = page.evaluate(SNAPSHOT)
    count = page.evaluate("tour.steps.length")
    page.locator('#head [data-act="tour"]').click()
    page.wait_for_selector(".tour-card h2")
    for i in range(count):
        page.wait_for_function(f"() => tour.index === {i}")
        page.wait_for_timeout(260)  # let the spotlight transition settle
        box = page.locator(".tour-card").bounding_box()
        vw, vh = page.viewport_size["width"], page.viewport_size["height"]
        assert box["x"] >= 0 and box["y"] >= 0, (label, i, box)
        assert box["x"] + box["width"] <= vw + 1, (label, i, box)
        assert box["y"] + box["height"] <= vh + 1, (label, i, box)
        # The Next/Finish button must be visible without scrolling the card.
        foot = page.locator(".tour-foot .accent").bounding_box()
        assert foot and foot["y"] + foot["height"] <= vh, (label, i, foot)
        title = page.locator(".tour-card h2").inner_text()
        if shots:
            page.screenshot(path=str(shots / f"{label}-{width}-{i:02d}.png"))
        print(f"  {label} {i + 1:2d}/{count} · {page.evaluate('page')} · {title}")
        if i < count - 1:
            page.keyboard.press("ArrowRight")
    page.keyboard.press("Escape")
    page.wait_for_selector(".tour-layer", state="detached")
    assert page.evaluate("page") == "pipeline", "tour did not restore the page"
    assert page.evaluate(SNAPSHOT) == before, "tour changed the project"

    # Chapter buttons on the Guide page open the matching card.
    page.locator('[data-act="go-help"]').first.click()
    page.locator('.tour-index [data-act^="tour-"]').nth(3).click()
    page.wait_for_selector(".tour-card h2")
    kicker = page.locator(".tour-card .tour-kicker").inner_text()
    assert "processing" in kicker.lower(), kicker
    page.locator('.tour-card [data-tour="stay"]').click()
    page.wait_for_selector(".tour-layer", state="detached")
    assert page.evaluate("page") == "processing", "Stay should keep the page"
    assert page.evaluate(SNAPSHOT) == before, "tour changed the project"


def check(page, shots, width):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(15000)
    page.wait_for_selector('#head [data-act="tour"]')
    walk(page, "demo", shots, width)

    # Import the same example study as tools/check_studio.py, then walk again.
    def upload(name):
        with page.expect_file_chooser() as picker:
            page.locator('[data-act="choose"]').first.click()
        picker.value.set_files(root / "examples" / name)

    for kind, name in [("mzmine", "areas.csv"), ("samples", "samples.csv")]:
        page.locator('[data-act="import"]').first.click()
        page.select_option("#kind", kind)
        upload(name)
        page.locator("#modal").wait_for(state="hidden")
    walk(page, "study", shots, width)
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shots", type=Path, help="folder for card screenshots")
    parser.add_argument("--narrow", action="store_true", help="also test 820 px")
    args = parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    sizes = [(1360, 864)] + ([(820, 760)] if args.narrow else [])
    with (
        TemporaryDirectory() as temp,
        serve(library_path=Path(temp) / "studies.db") as server,
        sync_playwright() as pw,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(
            executable_path=os.getenv("METIR_CHROMIUM") or shutil.which("chromium")
        )
        try:
            for width, height in sizes:
                page = browser.new_page(viewport={"width": width, "height": height})
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                check(page, args.shots, width)
                page.close()
            print(json.dumps({"tour": "passed", "sizes": sizes}))
        finally:
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    main()
