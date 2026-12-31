import json
import sys
import threading
import unittest
from http.client import HTTPConnection
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from urllib.parse import urlsplit

import app
import desktop


class DesktopTests(unittest.TestCase):
    def test_default_launch_serves_editor_until_window_closes(self):
        view = MagicMock(renderer="edgechromium")
        window = view.create_window.return_value
        close_requested = threading.Event()
        window.destroy.side_effect = close_requested.set

        def interact(**options):
            self.assertEqual(options["gui"], "edgechromium")
            self.assertTrue(desktop.ICON.is_file())
            title, url = view.create_window.call_args.args
            self.assertEqual(title, desktop.TITLE)
            address = urlsplit(url)
            self.assertEqual(address.hostname, "127.0.0.1")
            client = HTTPConnection(address.netloc, timeout=3)
            try:
                client.request("POST", address.path + "api/exit", b"{}", {"X-ACS-Studio": "1"})
                with client.getresponse() as response:
                    self.assertEqual(json.load(response), {"ok": True, "desktop": True})
                self.assertTrue(close_requested.wait(2))
                # Until the user accepts the close request the session must stay live.
                client.request("GET", address.path + "api/session")
                with client.getresponse() as response:
                    self.assertIn("video", json.load(response))
                window.destroy.assert_called_once_with()
            finally:
                client.close()

        view.start.side_effect = interact
        with (
            patch.dict(sys.modules, webview=view),
            patch.object(desktop.ctypes, "windll", create=True),
            patch.object(sys, "argv", ["app.py"]),
            patch.object(app.Studio, "stop") as stop,
        ):
            app.main()
            view.start.assert_called_once()
            stop.assert_called_once()

    def test_cancel_close_keeps_running_job(self):
        window = Mock()
        studio = SimpleNamespace(job=Mock(), picker_lock=threading.Lock())
        with studio.picker_lock:
            self.assertFalse(desktop.allow_close(studio, window))
            window.create_confirmation_dialog.assert_not_called()
        studio.job.snapshot.return_value = {"status": "working"}
        window.create_confirmation_dialog.return_value = False
        self.assertFalse(desktop.allow_close(studio, window))
        window.create_confirmation_dialog.return_value = True
        self.assertTrue(desktop.allow_close(studio, window))
        studio.job.cancel.assert_not_called()
        studio.job.snapshot.return_value = {"status": "done"}
        self.assertTrue(desktop.allow_close(studio, window))
        self.assertEqual(window.create_confirmation_dialog.call_count, 2)

    def test_no_browser_never_loads_desktop_dependencies(self):
        with (
            patch.object(sys, "argv", ["app.py", "--no-browser"]),
            patch("builtins.print"),
            patch.object(app, "ThreadingHTTPServer") as server,
            patch.object(desktop, "run_window") as run,
        ):
            app.main()
            server.return_value.__enter__.return_value.serve_forever.assert_called_once_with()
            run.assert_not_called()
