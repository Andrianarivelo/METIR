"""Desktop entry point with a local WebEngine view or browser fallback."""

import argparse
import threading
import webbrowser
from pathlib import Path
from .server import serve, STATIC


def desktop(url):
    from PySide6.QtCore import QUrl
    from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow
    from PySide6.QtGui import QIcon, QDesktopServices
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile

    app = QApplication([])
    app.setApplicationName("METIR")
    app.setWindowIcon(QIcon(str(STATIC / "mark.svg")))
    win = QMainWindow()
    win.setWindowTitle("METIR Studio")
    win.resize(1480, 930)
    win.setMinimumSize(980, 670)
    view = QWebEngineView(win)
    profile = QWebEngineProfile(win)
    view.setPage(QWebEnginePage(profile, view))

    def external(request):
        # Database links open in the operating system browser, away from project data.
        target = request.requestedUrl()
        if request.isUserInitiated() and target.scheme() == "https":
            QDesktopServices.openUrl(target)

    view.page().newWindowRequested.connect(external)

    def download(item):
        filename, _ = QFileDialog.getSaveFileName(
            win, "Save export", item.downloadFileName()
        )
        if filename:
            item.setDownloadDirectory(str(Path(filename).parent))
            item.setDownloadFileName(Path(filename).name)
            item.accept()
        else:
            item.cancel()

    profile.downloadRequested.connect(download)
    view.load(QUrl(url))
    win.setCentralWidget(view)
    win.show()
    app.exec()


def main():
    parser = argparse.ArgumentParser(description="METIR Studio")
    parser.add_argument(
        "--browser", action="store_true", help="Use your browser on this computer."
    )
    parser.add_argument(
        "--serve", action="store_true", help="Run without opening a window."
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
    args = parser.parse_args()
    if args.doctor:
        from .doctor import check

        raise SystemExit(check())
    if args.host != "127.0.0.1" and not args.serve:
        parser.error("Use --serve for a private hosted preview.")
    service = serve(args.host, args.port, args.archive)
    url = f"http://127.0.0.1:{service.server_port}/"
    print("METIR Studio", url, flush=True)
    if args.serve or args.browser:
        if args.browser:
            webbrowser.open(url)
        service.serve_forever()
    else:
        threading.Thread(target=service.serve_forever, daemon=True).start()
        try:
            desktop(url)
        finally:
            service.shutdown()
            service.server_close()


if __name__ == "__main__":
    main()
