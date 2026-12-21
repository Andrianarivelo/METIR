"""Check that the sample metadata link dialog explains what it expects.

On a real (non-demo) study built from examples/areas.csv:
  * the dialog lists the study's injection names and the match count of
    every column, and preselects the column that names the injections,
  * a non-matching column shows both lists side by side, points at the
    matching column and keeps Apply disabled,
  * the matching column enables Apply and the join adds the metadata,
  * a sheet with no matching column says so in plain words,
  * the "?" help for the ID column opens.

    python tools/check_metadata_link.py [--shots DIR]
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

# Code does not name any injection, Label does (S01..S08 in areas.csv).
MATCHING = "Code,Label,Group\n" + "".join(
    f"X{i:02d},S{i:02d},{'A' if i < 5 else 'B'}\n" for i in range(1, 9)
)
UNRELATED = "Sample_ID,Group\nF01,Saline\nF02,Morphine\n"


def open_link(page, name, text):
    """Open the dialog through the same function as the Metadata button."""
    page.evaluate(
        "([n, t]) => importMetadata(new File([t], n), 'samples').catch(fail)",
        [name, text],
    )
    page.wait_for_selector("#join-key")
    page.wait_for_function(
        "() => !/Checking/.test(document.querySelector('#match-count').textContent)"
    )


def check(page, shots):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(20000)
    page.wait_for_function("() => typeof p !== 'undefined' && !!p")

    # Build a real study from the example aligned table.
    page.locator('[data-act="import"]').first.click()
    page.select_option("#kind", "mzmine")
    with page.expect_file_chooser() as picker:
        page.locator('[data-act="choose"]').first.click()
    picker.value.set_files(root / "examples" / "areas.csv")
    page.locator("#modal").wait_for(state="hidden")
    assert not page.evaluate("p.demo"), "example import should leave the demo"
    names = page.evaluate("Object.values(p.samples[mode]).map((s) => s.sample_id)")

    # 1. The dialog explains the expectation and preselects the right column.
    open_link(page, "matching.csv", MATCHING)
    help_text = page.locator(".join-help").inner_text()
    assert "What METIR expects" in help_text and names[0] in help_text
    assert page.input_value("#join-key") == "Label", "should preselect Label"
    assert page.locator("#auto-key").count() == 1
    label = page.locator('#join-key option[value="Label"]').inner_text()
    assert f"{len(names)} of {len(names)} matched" in label, label
    page.wait_for_function("() => !document.querySelector('#join-sheet').disabled")
    if shots:
        page.screenshot(path=str(shots / "link-auto.png"))

    # 2. Choosing the wrong column explains the mismatch and blocks Apply.
    page.select_option("#join-key", "Code")
    page.locator(".join-miss").wait_for()
    assert page.locator("#auto-key").is_hidden(), "stale automatic-choice note"
    miss = page.locator(".join-miss").inner_text()
    assert "X01" in miss and names[0] in miss and "Label" in miss, miss
    assert page.locator("#join-sheet").is_disabled()
    assert page.locator("#err").inner_text() == "", "no duplicate red error"
    if shots:
        page.screenshot(path=str(shots / "link-miss.png"))

    # 3. The "?" next to the ID column explains it.
    page.locator('[data-tip="joinKey"]').click()
    assert "injections" in page.locator(".tip-pop").inner_text()
    page.keyboard.press("Escape")
    assert page.evaluate("$('#modal').open")

    # 4. Back to the matching column: Apply works and the metadata arrives.
    page.select_option("#join-key", "Label")
    page.wait_for_function("() => !document.querySelector('#join-sheet').disabled")
    page.locator("#join-sheet").click()
    page.locator("#modal").wait_for(state="hidden")
    groups = page.evaluate("Object.values(p.samples[mode]).map((s) => s.group)")
    assert groups.count("A") == 4 and groups.count("B") == 4, groups

    # 5. A sheet that names none of the injections says so plainly.
    open_link(page, "unrelated.csv", UNRELATED)
    page.locator(".join-miss").wait_for()
    miss = page.locator(".join-miss").inner_text()
    assert "No column of this sheet names an injection" in miss, miss
    assert page.locator("#join-sheet").is_disabled()
    if shots:
        page.screenshot(path=str(shots / "link-none.png"))

    # 6. The case reported by the user: a study holding only QC runs.
    page.evaluate("Object.values(p.samples[mode]).forEach((s) => (s.sample_type = 'QC'))")
    page.evaluate("close()")
    open_link(page, "unrelated.csv", UNRELATED)
    page.locator(".join-miss").wait_for()
    miss = page.locator(".join-miss").inner_text()
    assert "only contains QC or blank injections" in miss, miss
    if shots:
        page.screenshot(path=str(shots / "link-qc-only.png"))
    assert not errors, errors
    print("Metadata link check passed.")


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
            page = browser.new_page(viewport={"width": 1360, "height": 900})
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            check(page, args.shots)
        finally:
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    main()
