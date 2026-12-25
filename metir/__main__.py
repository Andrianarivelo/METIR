"""Desktop entry point with a local WebEngine view or browser fallback."""

import argparse
import os
import re
import sys
import tempfile
import threading
import webbrowser
from pathlib import Path

# Work around flashes of the underlying sheet on Windows. Change only how
# WebEngine combines layers, keeping GPU canvas and raster support available.
DEFAULT_COMPOSITING = "software" if sys.platform == "win32" else "auto"


def configure_compositing(mode):
    """Choose the compositor before WebEngine starts, preserving existing flags."""
    if mode != "software":
        return
    key = "QTWEBENGINE_CHROMIUM_FLAGS"
    flags = os.environ.get(key, "")
    if not {"--disable-gpu-compositing", "--disable-gpu"}.intersection(flags.split()):
        os.environ[key] = (flags + " --disable-gpu-compositing").strip()


def _file_filter(accepted):
    """Translate a WebEngine accept list to native extension and MIME filters."""
    from PySide6.QtCore import QMimeDatabase

    patterns = []
    for kind in accepted:
        if re.fullmatch(r"\*?\.[\w.-]+", kind):
            patterns.append("*" + kind.lstrip("*"))
        elif "/" in kind:
            patterns.extend(QMimeDatabase().mimeTypeForName(kind).globPatterns())
    supported = " ".join(dict.fromkeys(patterns))
    return (f"Supported files ({supported});;" if supported else "") + "All files (*)"


def _choose_files(win, files, mode, old_files, accepted):
    """Share the last folder across native study, import and export dialogs."""
    from PySide6.QtWebEngineCore import QWebEnginePage
    from PySide6.QtWidgets import QFileDialog

    selection = QWebEnginePage.FileSelectionMode
    folder = files.start_folder()
    filters = _file_filter(accepted)
    if mode == selection.FileSelectUploadFolder:
        directory = QFileDialog.getExistingDirectory(win, "Choose folder", folder)
        if directory:
            files.remember_folder(Path(directory))
        return [directory] if directory else []
    if mode == selection.FileSelectOpenMultiple:
        chosen, _ = QFileDialog.getOpenFileNames(win, "Import files", folder, filters)
    else:
        if mode == selection.FileSelectSave:
            name = Path(old_files[0]).name if old_files else ""
            path, _ = QFileDialog.getSaveFileName(
                win, "Save file", str(Path(folder) / name), filters
            )
        else:
            path, _ = QFileDialog.getOpenFileName(win, "Import file", folder, filters)
        chosen = [path] if path else []
    if chosen:
        files.remember_folder(Path(chosen[0]).parent)
    return chosen


def native_bridge(win, view, files):
    """Let the local server show native Open and Save dialogs for study files.

    The server answers each request on its own thread, while Qt dialogs must
    run on the GUI thread. A queued signal carries the request across and a
    threading.Event returns the chosen path. The page never supplies a path.
    """
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QFileDialog

    kinds = "METIR study (*.metir *.json)"

    class Bridge(QObject):
        asked = Signal(str, str, object)
        zoomed = Signal(float)

        def __init__(self):
            super().__init__(win)
            self.asked.connect(self.show)
            self.zoomed.connect(view.setZoomFactor)

        def show(self, kind, suggested, holder):
            """GUI thread: run the dialog and hand the answer back."""
            try:
                win.raise_()
                if kind == "open":
                    path, _ = QFileDialog.getOpenFileName(
                        win, "Open study", files.start_folder(), kinds
                    )
                else:
                    path, _ = QFileDialog.getSaveFileName(
                        win,
                        "Save study as",
                        str(Path(files.start_folder()) / suggested),
                        kinds,
                    )
                holder["answer"] = path or None
            finally:
                holder["event"].set()

        def ask(self, kind, suggested=""):
            """Server thread: request a dialog and wait for the person."""
            holder = dict(event=threading.Event(), answer=None)
            self.asked.emit(kind, suggested, holder)
            holder["event"].wait()
            return holder["answer"]

        def open_path(self):
            return self.ask("open")

        def save_path(self, suggested):
            return self.ask("save", suggested)

        def zoom(self, factor):
            self.zoomed.emit(float(factor))

    bridge = Bridge()
    files.bridge = bridge
    zoom = files.preferences().get("zoom")
    if zoom:
        view.setZoomFactor(float(zoom))
    return bridge


