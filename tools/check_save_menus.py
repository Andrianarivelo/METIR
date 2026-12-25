"""Check that Save keeps Auto-match results and pins, and exercise the File and View menus.

All observations are synthetic. A temporary study library is used, so the
default library in the home folder is never read or modified.

Run:  python tools/check_save_menus.py
"""

import json
import os
import shutil
import sys
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from metir.server import serve  # noqa: E402
from metir import io  # noqa: E402

# ---------------------------------------------------------------------------
# Synthetic reference spectrum and HMDB row (identical to check_automatch.py)
# ---------------------------------------------------------------------------
KEY = "RYYVLZVUVIJVGH-UHFFFAOYSA-N"
MZ = 195.087652
MGF = f"""BEGIN IONS
SPECTRUMID=CCMSLIB00000000001
NAME=Synthetic standard
SMILES=Cn1c(=O)c2c(ncn2C)n(C)c1=O
PEPMASS={MZ}
ADDUCT=[M+H]+
76.1 3
118.064 13
146.06 9
END IONS
"""
TABLE = f"""accession,name,formula,monoisotopic_mass,inchikey,biospecimen_locations
HMDB0001847,Caffeine,C8H10N4O2,194.08037556,{KEY},Blood
"""
MODEL_TIMEOUT_MS = 240000  # first run may load local spectrum models from disk


def synthetic_project():
    """Two POS ions at the caffeine [M+H]+ m/z and one unrelated NEG ion."""
    p = io.project("Save check study")
    for mode, ident, mz in (("POS", "1", MZ), ("POS", "2", MZ + 0.0004), ("NEG", "1", 301.1)):
        f = io.feature(p, mode, ident)
        f.update(mz=mz, rt=4.2, aligned=True, effects={})
    return p


