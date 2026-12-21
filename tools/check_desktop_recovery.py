"""Verify the Qt recovery path in a hidden window with an isolated database.

The test calls Qt's renderer-termination handler. It never kills a process.
It checks the native fallback, explicit restart, the fresh application page
and a close request that must wait for one unfinished write.
"""

import sys
import tempfile
import threading
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
# Run directly from the source tree even when a different release is installed.
sys.path.insert(0, str(ROOT))
from metir.__main__ import (  # noqa: E402
    DEFAULT_COMPOSITING,
    configure_compositing,
    create_window,
)
from metir.server import serve  # noqa: E402


def verify(url):
    """Run isolated lifecycle checks on the real WebEngine event loop."""
    configure_compositing(DEFAULT_COMPOSITING)
    from PySide6.QtCore import QEvent, Qt, QTimer
    from PySide6.QtWebEngineCore import QWebEnginePage
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton

    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    win = create_window(app, url)
    win.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    win.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    win.setWindowFlag(Qt.WindowType.WindowDoesNotAcceptFocus)
    view = win.findChild(QWebEngineView)
    page = view.page()
    stack = win.centralWidget()
    loads = []
    view.loadFinished.connect(loads.append)
    phase = "startup"
    started = perf_counter()
    busy = False
    completed = False

    def require(condition, reason):
        """Stop on the first failure, including when Python assertions are off."""
        if not condition:
            raise RuntimeError(reason)

    def answer(ready):
        """Simulate a lost renderer, then act on the native recovery screen."""
        nonlocal phase, busy, started, completed
        busy = False
        try:
            if phase == "closed":
                require(ready == 2, "Close did not wait for the pending save")
                completed = True
                print("PASS guarded close waited for the pending write", flush=True)
                app.quit()
                return
            if not ready:
                return
            if phase == "startup":
                require(loads == [True], "Unexpected initial page load")
                phase = "panel"
                started = perf_counter()
                # PySide does not register this enum for manual .emit() calls.
                # Exercise the connected method with Qt's real status enum.
                win.display_failure(
                    QWebEnginePage.RenderProcessTerminationStatus.CrashedTerminationStatus,
                    42,
                )
                panel = stack.currentWidget()
                require(panel.objectName() == "recovery", "No native fallback")
                text = panel.findChild(QLabel).text()
                require("Unsaved" in text and "42" in text, "Missing recovery warning")
                print("PASS native warning after synthetic termination", flush=True)
            elif phase == "reloaded":
                require(loads == [True, True], "Restart did not load exactly once")
                require(stack.currentWidget() is view, "Web view did not return")
                require(
                    page.url().toString() == url, "Restart left the local application"
                )
                print(
                    "PASS explicit restart returned to the local pipeline", flush=True
                )
                phase = "closing"
                started = perf_counter()
                # Exercise the native close path. The first call reports that
                # work is pending and the second releases the close request.
                page.runJavaScript(
                    "window.probeSaves=0; window.desktopCloseState=()=>"
                    "(++window.probeSaves===1?'saving':''); true",
                    lambda _: win.close(),
                )
        except Exception as exc:
            print("FAIL", exc, flush=True)
            app.quit()

    def poll():
        """Bound each phase and prove the recovery screen never reloads itself."""
        nonlocal phase, busy, started
        try:
            age = perf_counter() - started
            require(age < 45, f"Timeout in {phase}")
            if phase == "panel" and age >= 0.6:
                require(loads == [True], "Unexpected automatic reload")
                button = stack.currentWidget().findChild(QPushButton)
                require(button.isEnabled(), "Restart unavailable")
                phase = "reloaded"
                started = perf_counter()
                button.click()
                require(not button.isEnabled(), "Repeated restart is not guarded")
            elif phase == "closing" and not win.isVisible():
                require(win.ready, "Bypassed the pending save")
                phase = "closed"
                page.runJavaScript("window.probeSaves", answer)
            elif (
                phase in ("startup", "reloaded")
                and loads
                and not busy
                and stack.currentWidget() is view
            ):
                busy = True
                page.runJavaScript(
                    "!!document.querySelector('#pipeline-title')", answer
                )
        except Exception as exc:
            print("FAIL", exc, flush=True)
            app.quit()

    timer = QTimer()
    timer.timeout.connect(poll)
    win.show()
    timer.start(50)
    app.exec()
    timer.stop()
    win.deleteLater()
    app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return 0 if completed else 1


def main():
    """Keep the live desktop library and other running METIR instances untouched."""
    with (
        tempfile.TemporaryDirectory() as work,
        serve(library_path=Path(work) / "private.sqlite3") as server,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            return verify(f"http://127.0.0.1:{server.server_port}/")
        finally:
            server.shutdown()


if __name__ == "__main__":
    raise SystemExit(main())
