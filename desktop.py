"""Windows desktop launcher for the local ACS editor."""

import ctypes
import importlib.metadata
from pathlib import Path
import subprocess
import sys
import threading


TITLE = "ACS Subtitle Studio"
ICON = Path(__file__).resolve().parent / "web" / "studio.ico"
WEBVIEW_VERSION = "6.2.1"


def setup():
    """Run in the project venv with a console for first-time installation errors."""
    try:
        if importlib.metadata.version("pywebview") == WEBVIEW_VERSION:
            return
    except importlib.metadata.PackageNotFoundError:
        pass
    print("Setting up the ACS desktop window...", flush=True)
    subprocess.check_call([
        sys.executable, "-m", "pip", "--disable-pip-version-check", "install",
        f"pywebview=={WEBVIEW_VERSION}",
    ])


def allow_close(studio, window):
    # The Tcl/Tk picker runs in a separate process. Let it finish first.
    if studio.picker_lock.locked():
        return False
    job = studio.job
    if job and job.snapshot()["status"] == "working":
        return window.create_confirmation_dialog(
            TITLE, "A job is still running. Stop it and close ACS Subtitle Studio?"
        )
    return True


def prepare_window(window):
    # WebView2 puts the player into fullscreen inside the control. Resize its
    # native frame as well, including when Escape restores the editor.
    def ready(sender, event):
        if not event.IsSuccess:
            ctypes.windll.user32.MessageBoxW(None, "Could not start Microsoft Edge WebView2 Runtime.", TITLE, 0x10)
            window.destroy()
            return
        sender.CoreWebView2.ContainsFullScreenElementChanged += fullscreen_changed

    def fullscreen_changed(sender, event):
        if sender.ContainsFullScreenElement != window.native.is_fullscreen:
            window.toggle_fullscreen()

    window.native.browser.webview.CoreWebView2InitializationCompleted += ready


def run_window(server, url):
    import webview

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ACS.SubtitleStudio")
    webview.settings["ALLOW_DOWNLOADS"] = True
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = False
    window = webview.create_window(
        TITLE, url, width=1440, height=900, min_size=(720, 500), maximized=True,
        background_color="#101116", text_select=True,
    )
    window.events.initialized += lambda renderer: renderer == "edgechromium"
    window.events.before_show += prepare_window
    window.events.closing += lambda: allow_close(server.studio, window)
    server.close_window = window.destroy

    # WinForms owns the main thread. Both the title bar and the editor's Exit
    # action close this window, then release the local server and its workers.
    listener = threading.Thread(target=server.serve_forever, daemon=True)
    listener.start()
    try:
        webview.start(gui="edgechromium", icon=str(ICON))
        if webview.renderer != "edgechromium":
            raise RuntimeError("Install or repair Microsoft Edge WebView2 Runtime to open the desktop editor.")
    finally:
        server.shutdown()
        listener.join()


if __name__ == "__main__":
    setup()
