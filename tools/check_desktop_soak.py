"""Exercise a live Qt WebEngine window without activating it or touching user studies.

Use --study with a portable .metir and --metadata with its existing workbook.
The files are read once. All writes go to a disposable database. Logs include
timings and pixel counts only, never raw samples or screenshots.
"""

import argparse
import base64
import csv
import ctypes
import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from time import perf_counter

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
# Run directly from the source tree even when a different release is installed.
sys.path.insert(0, str(ROOT))
from metir.__main__ import (  # noqa: E402
    DEFAULT_COMPOSITING,
    configure_compositing,
    create_window,
)
from metir.server import serve  # noqa: E402


def memory(pid):
    """Return one Windows process's private committed MiB, or None off Windows."""
    if sys.platform != "win32" or not pid:
        return None
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.OpenProcess(0x410, False, int(pid)))
    if not handle:
        return None
    try:
        # PROCESS_MEMORY_COUNTERS_EX has two DWORDs followed by nine SIZE_Ts.
        data = (ctypes.c_size_t * 9)()
        buf = ctypes.create_string_buffer(8 + ctypes.sizeof(data))
        ctypes.c_ulong.from_buffer(buf).value = len(buf)
        if ctypes.windll.psapi.GetProcessMemoryInfo(handle, buf, len(buf)):
            return round(
                ctypes.c_size_t.from_buffer(
                    buf, len(buf) - ctypes.sizeof(ctypes.c_size_t)
                ).value
                / 2**20,
                2,
            )
    finally:
        kernel.CloseHandle(handle)
    return None


# Drive the actual join dialog. After the first settled paint, every reported
# sample must retain the original table and modal, including while idle.
SCRIPT = """
(() => {
  try {
    const state=window.qtProbe;
    if (!state) {
      if (document.querySelector('#pipeline-title')) return 'ready';
      if (document.querySelector('.toast:not([hidden])')) return 'error:Startup notification';
      return 'boot';
    }
    const modal=document.querySelector('#modal'), button=document.querySelector('#join-sheet');
    if (state.error || activeBook.error) throw Error(state.error || activeBook.error);
    if (state.grid && (!state.grid.isConnected || state.grid!==document.querySelector('.sheet-scroll')))
      throw Error('Sample grid replaced');
    if (state.phase==='open' && button && !button.disabled && modal.matches(':modal')) {
      state.phase='settle'; state.mark=performance.now();
    }
    if (state.phase==='settle' && performance.now()-state.mark>=600) {
      state.phase='watch';
      state.observer=new MutationObserver(records=>state.changes+=records.length);
      state.observer.observe(modal,{attributes:true,attributeFilter:['open']});
    }
    if (state.phase==='watch') {
      if (!button || !modal.matches(':modal') || state.changes) throw Error('Dialog disappeared or reopened');
      const rect=button.getBoundingClientRect();
      if (!rect.width || !rect.height) throw Error('Button hidden');
      const elapsed=performance.now()-state.mark;
      if (!state.hold && elapsed>=10000) {
        state.observer.disconnect(); state.phase='apply'; button.click();
      } else {
        return JSON.stringify({cycle:state.cycle, count:state.grid.querySelectorAll('input').length,
          box:[rect.x,rect.y,rect.width,rect.height], viewport:[innerWidth,innerHeight], elapsed});
      }
    }
    if (state.phase==='apply' && !modal.open && !activeBook.pending) {
      state.grid.scrollTop=state.cycle%2 ? 300 : 0;
      state.launch();
    }
    return state.phase;
  } catch(e) {return 'error:'+e.message;}
})()
"""


