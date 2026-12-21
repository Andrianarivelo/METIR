"""Check that a second metadata file completes only the unlinked injections.

In a local browser on the two simulated runs (marked as a real study):
  * a first file links synthetic-1 (group A, injection order 1),
  * a second file holds synthetic-2 and a conflicting row for synthetic-1,
  * the dialog offers "Keep linked injections", ticked by default,
  * the preview reports one injection kept, no conflict, and Apply fills
    synthetic-2 while synthetic-1 stays exactly as it was.

    python tools/check_metadata_keep.py [--shots DIR]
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

FIRST = "sample,group,position\\nsynthetic-1,A,1\\n"
SECOND = "sample,group,position\\nsynthetic-2,B,2\\nsynthetic-1,C,9\\n"


def load(page, name, text):
    """Open the metadata dialog for an in-memory CSV file."""
    page.evaluate(
        f"importMetadata(new File([\"{text}\"], \"{name}\", {{type: 'text/csv'}}), 'samples').catch(fail)"
    )
    page.wait_for_selector("#join-sheet:not([disabled])")


def check(page, shots):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(30000)
    page.wait_for_function("() => typeof p !== 'undefined' && !!p && !!$('nav button')")
    page.evaluate("act('raw-example')")
    page.wait_for_function("() => p.raw?.[mode]?.settings", timeout=120000)
    page.evaluate("p.raw[mode].simulated = false; p.title = 'Metadata check'")

    # First file: no earlier import, so no keep option is shown.
    load(page, "first.csv", FIRST)
    assert not page.locator("#keep-linked").count()
    page.select_option("#join-order", "position")
    page.wait_for_selector("#join-sheet:not([disabled])")
    page.click("#join-sheet")
    page.wait_for_function("() => !$('#modal').open")
    before = page.evaluate("p.samples[mode]['synthetic-1.mzML']")
    assert before["group"] == "A" and before["injection_order"] == "1", before

    # Second file: keep is offered and ticked, the conflicting row is ignored.
    load(page, "second.csv", SECOND)
    assert page.is_checked("#keep-linked")
    assert "Protect previous links" in page.inner_text("#modal-help-reading")
    page.select_option("#join-order", "position")
    page.wait_for_selector("#join-sheet:not([disabled])")
    note = page.inner_text("#match-count")
    assert "1 matched" in note and "1 already linked" in note, note
    assert "differ" not in note, note
    if shots:
        page.screenshot(path=str(shots / "metadata-keep.png"))
    # Unticking shows the conflict again, ticking restores the safe preview.
    page.uncheck("#keep-linked")
    page.wait_for_selector("#replace-cells")
    assert "Resolve conflicting values" in page.inner_text("#modal-help-reading")
    page.check("#keep-linked")
    page.wait_for_selector("#join-sheet:not([disabled])")
    assert "Resolve conflicting values" not in page.inner_text("#modal-help-reading")
    page.click("#join-sheet")
    page.wait_for_function("() => !$('#modal').open")
    after = page.evaluate("p.samples[mode]")
    assert after["synthetic-1.mzML"] == before, (after["synthetic-1.mzML"], before)
    assert after["synthetic-2.mzML"]["group"] == "B"
    assert after["synthetic-2.mzML"]["injection_order"] == "2"
    # If all IDs are already linked, explain why Apply is disabled. Reading
    # the explanation must leave the protective checkbox and study intact.
    page.evaluate(
        f"importMetadata(new File([\"{SECOND}\"], 'second.csv'), 'samples').catch(fail)"
    )
    page.wait_for_selector(
        "#modal-help-reading :text('All matches already have metadata')"
    )
    assert page.is_checked("#keep-linked") and page.is_disabled("#join-sheet")
    assert page.evaluate("p.samples[mode]") == after
    assert not errors, errors
    print("Metadata keep check passed.")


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
