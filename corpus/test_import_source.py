import hashlib
import json
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from corpus.import_source import fetch_source, save_pdf


class SavePdfTest(unittest.TestCase):
    def test_import_rejects_redirect_before_contacting_destination(self):
        requested = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requested.append(self.path)
                self.send_response(302 if self.path == "/source" else 200)
                self.send_header("Location", "/internal")
                self.end_headers()

            def log_message(self, *_args):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                with self.assertRaisesRegex(ValueError, "redirected away"):
                    fetch_source(f"http://127.0.0.1:{server.server_port}/source")
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(requested, ["/source"])

    def test_repeat_import_preserves_version_and_changed_bytes_get_new_version(self):
        pdf = b"%PDF-1.7\nfixture\n%%EOF\n"
        url = "https://example.test/source.pdf"
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            version = save_pdf(pdf, url, directory)
            metadata = (version / "metadata.json").read_bytes()
            self.assertEqual(save_pdf(pdf, url, directory), version)
            self.assertEqual((version / "metadata.json").read_bytes(), metadata)
            self.assertEqual((version / "source.pdf").read_bytes(), pdf)
            self.assertEqual(json.loads(metadata)["sha256"], hashlib.sha256(pdf).hexdigest())
            changed = save_pdf(pdf.replace(b"fixture", b"changed"), url, directory)
            self.assertNotEqual(changed, version)
            self.assertEqual(set(directory.iterdir()), {version, changed})

    def test_truncated_pdf_leaves_no_artifact(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            with self.assertRaisesRegex(ValueError, "end marker"):
                save_pdf(b"%PDF-1.7\ntruncated", "https://example.test/source.pdf", directory)
            self.assertEqual(list(directory.iterdir()), [])
