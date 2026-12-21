"""Check the in-page drop-down lists that replace native <select> popups.

The desktop shell drew native select popups inside a large white window on
Windows with fractional display scaling. picker.js draws the list in the page.
This check confirms, in a local browser:

  * pressing a select opens the in-page list and suppresses the native popup,
  * picking an entry sets the value and fires one input and one change event,
  * disabled and hidden options are skipped, optgroups are labelled,
  * the keyboard opens, moves through and picks from the list, Escape closes,
  * a select inside a modal dialog shows its list above the dialog,
  * a real application select (any visible one) still works end to end.

    python tools/check_picker.py [--shots DIR]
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

# Test fixture: a plain select and one inside a modal dialog, each counting events.
FIXTURE = """() => {
  window.events = [];
  const html = `
    <select id="t-plain">
      <option value="a">Alpha</option>
      <option value="b" disabled>Beta (disabled)</option>
      <option value="h" hidden>Hidden</option>
      <optgroup label="Group"><option value="c">Gamma</option><option value="d">Delta</option></optgroup>
    </select>`;
  const host = document.createElement('div');
  host.style.cssText = 'position:fixed;left:40px;top:120px;z-index:5';
  host.innerHTML = html;
  document.body.appendChild(host);
  const dlg = document.createElement('dialog');
  dlg.id = 't-dialog';
  dlg.innerHTML = '<select id="t-modal"><option>One</option><option>Two</option><option>Three</option></select>';
  document.body.appendChild(dlg);
  for (const id of ['t-plain', 't-modal']) {
    const s = document.getElementById(id);
    s.addEventListener('input', () => events.push(id + ':input:' + s.value));
    s.addEventListener('change', () => events.push(id + ':change:' + s.value));
  }
}"""


def labels(page):
    """Text of every entry in the open list."""
    return page.evaluate("[...document.querySelectorAll('.picker-menu .picker-item')].map(e => e.textContent)")


def check(page, shots):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(30000)
    page.wait_for_function("() => typeof p !== 'undefined' && !!p && !!window.metirPicker")
    page.evaluate(FIXTURE)

    # 1. Mouse press opens the in-page list; the native default is prevented.
    prevented = page.evaluate(
        """() => { const s = document.getElementById('t-plain');
          const ev = new MouseEvent('mousedown', {bubbles: true, cancelable: true, button: 0});
          s.dispatchEvent(ev); return ev.defaultPrevented; }"""
    )
    assert prevented, "native popup was not suppressed"
    assert page.locator(".picker-menu").is_visible()
    assert labels(page) == ["Alpha", "Beta (disabled)", "Gamma", "Delta"], labels(page)
    assert page.locator(".picker-group").inner_text().strip().lower() == "group"
    page.evaluate("metirPicker.close()")

    # 2. Real click, then click an entry: value set, one input + one change.
    page.click("#t-plain")
    page.locator(".picker-item", has_text="Gamma").click()
    assert page.locator(".picker-menu").count() == 0
    assert page.evaluate("document.getElementById('t-plain').value") == "c"
    assert page.evaluate("events") == ["t-plain:input:c", "t-plain:change:c"], page.evaluate("events")

    # Clicking a disabled entry changes nothing and keeps the list open.
    page.click("#t-plain")
    page.locator(".picker-item", has_text="Beta").click()
    assert page.evaluate("document.getElementById('t-plain').value") == "c"
    assert page.locator(".picker-menu").is_visible()
    # Clicking outside closes without a change.
    page.mouse.click(900, 700)
    assert page.locator(".picker-menu").count() == 0
    assert len(page.evaluate("events")) == 2

    # 3. Keyboard: Space opens, arrows skip the disabled entry, Enter picks.
    page.focus("#t-plain")
    page.keyboard.press("Space")
    assert page.locator(".picker-menu").is_visible()
    assert page.locator(".picker-item.active").inner_text() == "Gamma"
    page.keyboard.press("Home")
    page.keyboard.press("ArrowDown")
    assert page.locator(".picker-item.active").inner_text() == "Gamma"
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    assert page.evaluate("document.getElementById('t-plain').value") == "d"
    # Escape closes without changing and focus returns to the select.
    page.keyboard.press("Alt+ArrowDown")
    page.keyboard.press("Home")
    page.keyboard.press("Escape")
    assert page.locator(".picker-menu").count() == 0
    assert page.evaluate("document.getElementById('t-plain').value") == "d"
    assert page.evaluate("document.activeElement.id") == "t-plain"

    # 4. Inside a modal dialog the list is in the top layer and clickable.
    page.evaluate("document.getElementById('t-dialog').showModal()")
    page.click("#t-modal")
    if shots:
        page.screenshot(path=str(shots / "picker-dialog.png"))
    page.locator(".picker-item", has_text="Three").click()
    assert page.evaluate("document.getElementById('t-modal').value") == "Three"
    page.evaluate("document.getElementById('t-dialog').close()")
    page.evaluate("document.getElementById('t-plain').parentElement.remove()")

    # 5. A real application select: visit pages until one shows a select.
    find = """() => { const s = [...document.querySelectorAll('select')].find(s =>
            !s.id.startsWith('t-') && !s.multiple && s.offsetParent && s.options.length > 1);
          return !!s; }"""
    for page_act in page.evaluate("[...document.querySelectorAll('nav [data-act^=\"go-\"]')].map(b => b.dataset.act)"):
        if page.evaluate(find):
            break
        page.evaluate("(a) => document.querySelector(`nav [data-act=\"${a}\"]`).click()", page_act)
        page.wait_for_timeout(400)
    real = page.evaluate(
        """() => { const s = [...document.querySelectorAll('select')].find(s =>
            !s.id.startsWith('t-') && !s.multiple && s.offsetParent && s.options.length > 1);
          if (!s) return null; s.id ||= 'real-select'; return [s.id, s.selectedIndex, s.options.length]; }"""
    )
    if real:
        sid, index, count = real
        page.click(f"#{sid}")
        assert page.locator(".picker-menu").is_visible()
        if shots:
            page.screenshot(path=str(shots / "picker-real.png"))
        target = (index + 1) % count
        page.locator(".picker-menu .picker-item").nth(target).click()
        print("Real select", sid, "->", page.evaluate(f"document.getElementById('{sid}')?.value ?? '(re-rendered)'"))
    else:
        print("No visible application select on the start page; skipped step 5")

    assert not errors, errors
    print("[OK] In-page select lists: mouse, keyboard, disabled/hidden/optgroup, modal dialog")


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
