"""Record the README walkthroughs with the actual UI and synthetic inputs.

Run python tools/record_tutorials.py after installing the browser test dependencies
and Pillow. The isolated test server never opens the user's study library.
"""

from argparse import ArgumentParser
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from check_pipeline import studio
from metir import io

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "tutorials"
# The offline manual only reads images that ship with the application.
STATIC = ROOT / "metir" / "static"
WIDTH, HEIGHT, HEADER = 1120, 690, 86
HOLD = 3150
NAVY, WHITE, MINT, HONEY = "#101E2E", "#F5F9FC", "#5AE1CD", "#FFC96D"
EXAMPLE = ROOT / "examples" / "areas.csv"
# These four simulated fragments are a UI fixture, not a reference spectrum.
CAFFEINE = 195.087652
PEAKS = [[76.1, 3], [118.064, 13], [146.06, 9], [181.02, 6]]


def synthetic_study():
    """Give the leading caffeine ion local fragments and matching reference RT."""
    study = io.project("Practice study")
    reference = (
        "Name: Synthetic caffeine\nChebi_ID: 27732\n"
        f"PrecursorMZ: {CAFFEINE}\nPrecursor_type: [M+H]+\n"
        "Ion_mode: Positive\nSpectrumType: experimental\nNum Peaks: 4\n"
        + "".join(f"{mz} {intensity}\n" for mz, intensity in PEAKS)
    )
    study.update(
        demo=True,
        matchSettings={
            "POS": dict(autoDownload=False, method="LC1", adducts=["[M+H]+"])
        },
        matchFiles={
            "POS": dict(
                msp=dict(name="reference.msp", text=reference),
                standards=dict(
                    name="standards.csv",
                    text="chebi_id,rt_min,authentic,method\n27732,4.2,yes,LC1\n",
                ),
            )
        },
    )
    for key, mz, rt in (
        ("101", CAFFEINE, 4.2),
        ("102", 166.08626, 5.58),
        ("103", 182.08117, 3.8),
    ):
        ion = io.feature(study, "POS", key)
        ion.update(mz=mz, rt=rt, aligned=True)
        if key == "101":
            ion["fragment"] = dict(precursor=mz, peaks=PEAKS)
    return study


def odds_study():
    """Three spectra. Two have a synthetic reference and kynurenine has none.

    The study references keep the recording independent of downloaded libraries.
    """
    study = io.project("Practice odds")
    ions = (
        ("201", CAFFEINE, 4.2, 27732, [[42.034, 8], [69.045, 12], [83.06, 9], [110.071, 25], [138.066, 100]]),
        ("202", 166.08626, 5.6, 17295, [[79.054, 6], [91.054, 5], [93.07, 7], [103.054, 22], [120.081, 100]]),
        ("203", 209.0921, 3.8, None, [[94.065, 60], [118.065, 20], [120.044, 30], [146.06, 70], [192.066, 100]]),
    )  # fmt: skip
    reference = ""
    for key, mz, rt, chebi, peaks in ions:
        ion = io.feature(study, "POS", key)
        ion.update(mz=mz, rt=rt, aligned=True)
        ion["fragment"] = dict(precursor=mz, adduct="", charge=1, peaks=peaks)
        if chebi:
            reference += (
                f"Name: Synthetic {chebi}\nChebi_ID: {chebi}\nPrecursorMZ: {mz}\n"
                "Precursor_type: [M+H]+\nIon_mode: Positive\n"
                f"SpectrumType: experimental\nNum Peaks: {len(peaks)}\n"
                + "".join(f"{mass} {height}\n" for mass, height in peaks)
                + "\n"
            )
    study.update(
        demo=True,
        matchSettings={"POS": dict(autoDownload=False, adducts=["[M+H]+"])},
        matchFiles={"POS": dict(msp=dict(name="reference.msp", text=reference))},
    )
    return study


