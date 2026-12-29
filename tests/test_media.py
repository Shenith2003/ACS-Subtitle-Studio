import tempfile
import threading
import unittest
from http.client import HTTPConnection, IncompleteRead
from http.server import HTTPServer
from pathlib import Path
from unittest.mock import Mock

from app import Handler, Studio


class PreviewHandler(Handler):
    def start_response(self, code, *args, **kwargs):
        self.server.statuses.append(code)
        super().start_response(code, *args, **kwargs)
        if self.headers.get("X-Test-Abort"):
            # Headers reached the player, but it closed before the first video chunk.
            self.wfile.write = Mock(side_effect=ConnectionAbortedError(10053, "Preview closed"))


class PreviewTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        clip = Path(folder) / "preview.mp4"
        clip.write_bytes(b"0123456789")
        server = self.enterContext(HTTPServer(("127.0.0.1", 0), PreviewHandler))
        server.studio = Studio(folder)
        server.studio.video = {"previews": {1: clip}}
        server.host_header = f"127.0.0.1:{server.server_port}"
        server.statuses = []
        server.handle_error = Mock()
        self.server = server
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)

    def fetch(self, span, **headers):
        client = HTTPConnection(self.server.host_header, timeout=3)
        try:
            path = f"/{self.server.studio.token}/media/preview/1"
            client.request("GET", path, headers={"Range": span, **headers})
            with client.getresponse() as response:
                return response.status, response.getheader("Content-Range"), response.read()
        finally:
            client.close()

    def test_preview_ranges(self):
        self.assertEqual(self.fetch("bytes=2-5"), (206, "bytes 2-5/10", b"2345"))
        self.assertEqual(self.fetch("bytes=-3"), (206, "bytes 7-9/10", b"789"))
        self.assertEqual(self.fetch("bytes=10-"), (416, "bytes */10", b""))

    def test_aborted_stream_sends_no_second_response(self):
        with self.assertRaises(IncompleteRead):
            self.fetch("bytes=0-", **{"X-Test-Abort": "1"})
        self.assertEqual(self.fetch("bytes=6-"), (206, "bytes 6-9/10", b"6789"))
        self.assertEqual(self.server.statuses, [206, 206])
        self.server.handle_error.assert_not_called()