def setup(book, metadata, hold):
    """Initialize an isolated study and the workbook, once per renderer."""
    payload = json.dumps(base64.b64encode(metadata.read_bytes()).decode())
    return """(() => {
      const state=window.qtProbe={phase:'loading', cycle:0, changes:0, hold:%s};
      const workbook=new File([Uint8Array.from(atob(%s), c=>c.charCodeAt(0))], %s);
      const book=%s;
      state.launch=async ()=>{
        state.phase='open'; state.cycle++;
        try {
          await importMetadata(workbook,'samples');
          // This test rechecks an existing, identical workbook. The default
          // incremental import protects every previously linked injection.
          // Ask for a full preview in the disposable copy. Never authorize a
          // conflicting replacement or bypass the ordinary Apply button.
          const keep=document.querySelector('#keep-linked:checked');
          if (keep && document.querySelector('#err')?.textContent.includes('already linked'))
            keep.click();
        }
        catch(e) {state.error=e.message;}
      };
      (async ()=>{
        const study=await api('library/open',book);
        await resetStudy(study,book,'metadata');
        state.grid=document.querySelector('.sheet-scroll');
        if(!state.grid) throw Error('Missing metadata grid');
        await state.launch();
      })().catch(e=>state.error=e.message);
    })()""" % (json.dumps(hold), payload, json.dumps(metadata.name), json.dumps(book))


