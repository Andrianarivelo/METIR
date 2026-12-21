"""Check the LC-MS sample manager in a local browser on the simulated runs.

  * the Samples panel lists every injection with a checkbox,
  * ticking one injection and removing it re-aligns from memory: one
    injection is left, its metadata, factors and columns are kept and no
    stale feature remains,
  * adding the removed file again restores the original three features,
  * after a restart (no cached peak lists) kept injections ask for their files,
  * "Remove all" clears the polarity and opens the processing setup directly.

    python tools/check_samples.py [--shots DIR]
"""

import argparse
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

FIXTURES = [root / "metir/static/synthetic-1.mzML", root / "metir/static/synthetic-2.mzML"]


def statuses(page):
    """Name and status text of every row in the sample list."""
    return page.evaluate(
        "[...$$('#sample-list tbody tr')].map(r => [r.cells[1].textContent, r.cells[5].textContent])"
    )


def check(page, shots):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("dialog", lambda dialog: dialog.accept())
    page.set_default_timeout(30000)
    page.wait_for_function("() => typeof p !== 'undefined' && !!p && !!$('nav button')")

    # Two simulated injections, three aligned features.
    page.evaluate("act('raw-example')")
    page.wait_for_function("() => p.raw?.[mode]?.batch", timeout=120000)
    assert page.evaluate("all().length") == 3
    first = page.evaluate("all().map(f => [f.mz, f.rt]).sort()")
    # Metadata entered by the user, including a factor, must survive removal.
    page.evaluate(
        """() => {
          const s = p.samples[mode];
          s['synthetic-1.mzML'].injection_order = '7';
          s['synthetic-1.mzML'].diet = 'A';
          s['synthetic-2.mzML'].diet = 'B';
          p.sheets[mode].columns.splice(2, 0, 'diet');
          p.sheets[mode].factors = ['diet'];
        }"""
    )

    # Panel lists both injections as kept.
    page.locator('[data-act="raw-samples"]').first.click()
    page.wait_for_selector("#sample-list tbody tr")
    assert statuses(page) == [
        ["synthetic-1.mzML", "Kept"],
        ["synthetic-2.mzML", "Kept"],
    ], statuses(page)
    assert page.evaluate("$('[data-act=samples-apply]').disabled")

    # Multi-select: select all, then keep, leaves nothing marked.
    page.check("#sample-all")
    assert page.locator("#sample-list input:checked").count() == 2
    page.locator('[data-act="samples-remove"]').click()
    assert [s for _, s in statuses(page)] == ["Removed", "Removed"]
    page.check("#sample-all")
    page.locator('[data-act="samples-keep"]').click()
    assert [s for _, s in statuses(page)] == ["Kept", "Kept"]

    # Remove the second injection and re-align from memory.
    page.check('[data-sample="synthetic-2.mzML"]')
    page.locator('[data-act="samples-remove"]').click()
    if shots:
        page.screenshot(path=str(shots / "samples-remove.png"))
    page.locator('[data-act="samples-apply"]').click()
    page.wait_for_function("() => p.raw[mode].runs.length === 1")
    assert page.evaluate("Object.keys(p.samples[mode])") == ["synthetic-1.mzML"]
    assert page.evaluate(
        "all().every(f => Object.keys(f.areas).join() === 'synthetic-1.mzML')"
    ), "stale areas"
    assert page.evaluate("p.files.filter(f => f.mode === mode).length") == 1
    kept = page.evaluate("p.samples[mode]['synthetic-1.mzML']")
    assert kept["injection_order"] == "7" and kept["diet"] == "A", kept
    assert kept["sample_group"] == "A", kept
    assert page.evaluate("p.sheets[mode].factors") == ["diet"]
    assert "diet" in page.evaluate("p.sheets[mode].columns")
    assert "Samples · 1" in page.inner_text(".raw-actions")
    assert page.locator(".metrics strong").first.inner_text() == "1"
    if shots:
        page.screenshot(path=str(shots / "samples-after-remove.png"))

    # Add the second injection again: only one upload, original result back.
    page.locator('[data-act="raw-samples"]').first.click()
    page.wait_for_selector("#sample-list tbody tr")
    with page.expect_file_chooser() as chooser:
        page.locator('[data-act="samples-add"]').click()
    chooser.value.set_files([FIXTURES[1]])
    assert statuses(page)[1][0] == "synthetic-2.mzML"
    assert statuses(page)[1][1].startswith("New")
    page.locator('[data-act="samples-apply"]').click()
    page.wait_for_function("() => p.raw[mode].runs.length === 2")
    assert page.evaluate("all().map(f => [f.mz, f.rt]).sort()") == first

    # Without cached peak lists, kept injections need their original files.
    page.evaluate("p.raw[mode].batch = 'expired'")
    page.locator('[data-act="raw-samples"]').first.click()
    page.wait_for_selector("#sample-list tbody tr")
    page.check('[data-sample="synthetic-2.mzML"]')
    page.locator('[data-act="samples-remove"]').click()
    assert statuses(page)[0][1] == "Kept · needs its file"
    assert page.evaluate("$('[data-act=samples-apply]').disabled")
    page.set_input_files("#sample-files", [FIXTURES[0]])
    assert statuses(page)[0][1] == "Replaced · new file"
    assert not page.evaluate("$('[data-act=samples-apply]').disabled")
    if shots:
        page.screenshot(path=str(shots / "samples-relocate.png"))
    page.locator('[data-act="samples-apply"]').click()
    page.wait_for_function("() => p.raw[mode].runs.length === 1")

    # Remove all: polarity cleared, setup dialog opens without the guard.
    page.locator('[data-act="raw-samples"]').first.click()
    page.wait_for_selector("#sample-list tbody tr")
    page.locator('[data-act="samples-clear"]').click()
    page.wait_for_selector("#injections")
    assert page.evaluate("!p.raw?.[mode] && !all().length")
    assert page.evaluate("Object.keys(p.samples[mode]).length") == 0
    if shots:
        page.screenshot(path=str(shots / "samples-cleared.png"))
    assert not errors, errors
    print("Sample manager check passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shots", type=Path, help="folder for screenshots")
    args = parser.parse_args()
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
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
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            check(page, args.shots)
        finally:
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    main()