def check(page):
    """Auto-match, pin every lead, Save, reopen the saved file, then menus."""
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.wait_for_selector("#pipeline-title")
    page.evaluate("project => resetStudy(project,null,'search')", synthetic_project())
    page.evaluate("journal('Created synthetic study')")

    def act(action):
        page.locator(f'[data-act="{action}"]:visible').first.click()

    def menu(name):
        page.click(f'[data-menu="{name}"]')

    def upload(selector, name, data):
        page.set_input_files(
            selector, dict(name=name, mimeType="text/plain", buffer=data.encode())
        )

    # --- 1. Configure an offline search with automatic pinning switched off ---
    act("match-settings")
    page.wait_for_selector("#am-config")
    page.uncheck("#am-opt-autoDownload")
    page.locator("details.am-group").first.locator("summary").click()
    page.uncheck("#am-opt-ms2query")
    page.uncheck("#am-opt-autoPin")
    for source, name, text in (("hmdb", "test.csv", TABLE), ("gnps", "ref.mgf", MGF)):
        upload("#am-file-" + source, name, text)
        page.wait_for_function(
            "([k,v])=>!pendingJob && document.querySelector('#am-'+k+'-source').textContent.startsWith(v)",
            arg=[source, name],
        )
    page.click("#am-config button[type=submit]")
    page.wait_for_selector("#am-config", state="hidden")

    # --- 2. Auto-search, then select every lead and pin them in one action ---
    act("match-run")
    page.wait_for_function(
        "() => !pendingJob && p.matching?.POS?.rows?.length", timeout=MODEL_TIMEOUT_MS
    )
    page.wait_for_selector("#am-select-all")
    page.select_option("#am-filter", "All ions")
    page.click("#am-select-all")
    page.click("#am-pin-selected")
    page.wait_for_function("() => Object.values(p.features).some(f => f.reference)")
    pinned = page.evaluate(
        "Object.values(p.features).filter(f=>f.reference).map(f=>f.key).sort()"
    )
    assert pinned, "No lead was pinned"
    live = json.loads(page.evaluate("JSON.stringify(p)"))

    # --- 3. Save from a focused checkbox: Ctrl+S must still save the study ---
    # Before this fix, Ctrl+S was ignored while any input had focus.
    page.focus("#am-find")
    with page.expect_download() as saved:
        page.keyboard.press("Control+s")
    text = saved.value.path().read_text(encoding="utf-8")
    on_disk = json.loads(text)
    assert saved.value.suggested_filename.endswith(".metir")
    title = page.evaluate("p.title")
    for text_, name in (
        ("E\u0301tude: plasma β", "Étude_ plasma β"),
        ("血漿研究" * 40, ("血漿研究" * 15)),
    ):
        page.evaluate("t => { p.title = t; }", text_)
        with page.expect_download(
            lambda file: file.suggested_filename.endswith(".metir")
        ) as named:
            page.keyboard.press("Control+s")
        got = named.value.suggested_filename
        assert got == name + ".metir", got
    page.evaluate("t => { p.title = t; }", title)
    assert on_disk["matching"]["POS"]["rows"] == live["matching"]["POS"]["rows"]
    assert on_disk["matching"]["POS"]["settings"] == live["matching"]["POS"]["settings"]
    saved_pins = sorted(k for k, f in on_disk["features"].items() if f.get("reference"))
    assert saved_pins == pinned, (saved_pins, pinned)
    for k in pinned:
        assert on_disk["features"][k]["reference"] == live["features"][k]["reference"]

    # --- 4. The local autosave revision holds the same results ---
    page.evaluate("finishWrites()")
    assert not page.evaluate("activeBook.error")
    stored = page.evaluate(
        "api('library/open',{id:activeBook.id,revision:activeBook.revision})"
    )
    assert stored["matching"]["POS"]["rows"] == live["matching"]["POS"]["rows"]
    assert sorted(k for k, f in stored["features"].items() if f.get("reference")) == pinned

    # --- 5. Reopen the saved file through File > Open and compare ---
    page.evaluate("api('demo').then(d => resetStudy(d, null, 'pipeline'))")
    page.wait_for_function("() => p.demo")
    menu("file")
    with page.expect_file_chooser() as chooser:
        page.click('[data-menu-item="open"]')
    chooser.value.set_files(saved.value.path())
    page.wait_for_function("() => p.matching?.POS?.rows?.length")
    reopened = json.loads(page.evaluate("JSON.stringify(p)"))
    assert reopened["matching"]["POS"]["rows"] == live["matching"]["POS"]["rows"]
    assert sorted(k for k, f in reopened["features"].items() if f.get("reference")) == pinned

    # --- 6. File menu: recent studies, save as, new study ---
    menu("file")
    assert page.is_visible('[data-menu-item="recent"]')
    page.hover('[data-menu-item="recent"]')
    page.wait_for_selector("[data-recent-book]:visible")
    menu("file")  # second click closes the menu
    assert not page.locator(".menu-pop").count()
    menu("file")
    with page.expect_download() as copy:
        page.click('[data-menu-item="saveas"]')
    assert json.loads(copy.value.path().read_text(encoding="utf-8"))["matching"]["POS"]
    menu("file")
    page.click('[data-menu-item="new"]')
    page.fill("#newtitle", "Empty second study")
    page.click('#modal [data-act="new"]')
    page.wait_for_function("() => p.title === 'Empty second study' && !p.matching")
    # Recent studies list now offers the saved one; reopening restores pins.
    menu("file")
    page.hover('[data-menu-item="recent"]')
    page.locator("[data-recent-book]", has_text="Save check study").first.click()
    page.wait_for_function("() => p.title === 'Save check study' && p.matching?.POS")
    assert sorted(
        page.evaluate("Object.values(p.features).filter(f=>f.reference).map(f=>f.key)")
    ) == pinned

    # --- 7. View menu: zoom, compact navigation, help panel, polarity ---
    menu("view")
    page.click('[data-menu-item="zoom-in"]')
    assert page.evaluate("getComputedStyle(document.documentElement).zoom") != "1"
    # The zoomed page must still fit the window without a scrollbar.
    assert page.evaluate(
        "document.documentElement.scrollHeight <= innerHeight + 1"
    ), "Zoomed layout overflows the window"
    menu("view")
    page.click('[data-menu-item="zoom-reset"]')
    assert page.evaluate("getComputedStyle(document.documentElement).zoom") == "1"
    menu("view")
    page.click('[data-menu-item="compact-nav"]')
    assert page.evaluate("document.body.classList.contains('nav-compact')")
    menu("view")
    page.click('[data-menu-item="compact-nav"]')
    menu("view")
    page.click('[data-menu-item="mode-NEG"]')
    assert page.evaluate("mode") == "NEG"
    help_was_open = page.is_visible("#help-guide")
    menu("view")
    page.click('[data-menu-item="help"]')
    assert page.is_visible("#help-guide") != help_was_open
    # Keyboard: Alt+F opens File, Escape closes it.
    page.keyboard.press("Alt+f")
    assert page.is_visible('.menu-pop [data-menu-item="save"]')
    page.keyboard.press("Escape")
    assert not page.locator(".menu-pop").count()
    assert not errors, errors
    print("Browser: Save keeps Auto-match results and pins; File and View menus passed.")
    return pinned