def font(size, bold=False):
    """Choose a consistent sans-serif face on Windows, Linux or macOS."""
    for face in (
        "segoeuib.ttf" if bold else "segoeui.ttf",
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
        "Arial Bold.ttf" if bold else "Arial.ttf",
    ):
        try:
            return ImageFont.truetype(face, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


@dataclass
class Frame:
    """One completed action and the bounds of its control on the live page."""

    image: Image.Image
    box: dict
    caption: str


class Tour:
    """Capture only complete views, with a pointer placed on the real control."""

    def __init__(self, page, title, name, folder=OUT):
        self.page, self.title, self.name, self.folder = page, title, name, folder
        self.frames = []

    def step(self, selector, caption, center=False):
        """Reveal a control in the same viewport a desktop user would see."""
        target = self.page.locator(selector).first
        target.wait_for()
        if center:
            target.evaluate(
                "el => el.scrollIntoView({block:'center', behavior:'instant'})"
            )
        else:
            target.scroll_into_view_if_needed()
        self.page.mouse.move(1, 1)
        # A previous action's temporary success message can hide the next
        # control. Let it expire naturally before taking the next frame.
        self.page.locator(".toast").wait_for(state="hidden", timeout=6000)
        box = target.bounding_box()
        assert box and 0 <= box["y"] < HEIGHT and 0 <= box["x"] < WIDTH, (selector, box)
        screen = Image.open(
            BytesIO(self.page.screenshot(animations="disabled"))
        ).convert("RGB")
        self.frames.append(Frame(screen, box, caption))

    def export(self, previews):
        """Draw captions above the app, pulse the selected control, then hold."""
        stages, timing = [], []
        count = len(self.frames)
        for i, frame in enumerate(self.frames, start=1):
            scene = Image.new("RGB", (WIDTH, HEIGHT + HEADER), NAVY)
            scene.paste(frame.image, (0, HEADER))
            pen = ImageDraw.Draw(scene)
            pen.text((24, 12), self.title.upper(), font=font(15, True), fill=MINT)
            pen.text(
                (WIDTH - 24, 12),
                f"SYNTHETIC EXAMPLE     /     {i:02}   OF   {count:02}",
                anchor="ra",
                font=font(15, True),
                fill=MINT,
            )
            headline = font(24, True)
            assert pen.textlength(frame.caption, font=headline) < WIDTH - 48
            pen.text((24, 35), frame.caption, font=headline, fill=WHITE)
            for k in range(count):
                pen.rectangle(
                    (
                        k * WIDTH // count,
                        HEADER - 4,
                        (k + 1) * WIDTH // count - 4,
                        HEADER - 1,
                    ),
                    fill=MINT if k < i else "#304557",
                )
            b = frame.box
            x, y = round(b["x"]), HEADER + round(b["y"])
            w, h = round(b["width"]), round(b["height"])
            pen.rounded_rectangle(
                (x - 4, y - 4, x + w + 3, y + h + 3), radius=10, width=3, outline=HONEY
            )
            if previews:
                previews.mkdir(parents=True, exist_ok=True)
                scene.save(previews / f"{self.name}-{i}.png")
            # Animate the click cue with the same palette as the rest of the
            # slide so only the pixels near the pointer need to be updated.
            pal = scene.quantize(colors=248, method=Image.Quantize.MEDIANCUT)
            cx, cy = min(x + w, WIDTH - 22), min(y + h, HEIGHT + HEADER - 21)
            for size, delay in ((6, 90), (12, 90), (18, 100), (7, HOLD)):
                stage = pal.copy()
                pen = ImageDraw.Draw(stage)
                pen.ellipse(
                    (cx - size, cy - size, cx + size, cy + size), outline=HONEY, width=2
                )
                pen.ellipse(
                    (cx - 5, cy - 5, cx + 5, cy + 5), fill=HONEY, outline=NAVY, width=2
                )
                stages.append(stage)
                timing.append(delay)
        self.folder.mkdir(exist_ok=True)
        filename = self.folder / f"{self.name}.gif"
        stages[0].save(
            filename,
            save_all=True,
            append_images=stages[1:],
            duration=timing,
            loop=0,
            disposal=1,
            optimize=True,
        )
        with Image.open(filename) as saved:
            assert saved.n_frames == len(stages)
        print(filename.name, filename.stat().st_size, "bytes")


def processing(page):
    """Use only the six-row area table shipped with METIR."""
    tour = Tour(page, "Processing + PCA", "process-pca")
    tour.step(
        '[data-act="pipeline-table"]',
        "Import the example area table from examples/areas.csv.",
    )
    with page.expect_file_chooser() as picker:
        page.click('[data-act="pipeline-table"]')
    picker.value.set_files(EXAMPLE)
    page.wait_for_selector(".sheet-scroll input")
    assert page.evaluate("aligned().length") == 6
    tour.step(
        'nav [data-act="go-processing"]',
        "Check the eight sample rows in Metadata, then open Processing.",
    )
    page.click('nav [data-act="go-processing"]')
    tour.step(
        "#proc-run",
        "Choose Process + PCA to check the features and fit the sample model.",
    )
    page.click("#proc-run")
    page.wait_for_selector("#proc-panel")
    tour.step(
        "#proc-pca-status", "Check the PCA status and the number of retained features."
    )
    tour.step('nav [data-act="go-pca"]', "Open Study PCA to inspect the sample scores.")
    page.click('nav [data-act="go-pca"]')
    page.wait_for_selector("#pca-model")
    tour.step(
        "#pca-model",
        "Select a fit and look for unusual samples before comparing groups.",
    )
    return tour


def matching(page):
    """Run local scoring and inspect an exact automated annotation."""
    page.evaluate("d => resetStudy(d,null,'search')", synthetic_study())
    tour = Tour(page, "Auto-match", "auto-match")
    tour.step(
        '[data-act="match-settings"]:visible',
        "Open Search → Settings. This example includes spectra and a standard.",
    )
    page.locator('[data-act="match-settings"]:visible').first.click()
    page.select_option("#am-opt-workflow", "tiers")
    tour.step(
        "#am-opt-workflow",
        "Choose Evidence tiers to prioritize measured fragment matches.",
    )
    page.check("#am-policy-strong")
    tour.step(
        "label:has(#am-policy-strong)",
        "Keep Strong only, then save the settings.",
        center=True,
    )
    page.click("#am-config button[type=submit]")
    tour.step(
        '[data-act="match-run"]:visible', "Run Auto-match for the current polarity."
    )
    page.locator('[data-act="match-run"]:visible').first.click()
    page.wait_for_function("() => !pendingJob && p.matching?.POS?.matched")
    assert page.evaluate("p.features['POS/101'].reference.method === 'auto'")
    tour.step("#am-strong", "Filter to Strong only. A mass match alone cannot qualify.")
    page.click("#am-strong")
    page.wait_for_selector("#am-draw:visible")
    tour.step(
        "#am-alt",
        "Review the leading structure and check for other candidates.",
        center=True,
    )
    tour.step(
        '[data-explain="ms2"]',
        "Select the question mark beside MS² to inspect fragment support.",
        center=True,
    )
    page.click('[data-explain="ms2"]')
    tour.step(
        "#help-reading .help-field",
        "Read the score explanation and verify the evidence before reporting.",
        center=True,
    )
    return tour


def odds(page):
    """Show a pin, a pin with an open isomer and an ion that stays unpinned."""
    page.evaluate("d => resetStudy(d,null,'search')", odds_study())
    tour = Tour(page, "Open-world odds", "guide-odds", STATIC)
    settings = page.locator('[data-act="match-settings"]:visible').first
    settings.click()
    page.wait_for_selector("#am-config")
    page.select_option("#am-opt-workflow", "odds")
    tour.step(
        "#am-opt-workflow",
        "In Search → Settings, choose Open-world odds.",
    )
    tour.step(
        "#am-opt-minConfidence",
        "Names are pinned from 85% confidence. Save the settings.",
        center=True,
    )
    page.click("#am-config button[type=submit]")
    page.wait_for_selector("#am-config", state="hidden")
    tour.step('[data-act="match-run"]:visible', "Run Auto-match.")
    page.locator('[data-act="match-run"]:visible').first.click()
    page.wait_for_function("() => !pendingJob && p.matching?.POS?.matched")
    page.select_option("#am-filter", "All ions")

    def read(key):
        page.locator(f'[data-am-key="POS/{key}"]').first.click()
        page.wait_for_selector("#am-detail .am-verdict")
        return page.evaluate(
            "k => p.matching.POS.rows.find(r => r.key === k && r.rank === 1)",
            f"POS/{key}",
        )

    row = read("201")
    assert row["eligible"] and row["odds"]["confidence"] > 0.9, row
    tour.step(
        "#am-detail .am-verdict",
        "Caffeine fits its reference spectrum. It is pinned.",
        center=True,
    )
    tour.step(
        "#am-odds-note",
        "Read what the odds rest on. “None of these” always keeps a share.",
        center=True,
    )
    row = read("202")
    assert row["pinLabel"]["name"].endswith("(isomer not resolved)"), row
    tour.step(
        "#am-detail .am-verdict",
        "Phenylalanine is pinned, but its L or D form stays open.",
        center=True,
    )
    row = read("203")
    assert not row["eligible"] and row["odds"]["confidence"] < 0.5, row
    tour.step(
        "#am-detail .am-verdict",
        "This ion has no reference. The confidence is low, so nothing is pinned.",
        center=True,
    )
    return tour


def main():
    """Build the animations and fail if the recorded app raises an error."""
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--previews", type=Path)
    parser.add_argument("--only", choices=("processing", "matching", "odds"))
    args = parser.parse_args()
    with studio() as page:
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_viewport_size(dict(width=WIDTH, height=HEIGHT))
        page.wait_for_selector("#pipeline-title")
        for run in (processing, matching, odds):
            if args.only and run.__name__ != args.only:
                continue
            run(page).export(args.previews)
            assert not errors, errors


if __name__ == "__main__":
    main()
