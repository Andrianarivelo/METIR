"""Repeat the import-to-export check in a local browser using synthetic files."""

from pathlib import Path
import os
from tempfile import TemporaryDirectory
import threading
import shutil
import sys
from playwright.sync_api import sync_playwright

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from metir.server import serve


def check(page):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(12000)

    def click(action):
        page.locator(f'[data-act="{action}"]').first.click()

    def upload(action, name):
        with page.expect_file_chooser() as picker:
            click(action)
        picker.value.set_files(root / "examples" / name)

    # Loading a first file must replace the simulated demonstration.
    click("go-explore")
    page.wait_for_selector("#structure")
    files = [
        ("notebook", "selection.ipynb"),
        ("mzmine", "areas.csv"),
        ("samples", "samples.csv"),
        ("sirius", "structures.csv"),
        ("canopus", "classes.tsv"),
        ("spectral", "matches.tsv"),
    ]
    for index, (kind, name) in enumerate(files):
        click("import")
        page.select_option("#kind", kind)
        upload("choose", name)
        page.locator("#modal").wait_for(state="hidden")
        if not index:
            assert page.input_value("#figids") == "101, 102"
            page.fill("#figterm", "Diet contrast")
            click("confirm")
            page.get_by_text("Selection recorded").wait_for()
        assert page.evaluate("p.files.length") == index + 1

    click("go-asca")
    click("fit")
    click("run")
    page.wait_for_selector(".large")
    click("go-explore")
    page.fill("#query", "101")
    click("detail-Evidence")
    assert "L-Tryptophan" in page.locator("aside").inner_text()
    click("go-transfer")
    with page.expect_download() as downloaded:
        upload("subset", "ions.mgf")
    assert "102" in page.locator("#mgfresult").inner_text()
    assert "FEATURE_ID=101" in downloaded.value.path().read_text()
    click("go-fit")
    click("stats")
    click("runstats")
    page.wait_for_selector(".chart svg")
    click("stat-Volcano")
    click("stat-Heatmap")
    assert not errors, errors


if __name__ == "__main__":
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
            page = browser.new_page(viewport={"width": 1360, "height": 864})
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            check(page)
            print("Studio check passed.")
        finally:
            browser.close()
            server.shutdown()