class FakeBridge:
    """Answers native dialogs with fixed paths, as the desktop shell would."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.answers = []
        self.zooms = []

    def open_path(self):
        return self.answers.pop(0)

    def save_path(self, suggested):
        assert suggested.endswith(".metir"), suggested
        return self.answers.pop(0)

    def zoom(self, factor):
        self.zooms.append(factor)


def check_native(page, server, folder, pinned):
    """Desktop route: Save as writes a file, Save overwrites it, Open recent reopens."""
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    bridge = FakeBridge(folder)
    server.files.bridge = bridge
    page.reload()
    page.wait_for_selector("#pipeline-title")
    page.click('[data-menu="file"]')
    page.hover('[data-menu-item="recent"]')
    page.locator("[data-recent-book]", has_text="Save check study").first.click()
    page.wait_for_function("() => p.title === 'Save check study' && p.matching?.POS")

    # Save with no linked file behaves as Save as and asks once.
    target = Path(folder) / "native study.metir"
    bridge.answers.append(str(target))
    page.keyboard.press("Control+s")
    page.wait_for_function("() => document.querySelector('.toast').textContent.startsWith('Saved native study.metir')")
    first = json.loads(target.read_text(encoding="utf-8"))
    assert sorted(k for k, f in first["features"].items() if f.get("reference")) == pinned
    assert first["matching"]["POS"]["rows"]
    # Unpin nothing, but edit the title: the next Save overwrites silently.
    page.evaluate("p.title = 'Native renamed'; journal('Renamed study')")
    page.keyboard.press("Control+s")
    for _ in range(50):  # poll the file itself, up to 5 s
        if json.loads(target.read_text(encoding="utf-8"))["title"] == "Native renamed":
            break
        page.wait_for_timeout(100)
    else:
        raise AssertionError("Save did not overwrite the linked file")
    assert not bridge.answers, "Save asked for a path again"
    # Save as asks for a new path.
    other = Path(folder) / "second.metir"
    bridge.answers.append(str(other))
    page.click('[data-menu="file"]')
    page.click('[data-menu-item="saveas"]')
    page.wait_for_function("() => document.querySelector('.toast').textContent.startsWith('Saved second.metir')")
    assert other.is_file()
    # Open recent lists both files. Reopening restores results and pins.
    page.evaluate("api('demo').then(d => resetStudy(d, null, 'pipeline'))")
    page.wait_for_function("() => p.demo")
    page.click('[data-menu="file"]')
    page.hover('[data-menu-item="recent"]')
    page.wait_for_selector("[data-recent-file]")
    names = page.locator("[data-recent-file]").all_inner_texts()
    assert any("second.metir" in n for n in names) and any("native study.metir" in n for n in names)
    page.locator("[data-recent-file]", has_text="native study.metir").click()
    page.wait_for_function("() => p.title === 'Native renamed' && p.matching?.POS?.rows?.length")
    assert sorted(
        page.evaluate("Object.values(p.features).filter(f=>f.reference).map(f=>f.key)")
    ) == pinned
    # The page cannot write to a path no dialog has produced.
    try:
        page.evaluate("api('file/save',{project:p,path:'C:/Windows/evil.metir'})")
        raise AssertionError("Unknown path accepted")
    except Exception as exc:  # playwright wraps the page error
        assert "Choose the file again" in str(exc), exc
    # Desktop zoom is forwarded to the native view, not done with CSS.
    page.click('[data-menu="view"]')
    page.click('[data-menu-item="zoom-in"]')
    page.wait_for_timeout(300)
    assert bridge.zooms and bridge.zooms[-1] > 1
    assert page.evaluate("getComputedStyle(document.documentElement).zoom") == "1"
    page.click('[data-menu="view"]')
    page.click('[data-menu-item="zoom-reset"]')
    assert not errors, errors
    print("Desktop dialogs: Save as, silent Save, Open recent and path allowlist passed.")


@contextmanager
def studio_with_server():
    """Like check_pipeline.studio, but also returns the server and a temp folder."""
    with (
        tempfile.TemporaryDirectory() as folder,
        serve(library_path=Path(folder) / "studies.db") as server,
        sync_playwright() as pw,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(
            executable_path=os.getenv("METIR_CHROMIUM") or shutil.which("chromium")
        )
        page = browser.new_page(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        page.set_default_timeout(30000)
        try:
            page.goto(f"http://127.0.0.1:{server.server_port}/")
            yield page, server, folder
        finally:
            browser.close()
            server.shutdown()


if __name__ == "__main__":
    with studio_with_server() as (tab, service, scratch):
        found = check(tab)
        check_native(tab, service, scratch, found)
