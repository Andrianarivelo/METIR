"""Exercise Combine through the live desktop server without any research files."""

import argparse
import json
from pathlib import Path

from check_pipeline import studio


def check(page, shots=None):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(12000)
    page.wait_for_selector("#pipeline-title")
    page.set_viewport_size({"width": 1360, "height": 900})

    def capture(text):
        if not shots:
            return
        folder = shots / "dual"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{len(list(folder.glob('*.png'))):02}.png"
        page.mouse.move(2, 2)
        page.wait_for_timeout(300)
        page.screenshot(path=path)
        path.with_suffix(".txt").write_text(text, encoding="utf-8")

    def download(selector):
        with page.expect_download() as save:
            page.locator(selector).first.click()
        return save.value.path().read_bytes().decode("utf-8")

    page.click('[data-act="go-dual"]')
    page.click("#du-tune summary")
    capture("Choose a shared group and check mass, retention time and specimen IDs.")
    page.click("#du-run")
    page.wait_for_selector("#du-report")
    assert "Cholic acid" in page.inner_text("#du-table")
    assert "Hypoxanthine" in page.inner_text("#du-table")
    assert "Conflict" in page.inner_text("#du-table")
    assert "Hypoxanthine" in download("#du-csv")
    assert "SIMULATION" in download("#du-report")
    page.locator("#du-tabs").evaluate("el=>el.scrollIntoView()")
    capture("Inspect common structures and conflicts. The box shows both tolerances.")
    page.click('[data-du-tab="changes"]')
    assert "Cholic acid" in download("#du-csv")
    page.click('[data-du-tab="panels"]')
    page.locator("#du-tabs").evaluate("el=>el.scrollIntoView()")
    capture(
        "Check panel coverage. Only the same compounds can contribute to both scores."
    )
    assert "Bile acid pool" in download("#du-csv")
    assert page.locator("#du-out svg.plot-export").count() == 1
    page.click('[data-du-tab="ions"]')
    page.fill("#du-search", "Cholic acid")
    assert page.locator(".du-scroll tbody tr").count() == 2
    page.click('[data-du-ion="NEG/1042"]')
    assert page.evaluate('mode==="NEG" && selected==="NEG/1042" && page==="explore"')
    page.click('[data-act="go-dual"]')
    page.click("#du-example")
    page.wait_for_function(
        "()=>p.dualExample && !pendingJob && document.querySelector('#du-report')"
    )
    page.click('[data-du-tab="edges"]')
    assert "¹³C M+2" in page.inner_text("#du-table")
    capture("Trace carbon isotopes and sodium back to their original ion.")
    page.click('[data-du-tab="panels"]')
    assert "Aromatic amino acids" in page.inner_text("#du-table")
    assert "Same direction" in page.inner_text("#du-table")
    page.click('[data-du-panel="Aromatic amino acids"]')
    assert "C00078" in page.inner_text("#du-members")
    assert "NEG/8101" in page.inner_text("#du-members")
    page.click("#du-hide")
    assert "RPOS-RNEG" in download('#du-out .plot-tools button:text-is("CSV")')
    page.locator("#du-tabs").evaluate("el=>el.scrollIntoView()")
    capture(
        "Read the paired coverage bars and compare score differences with 95% intervals."
    )
    page.evaluate('async()=>resetStudy(await api("demo"),null,"dual")')
    page.set_viewport_size({"width": 820, "height": 760})
    assert page.evaluate(
        "document.querySelector('.page').scrollWidth<=document.querySelector('.page').clientWidth+1"
    )
    page.evaluate('journal("Review change")')
    page.evaluate("render()")
    assert page.locator("#du-report").count() == 0
    # Fresh one-sided projects, in a private temporary study database.
    second = page.evaluate("""async ()=>{
      const copy=mode=>({version:1,demo:false,title:mode,features:Object.fromEntries(Object.entries(p.features).filter(([k,f])=>f.mode===mode)),samples:{POS:{},NEG:{},[mode]:p.samples[mode]},models:{POS:[],NEG:[]},files:[],figures:[]});
      const neg=copy('NEG');await resetStudy(copy('POS'),null,'dual');return neg;
    }""")
    page.set_input_files(
        "#du-file",
        {
            "name": "example.metir",
            "mimeType": "application/json",
            "buffer": json.dumps(second).encode(),
        },
    )
    page.wait_for_selector("#du-form")
    assert page.evaluate(
        'p.title==="POS + NEG" && Object.keys(p.features).length===316'
    )
    page.click("#du-run")
    page.wait_for_selector("#du-report")
    assert "SIMULATION" not in download("#du-report")
    # Restored studies retain numerical results and settings, never executable reports.
    original = download("#du-csv")
    assert page.evaluate("p.dual && !p.dual.report && p.dualSettings.ppm === 5")
    page.evaluate("""async () => {
      const copy=JSON.parse(JSON.stringify(p));
      copy.dual.report = "<script>forgedStoredReport()</script>";
      await resetStudy(copy,null,"dual");
    }""")
    assert download("#du-csv") == original
    assert "forgedStoredReport" not in download("#du-report")
    page.evaluate("journal('Review change')")
    assert page.evaluate("!p.dual && p.dualSettings.ppm===5")
    assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", type=Path)
    with studio() as page:
        check(page, parser.parse_args().shots)
    print("Combined study, candidate review, panel coverage and downloads passed.")
