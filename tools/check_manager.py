"""Exercise file, recovery and setup workflows against an isolated desktop."""

import argparse
import hashlib
import json
from pathlib import Path

from check_save_menus import FakeBridge, studio_with_server, synthetic_project


def check(page, server, directory, shots):
    """Edit a linked study rapidly and verify the actual pair on disk."""
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    bridge = FakeBridge(directory)
    server.files.bridge = bridge
    page.reload()
    page.wait_for_selector("#pipeline-title")
    page.evaluate("d => resetStudy(d,null,'search')", synthetic_project())
    page.evaluate("""() => {
        p.matchSettings={POS:{ppm:5,pinPolicy:'shared'}, NEG:{ppm:8}};
        journal('Created synthetic study');
    }""")
    target = Path(directory) / "Manager.metir"
    bridge.answers.append(str(target))
    page.keyboard.press("Control+s")
    page.wait_for_function("() => studyFiles.linked()?.name==='Manager.metir'")
    page.click('[data-act="project"]')
    page.wait_for_selector("#sm-autosave")
    page.fill("#sm-search", "empty list")
    assert page.locator("#sm-list .sm-row").count() == 0
    page.fill("#sm-search", "")
    assert page.locator("#sm-list .sm-row").count() == 2
    page.check("#sm-autosave")
    page.wait_for_function("() => studyFiles.auto()")
    # The box is locked while the setting is stored and then ignores Escape.
    page.wait_for_selector("#sm-autosave:enabled")
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=shots / "manager.png")
    page.keyboard.press("Escape")
    page.evaluate("""() => {
        for(let i=1;i<=5;i++) {
          p.features['POS/1'].notes='edit '+i;
          journal('Review notes');
        }
    }""")
    page.wait_for_function(
        "() => studyFiles.status()==='File saved' && !activeBook.pending"
    )
    raw = target.read_bytes()
    saved = json.loads(raw)
    sidecar = json.loads(target.with_suffix(".metadata.json").read_bytes())
    assert sidecar["sha256"] == hashlib.sha256(raw).hexdigest()
    assert sidecar["settings"]["matchSettings"] == saved["matchSettings"]
    assert saved["features"]["POS/1"]["notes"] == "edit 5"
    assert saved["workspace"]["page"] == "search"
    assert server.files.preferences()["autoSave"] is True
    page.click('[data-menu="file"]')
    page.click('[data-menu-item="doctor"]')
    page.wait_for_selector("#dr-db")
    page.click("#dr-all")
    assert page.locator("[data-component]:enabled:not(:checked)").count() == 0
    page.click("#dr-db")
    assert page.locator('[data-component="gnps"]').is_checked()
    assert not page.locator('[data-component="mist"]').is_checked()
    if shots:
        page.screenshot(path=shots / "doctor.png")
    page.keyboard.press("Escape")
    # Switching studies must flush the current book before a new project
    # can detach the link, even while the debounce timer is running.
    page.evaluate(
        """async d=>{
        p.features["POS/1"].notes="last change";
        journal("Review notes");
        await resetStudy(d,null,"pipeline");
    }""",
        synthetic_project(),
    )
    assert (
        json.loads(target.read_bytes())["features"]["POS/1"]["notes"] == "last change"
    )
    assert not page.evaluate("studyFiles.linked()")
    assert not errors, errors
    print(
        "Study manager, filtered studies, linked autosave, metadata, switch and Doctor passed."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shots", type=Path)
    with studio_with_server() as (page, server, folder):
        check(page, server, folder, parser.parse_args().shots)
