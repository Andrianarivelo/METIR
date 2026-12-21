"""Rehearse the full molecular block workflow with synthetic data only."""

import argparse
import csv
import io
from pathlib import Path

from check_figures import inspect_figure
from check_pipeline import studio


def check(page, shots=None):
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(12000)
    page.set_viewport_size({"width": 1380, "height": 930})
    page.wait_for_selector("#pipeline-title")

    def capture(text):
        if not shots:
            return
        folder = shots / "blocks"
        folder.mkdir(parents=True, exist_ok=True)
        page.mouse.move(2, 2)
        page.wait_for_timeout(370)
        file = folder / f"{len(list(folder.glob('*.png'))):02}.png"
        page.screenshot(path=file)
        file.with_suffix(".txt").write_text(text, encoding="utf-8")

    def download(q):
        with page.expect_download() as downloaded:
            page.locator(q).first.click()
        return downloaded.value.path().read_bytes()

    def table(q):
        return list(csv.DictReader(io.StringIO(download(q).decode())))

    def label():
        return page.locator(".blk-totals").inner_text()

    def data(selector):
        return page.eval_on_selector(
            "#blk-" + selector + " svg", "el=>plotRows.get(el)"
        )

    page.click('nav [data-act="go-blocks"]')
    assert "10 significant of 158 tested" in label()
    assert len(data("wheel")) == 158
    assert sum(r["features"] for r in data("summary")) == 158
    capture(
        "Open Blocks. Read detection, change, significance and your review from outside in."
    )
    page.click("#blk-wheel .plot-tools button:last-child")
    page.select_option("#fl-theme", "Paper")
    (rows,) = inspect_figure(download("#fl-ZIP"))
    assert len(rows) == 158 and len({r["key"] for r in rows}) == 158
    assert sum(r["significant"] == "true" for r in rows) == 10
    page.click("#fl-close")
    page.locator('#blk-summary [data-sector="0"]').click()
    page.wait_for_selector("#blk-pca svg")
    assert len(data("pca")) == 32 and data("pca")[0]["used"] == 13
    assert len(data("rank")) == 13 and len(data("boxes")) == 192
    assert len(table('#blk-pca button:text-is("CSV")')) == 32
    capture(
        "Choose Amino acids. Compare signed changes and PCA for the entire eligible block."
    )
    page.locator("#blk-boxes").scroll_into_view_if_needed()
    capture(
        "Scroll down to inspect the original log areas, quartiles and individual samples."
    )
    page.click("#blk-members")
    page.select_option("#blk-show", "Detected + significant")
    assert page.locator("tr[data-member]").count() == 5
    capture(
        "Use Review this block and filter to detected features that also pass the q cutoff."
    )
    page.click("#blk-edit")
    page.fill("#blk-ids", "1042, 1079, 1116, INVALID")
    page.fill("#blk-name", "Aromatic amino acids")
    page.click("#blk-apply")
    assert "Unknown POS ID" in page.inner_text("#err")
    assert page.evaluate('!p.features["POS/1042"].block')
    page.fill("#blk-ids", "1042, 1079, 1116")
    page.select_option("#blk-role", "Of interest")
    page.fill("#blk-reason", "Check identity against standards")
    capture(
        "In Edit blocks, paste IDs or select families. Name the block and explain your review."
    )
    page.click("#blk-apply")
    page.wait_for_selector("#modal", state="hidden")
    assert "3 of interest" in label()
    results = table("#blk-rows")
    assert len(results) == 3 and {r["block"] for r in results} == {
        "Aromatic amino acids"
    }
    assert all(r["family"] == "Amino acids" for r in results)
    page.click('[data-blktab="Overview"]')
    page.wait_for_timeout(4800 if shots else 0)
    capture(
        "The new block has a violet review ring. Save the project and export the underlying CSV."
    )
    page.select_option("#blk-group", "Original families")
    assert len(data("summary")) == 11
    page.select_option("#blk-group", "My blocks")
    page.click("#blk-edit")
    page.locator(".blk-families label", has_text="Glycerolipids").click()
    page.locator(".blk-families label", has_text="Fatty acids").click()
    page.fill("#blk-name", "Lipids")
    page.click("#blk-apply")
    assert next(g["features"] for g in data("summary") if g["block"] == "Lipids") == 21
    page.click('[data-act="mode-NEG"]')
    assert "0 of interest" in label()
    page.click('[data-act="mode-POS"]')
    assert "3 of interest" in label()
    page.evaluate("resetStudy(JSON.parse(JSON.stringify(p)),null,'blocks')")
    assert "3 of interest" in label()
    # Test missing, invalid and workbook q values. Exercise the exact boundary,
    # samples with zero area, blank exclusions and an unavailable denominator.
    page.evaluate("""() => {
      const row=p.features['POS/1042'];
      p.samples.POS.S01.sample_type="blank";
      row.areas=Object.fromEntries(Object.keys(row.areas).map(s=>[s,s==='S01'?900:0]));
      p.statistics.POS.tests.find(t=>t.key===row.key).valid=false;
      p.features["POS/1079"].areas={};
      p.features["POS/1079"].detection=.25;
      p.features["POS/1116"].areas={};
      p.results={POS:{groups:[
        {name:'Test',data:{1042:[.9,.01,.05,.1,.049],1079:[.3,.002,null]}},
        {name:'Summary',descriptive:true,data:{1042:[.9,.01,.001]}}
      ]}};
      row.effects.Example={source:"workbook",q:.03,qOrder:null};
      return render();
    }""")

    def lookup():
        return {r["id"]: r for r in data("wheel")}

    a = lookup()
    assert a["1042"]["q"] is None and a["1042"]["detected"] is False
    assert a["1042"]["samples"] == 31 and a["1116"]["detected"] is None
    page.fill("#blk-min", "50")
    page.locator("#blk-min").blur()
    assert lookup()["1079"]["detected"] is False
    page.select_option("#blk-source", "Contrast · Test")
    a = lookup()
    assert a["1042"]["significant"] is False and a["1079"]["significant"] is None
    page.select_option("#blk-source", "Order adjusted · Test")
    assert lookup()["1042"]["significant"] is True
    page.select_option("#blk-source", "ASCA+ exploratory · Example")
    assert lookup()["1042"]["change"] is None and "1 significant of 1 tested" in label()
    page.select_option("#blk-source", "Descriptive · Summary")
    assert "158 untested" in label()
    page.select_option("#blk-source", "Detection only")
    assert "158 untested" in label()
    assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shots", type=Path)
    with studio() as tab:
        check(tab, parser.parse_args().shots)
    print("Molecular block checks passed.")