def check(args, server, book, output, events):
    """Run the same WebEngine shell and profile as the desktop application."""
    configure_compositing(args.compositing)
    from PySide6.QtCore import QEvent, QObject, QPointF, Qt, QTimer
    from PySide6.QtGui import QImage, QMouseEvent
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    window = create_window(app, f"http://127.0.0.1:{server.server_port}/")
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    window.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus)
    view = window.findChild(QWebEngineView)
    page = view.page()
    initial = setup(book, args.metadata, args.hold)
    started = perf_counter()
    first = last = sent = started
    cycles = 0
    busy = False
    rows = []
    errors = []
    log = csv.writer(output)
    log.writerow(
        [
            "seconds",
            "cycle",
            "cells",
            "qt_js_ms",
            "gap_ms",
            "button_mint_fraction",
            "dialog_mean",
            "renderer_pid",
            "renderer_private_MiB",
            "host_private_MiB",
        ]
    )
    calls = csv.writer(events)
    calls.writerow(["seconds", "phase", "response_ms", "timer_gap_ms", "web_paints"])
    previous_call = started
    capturing = False

    class Paints(QObject):
        """Track asynchronous surface paints separately from forced grabs."""

        count = 0

        def eventFilter(self, obj, event):
            if (
                not capturing
                and event.type() == QEvent.Type.Paint
                and obj is view.focusProxy()
            ):
                self.count += 1
            return False

    paints = Paints(window)
    app.installEventFilter(paints)

    def stop(message=""):
        """Stop on failure and leave the prior, flushed measurements available."""
        if message:
            errors.append(message)
            print("FAIL", message, flush=True)
        timer.stop()
        app.quit()

    def answer(value):
        """Sample Qt's composited pixels independently of DOM visibility checks."""
        nonlocal first, last, busy, cycles, previous_call, capturing
        busy = False
        now = perf_counter()
        try:
            phase = (
                "watch" if isinstance(value, str) and value.startswith("{") else value
            )
            calls.writerow(
                [
                    round(now - started, 3),
                    phase,
                    round(1000 * (now - sent), 3),
                    round(1000 * (sent - previous_call), 3),
                    paints.count,
                ]
            )
            previous_call = sent
            paints.count = 0
            events.flush()
            if value == "ready":
                page.runJavaScript(initial)
                return
            if not isinstance(value, str) or not value:
                return
            if value.startswith("error:"):
                return stop(value)
            if not value.startswith("{"):
                return
            state = json.loads(value)
            cycle = state["cycle"]
            x, y, w, h = state["box"]
            vw, vh = state["viewport"]
            capturing = True
            image = view.grab().toImage().convertToFormat(QImage.Format.Format_RGBA8888)
            capturing = False
            a = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(
                image.height(), image.width(), 4
            )
            sx, sy = image.width() / vw, image.height() / vh
            patch = a[
                int(y * sy) : int((y + h) * sy), int(x * sx) : int((x + w) * sx), :3
            ]
            if not patch.size:
                return stop("Confirmation control outside the painted frame")
            mint = float(
                (
                    (patch[:, :, 0] < 135)
                    & (patch[:, :, 1] > 165)
                    & (patch[:, :, 2] > 135)
                ).mean()
            )
            region = a[
                image.height() // 3 : 2 * image.height() // 3,
                image.width() // 3 : 2 * image.width() // 3,
                :3,
            ]
            pid = page.renderProcessPid()
            if not rows:
                first = last = now
            row = (
                round(now - first, 3),
                cycle,
                state["count"],
                round(1000 * (now - sent), 2),
                round(1000 * (now - last), 2),
                round(mint, 4),
                round(float(region.mean()), 3),
                pid,
                memory(pid),
                memory(os.getpid()),
            )
            last = now
            rows.append(row)
            log.writerow(row)
            output.flush()
            if cycles != cycle:
                print("sample", row, flush=True)
                cycles = cycle
            if not state["count"]:
                return stop("Lost sample grid")
            if mint < 0.30:
                # Preserve the failure status but continue sampling, so a single
                # missed paint can be distinguished from a permanently blank panel.
                errors.append("Missing control pixels")
                print("FAIL missing confirmation pixels", row, flush=True)
            if rows[0][7] != pid:
                return stop("Unexpected renderer replacement")
            if now - first >= args.seconds:
                return stop()
            # Inject a local hover event, never move the user's OS cursor.
            # Alternate idle periods with deliberate hover changes to separate
            # continuous redraws from expected reactions to pointer events.
            if state["elapsed"] % 10000 > 5000:
                return
            point = QPointF(x + w * (0.1 if len(rows) % 2 else 0.9), y + h / 2)
            event = QMouseEvent(
                QEvent.Type.MouseMove,
                point,
                point,
                Qt.MouseButton.NoButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
            app.sendEvent(view.focusProxy() or view, event)
        except Exception as exc:
            stop(str(exc))

    def sample():
        """Allow only one outstanding RPC and fail a stalled render process."""
        nonlocal busy, sent
        now = perf_counter()
        if now - last > 30:
            return stop("No eligible frames for 30 seconds")
        if not busy:
            busy = True
            sent = now
            page.runJavaScript(SCRIPT, answer)

    page.renderProcessTerminated.connect(
        lambda status, code: stop(f"{status.name} ({code})")
    )
    timer = QTimer()
    timer.timeout.connect(sample)
    window.show()
    timer.start(args.interval_ms)
    app.exec()
    app.removeEventFilter(paints)
    window.hide()
    window.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    if errors or not rows or rows[-1][0] < args.seconds:
        print(
            "FAIL",
            len(errors),
            "errors in",
            len(rows),
            "frames",
            cycles,
            "cycles",
            flush=True,
        )
        return 1
    print(
        "PASS",
        len(rows),
        "frames",
        cycles,
        "cycles",
        rows[-1][0],
        "seconds",
        flush=True,
    )
    return 0


def main():
    """Copy the selected snapshot into a throwaway library before starting Qt."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", required=True, type=Path)
    parser.add_argument("--metadata", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--seconds", type=int, default=600)
    parser.add_argument("--interval-ms", type=int, default=200)
    parser.add_argument(
        "--hold", action="store_true", help="Leave one join dialog open throughout."
    )
    parser.add_argument(
        "--compositing", choices=["auto", "software"], default=DEFAULT_COMPOSITING
    )
    args = parser.parse_args()
    if args.seconds <= 0 or args.interval_ms < 16:
        parser.error(
            "Choose a positive duration and a sampling interval of at least 16 ms."
        )
    args.output.parent.mkdir(exist_ok=True, parents=True)
    study = json.loads(args.study.read_text(encoding="utf-8-sig"))
    changes = {
        key: json.dumps(value, separators=(",", ":"))
        for key, value in study.items()
        if key != "features"
    }
    rows = list(study["features"].items())
    for i in range(0, len(rows), 64):
        changes[f"features/{i}"] = json.dumps(
            dict(rows[i : i + 64]), separators=(",", ":")
        )
    with (
        tempfile.TemporaryDirectory() as work,
        serve(library_path=Path(work) / "private.sqlite3") as server,
    ):
        book = server.library.request(
            "save",
            dict(
                id=None,
                revision=0,
                title="Display test",
                label="Private copy",
                changes=changes,
            ),
        )
        del study, changes, rows
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with (
                args.output.open("x", encoding="utf-8", newline="") as output,
                args.output.with_suffix(".events.csv").open(
                    "x", encoding="utf-8", newline=""
                ) as events,
            ):
                return check(args, server, book, output, events)
        finally:
            server.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
