"""Check the LC-MS settings help: "?" bubbles, guide panel and reset button.

In a local browser on the synthetic demo:
  * every setting has a "?" button whose bubble opens inside the window,
    explains the setting and lights up the matching guide steps,
  * Esc closes the bubble but keeps the dialog open,
  * clicking a label still focuses its own field,
  * the guide chips open the same bubbles,
  * Reset to defaults restores every value and keeps the chosen files,
  * the two simulated runs still process with the restored defaults.

    python tools/check_params.py [--shots DIR]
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

def check(page, shots):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(20000)
    page.wait_for_function("() => typeof p !== 'undefined' && !!p && !!$('nav button')")
    page.evaluate("rawDialog()")
    page.wait_for_selector(".raw-guide")
    keys = page.evaluate("[...rawFields.map((f) => f[0]), 'scansMode', 'correction', 'workers', 'profile']")
    defaults = page.evaluate("Object.fromEntries(rawFields.map(([k, , v]) => [k, String(v)]))")
    vw, vh = page.viewport_size["width"], page.viewport_size["height"]

    for key in keys:
        page.locator(f'.raw-form [data-tip="{key}"]').click()
        pop = page.locator("#modal .tip-pop")
        pop.wait_for()
        box = pop.bounding_box()
        assert 0 <= box["x"] and box["x"] + box["width"] <= vw, (key, box)
        assert 0 <= box["y"] and box["y"] + box["height"] <= vh, (key, box)
        text = pop.inner_text()
        assert len(text) > 80, (key, text)
        assert page.locator(".guide-steps li.on").count() >= 1, key
        # The first lit step is scrolled into view inside the guide panel.
        lit = page.locator(".guide-steps li.on").first.bounding_box()
        guide = page.locator(".raw-guide").bounding_box()
        assert guide["y"] - 1 <= lit["y"] and lit["y"] + lit["height"] <= guide["y"] + guide["height"] + 1, key
        assert pop.count() == 1, ("bubble closed by guide scroll", key)
        if shots and key in ("noise", "prevalence", "profile"):
            page.screenshot(path=str(shots / f"tip-{key}.png"))
        page.keyboard.press("Escape")
        pop.wait_for(state="detached")
        assert page.evaluate("$('#modal').open"), "Esc closed the dialog"

    # A label click must reach its input, not the neighbouring "?" button.
    page.locator('label[for="raw-noise"]').click()
    assert page.evaluate("document.activeElement.id") == "raw-noise"
    assert not page.locator(".tip-pop").count()

    # Guide chips open the same bubble.
    page.locator('.raw-guide [data-tip="rt"]').click()
    assert "retention time" in page.locator(".tip-pop").inner_text()
    page.locator(".raw-main > p").first.click()  # click elsewhere closes it
    page.locator(".tip-pop").wait_for(state="detached")

    # Change everything, choose files, then reset.
    page.set_input_files("#injections", [root / "metir/static/synthetic-1.mzML"])
    for key in defaults:
        page.fill(f"#raw-{key}", "7")
    page.select_option("#raw-scans-mode", "ms1")
    page.select_option("#raw-workers", "1")
    page.select_option("#raw-correction", "on")
    page.select_option("#raw-profile", "original")
    assert page.evaluate("$('#raw-ms2ppm').disabled")
    if shots:
        page.screenshot(path=str(shots / "dialog-edited.png"))
    page.locator('[data-act="raw-defaults"]').click()
    for key, value in defaults.items():
        assert page.input_value(f"#raw-{key}") == value, key
    assert page.input_value("#raw-scans-mode") == "all"
    assert page.input_value("#raw-workers") == "2"
    assert page.input_value("#raw-correction") == "off"
    assert page.input_value("#raw-profile") == "native"
    assert not page.evaluate("$('#raw-ms2ppm').disabled")
    assert page.evaluate("$('#injections').files.length") == 1, "reset dropped files"
    if shots:
        page.screenshot(path=str(shots / "dialog-reset.png"))

    # The full simulated batch still runs through the restructured dialog.
    page.evaluate("close()")
    page.evaluate("act('raw-example')")
    page.wait_for_function("() => p.raw?.[mode]?.settings", timeout=120000)
    settings = page.evaluate("p.raw[mode].settings")
    for key, value in defaults.items():
        assert float(settings[key]) == float(value), (key, settings[key])
    assert page.evaluate("all().length") == 3, "expected three simulated rows"
    assert not errors, errors
    print("Parameter help check passed:", len(keys), "settings explained.")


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