def create_window(app, url, files=None):
    """Create the desktop shell without changing visibility or starting a loop."""
    from PySide6.QtCore import QTimer, QUrl
    from PySide6.QtGui import QColor, QDesktopServices, QIcon
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWidgets import (
        QFileDialog,
        QLabel,
        QMainWindow,
        QMessageBox,
        QPushButton,
        QStackedWidget,
        QVBoxLayout,
        QWidget,
    )

    from .server import STATIC

    app.setApplicationName("METIR")
    app.setWindowIcon(QIcon(str(STATIC / "mark.svg")))

    class StudioWindow(QMainWindow):
        """Commit a focused cell or note before stopping the local server."""

        closing = False
        ready = False

        def closeEvent(self, event):
            if self.ready or stack.currentWidget() is recovery:
                event.accept()
                return
            event.ignore()
            if not self.closing:
                self.closing = True
                self.check_save()

        def check_save(self):
            """Use a short poll so the GUI remains responsive during disk writes."""
            if not self.closing:
                return
            view.page().runJavaScript(
                "typeof desktopCloseState === 'function' ? desktopCloseState() : ''",
                self.on_save,
            )

        def on_save(self, state):
            if not self.closing:
                return
            if state == "saving":
                QTimer.singleShot(100, self.check_save)
                return
            if state:
                answer = QMessageBox.question(
                    self,
                    "Close METIR?",
                    state + "\nClose anyway?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if answer != QMessageBox.Yes:
                    self.closing = False
                    return
            self.ready = True
            QTimer.singleShot(0, self.close)

        def display_failure(self, status, code):
            """Report renderer termination without claiming pending edits were saved."""
            if self.ready:
                return
            self.closing = False
            message.setText(
                "The METIR display stopped. Restart it, then use Projects to open "
                "your last saved revision. Unsaved changes may have been lost.\n\n"
                f"{status.name} (code {code})"
            )
            stack.setCurrentWidget(recovery)
            restart.setEnabled(True)

    class StudioPage(QWebEnginePage):
        """Route HTML file inputs through the same desktop folder preference."""

        def chooseFiles(self, mode, old_files, accepted):
            if files is None:
                return super().chooseFiles(mode, old_files, accepted)
            return _choose_files(win, files, mode, old_files, accepted)

    win = StudioWindow()
    win.setWindowTitle("METIR Studio")
    win.resize(1480, 930)
    win.setMinimumSize(980, 670)
    # Construct the stack first so Qt releases the page before its profile.
    stack = QStackedWidget(win)
    view = QWebEngineView(stack)
    profile = QWebEngineProfile(win)
    view.setPage(StudioPage(profile, view))
    # Match the page background while the first HTML frame is loading.
    view.page().setBackgroundColor(QColor("#0b1019"))

    # A terminated renderer cannot paint an error message or answer JavaScript.
    # Keep recovery native and require a deliberate restart. Repeated failures
    # must never cause a reload loop or silently retry an analysis.
    stack.addWidget(view)
    recovery = QWidget()
    recovery.setObjectName("recovery")
    recovery.setStyleSheet(
        "#recovery {background:#0b1019;} QLabel {color:#dae5f4; font-size:15px;}"
        "QPushButton {background:#54dfc2; color:#10222c; padding:10px 24px;"
        "border-radius:6px; font-size:14px;}"
    )
    layout = QVBoxLayout(recovery)
    layout.setContentsMargins(60, 60, 60, 60)
    layout.addStretch()
    message = QLabel()
    message.setWordWrap(True)
    layout.addWidget(message)
    restart = QPushButton("Restart the display")
    restart.setMaximumWidth(240)
    layout.addWidget(restart)
    layout.addStretch()
    stack.addWidget(recovery)
    win.setCentralWidget(stack)

    def retry():
        """Reload only the original local application after a user request."""
        restart.setEnabled(False)
        message.setText("Restarting the METIR display…")
        view.load(QUrl(url))

    def loaded(ok):
        """Keep a failed restart actionable even when the local server is down."""
        if stack.currentWidget() is not recovery or restart.isEnabled():
            return
        if ok:
            stack.setCurrentWidget(view)
        else:
            message.setText(
                "The local application could not be loaded. Try again or reopen METIR."
            )
            restart.setEnabled(True)

    view.page().renderProcessTerminated.connect(win.display_failure)
    view.loadFinished.connect(loaded)
    restart.clicked.connect(retry)

    def external(request):
        # Database links open in the operating system browser, away from project data.
        target = request.requestedUrl()
        if request.isUserInitiated() and target.scheme() == "https":
            QDesktopServices.openUrl(target)

    view.page().newWindowRequested.connect(external)

    # View > Full screen asks the page for full screen. Show the window full
    # screen natively and restore it when the page leaves full screen.
    from PySide6.QtCore import Qt
    from PySide6.QtWebEngineCore import QWebEngineSettings

    view.settings().setAttribute(QWebEngineSettings.FullScreenSupportEnabled, True)

    def full_screen(request):
        request.accept()
        if request.toggleOn():
            win.previous_state = win.windowState()  # e.g. maximized
            win.showFullScreen()
        else:
            win.setWindowState(getattr(win, "previous_state", Qt.WindowNoState))

    view.page().fullScreenRequested.connect(full_screen)

    def download(item):
        """Use a safe basename and start exports in the last chosen folder."""
        name = Path(item.downloadFileName()).name
        start = str(Path(files.start_folder()) / name) if files else name
        filename, _ = QFileDialog.getSaveFileName(win, "Save export", start)
        if filename:
            if files:
                files.remember_folder(Path(filename).parent)
            item.setDownloadDirectory(str(Path(filename).parent))
            item.setDownloadFileName(Path(filename).name)
            item.accept()
        else:
            item.cancel()

    profile.downloadRequested.connect(download)
    if files is not None:
        win.bridge = native_bridge(win, view, files)
    view.load(QUrl(url))
    return win


def desktop(url, compositing=DEFAULT_COMPOSITING, *, smoke_test=False, files=None):
    """Start the application after choosing the WebEngine compositor."""
    configure_compositing(compositing)
    # QtWebEngineWidgets must be imported before QApplication is initialized.
    from PySide6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
    from PySide6.QtWidgets import QApplication

    app = QApplication([])
    win = create_window(app, url, files)
    win.show()
    if smoke_test:
        from PySide6.QtCore import QTimer

        view = win.findChild(QWebEngineView)
        # Exercise the actual WebEngine renderer and loopback API together.
        # Only click once per step. Wait for the asynchronously drawn result
        # before navigating away, so a failed scan cannot pass unnoticed.
        steps = iter(
            [
                """document.querySelector('nav [data-act="go-search"]')""",
                'document.querySelector("#ref-run")',
                """document.querySelector("#ref-detail")?.textContent.includes("L-tryptophan")
               && document.querySelector('nav [data-act="go-insights"]')""",
                'document.querySelector("#ins-run")',
                """document.querySelector("#ins-plot svg") && p.insights.POS.rows.length === 158
                && document.querySelector('nav [data-act="go-blocks"]')""",
                """document.querySelector("#blk-wheel svg") && document.querySelector("#blk-summary svg")
                && document.querySelector('[data-blktab="Inside a block"]')""",
                'document.querySelector("#blk-pca svg") && document.querySelector("#blk-rank svg") && document.querySelector("#blk-boxes svg") && document.querySelector(\'nav [data-act="go-pathways"]\')',
                'document.querySelector("#pw-run")',
                """document.querySelector("#pw-main svg") && document.querySelector("#pw-strip svg") && p.pathways.POS.eligible === 5
                && document.querySelector('nav [data-act="go-dual"]')""",
                'document.querySelector("#du-run")',
                """document.querySelector("#du-report") && document.querySelector("#du-table")?.textContent.includes("Cholic acid")
                && document.querySelector('[data-du-tab="panels"]')""",
                'document.querySelector("#du-out svg.plot-export") && document.querySelector("#du-table")?.textContent.includes("Bile acid pool")',
            ]
        )
        current = next(steps)

        def inspect():
            action = "if (el.click) el.click();"
            view.page().runJavaScript(
                f"(() => {{ const el = {current}; if (!el) return false; {action} return true; }})()",
                advance,
            )

        def advance(ok):
            nonlocal current
            if ok:
                current = next(steps, None)
                if current is None:
                    print(
                        "[OK] Desktop: offline lookup, 158-feature Insights, molecular blocks, PCA, area plots, pathways and RPOS/RNEG comparison",
                        flush=True,
                    )
                    app.exit(0)
                    return
            QTimer.singleShot(150, inspect)

        def timeout():
            print("Desktop timed out at", current, flush=True)
            app.exit(1)

        QTimer.singleShot(60000, timeout)
        QTimer.singleShot(250, inspect)
    raise SystemExit(app.exec())


def main():
    parser = argparse.ArgumentParser(description="METIR Studio")
    parser.add_argument(
        "--browser", action="store_true", help="Use your browser on this computer."
    )
    parser.add_argument(
        "--serve", action="store_true", help="Run without opening a window."
    )
    parser.add_argument(
        "--compositing",
        choices=("auto", "software"),
        default=DEFAULT_COMPOSITING,
        help="Desktop display compositing. Defaults to software on Windows and auto elsewhere.",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=0, type=int)
    parser.add_argument(
        "--archive",
        type=Path,
        help="Offer a packaged source archive on a private preview.",
    )
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="Check runtime dependencies and numerical processing.",
    )
    setup = parser.add_mutually_exclusive_group()
    setup.add_argument(
        "--databases",
        action="store_true",
        help="With --doctor, fetch missing reference databases (including noncommercial HMDB).",
    )
    setup.add_argument(
        "--all",
        dest="all_tools",
        action="store_true",
        help="With --doctor, also install supported local tools and models (several GB).",
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Exercise the desktop on an isolated synthetic study and exit.",
    )
    args = parser.parse_args()
    if (args.databases or args.all_tools) and not args.doctor:
        parser.error("Use --databases or --all with --doctor.")
    if args.smoke_test and (args.browser or args.serve or args.doctor or args.archive):
        parser.error("Use --smoke-test on its own.")
    from . import certificates

    certificates.prepare()
    if args.doctor:
        from .doctor import check

        raise SystemExit(check(databases=args.databases, all_tools=args.all_tools))
    if args.host != "127.0.0.1" and not args.serve:
        parser.error("Use --serve for a private hosted preview.")
    # Keep --doctor and --help available even if a scientific dependency is missing.
    try:
        from .server import serve
    except ModuleNotFoundError as exc:
        if not exc.name or exc.name.partition(".")[0] == "metir":
            raise
        raise SystemExit(
            f"METIR cannot import {exc.name!r} using {sys.executable}.\n"
            "Select the metir environment or run python install.py --no-launch "
            "in the project folder. Then run python run_metir.py --doctor."
        ) from exc
    # The smoke test must never open the user's revision history.
    scratch = (
        tempfile.TemporaryDirectory(prefix="metir-ui-") if args.smoke_test else None
    )
    library = Path(scratch.name) / "studies.sqlite3" if scratch else None
    service = serve(args.host, args.port, args.archive, library_path=library)
    url = f"http://127.0.0.1:{service.server_port}/"
    print("METIR Studio", url, flush=True)
    if args.serve or args.browser:
        if args.browser:
            webbrowser.open(url)
        service.serve_forever()
    else:
        threading.Thread(target=service.serve_forever, daemon=True).start()
        try:
            desktop(url, args.compositing, smoke_test=args.smoke_test, files=service.files)
        finally:
            service.shutdown()
            service.server_close()
            if scratch:
                scratch.cleanup()


if __name__ == "__main__":
    main()
