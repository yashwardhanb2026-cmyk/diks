"""Run the scanner locally with Python's standard library."""

import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from foodgrade_logic import ScanError, process_scan

ROOT = Path(__file__).resolve().parent


class FoodGradeHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_POST(self):
        if urlsplit(self.path).path != "/api/food_scan":
            self.send_error(404, "Not found")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 16_384:
                raise ScanError("The scan request is empty or too large.")
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            self._send_json(200, process_scan(body))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "The scan request is not valid JSON."})
        except ScanError as error:
            self._send_json(400, {"error": str(error)})

    def do_GET(self):
        if urlsplit(self.path).path == "/api/food_scan":
            self._send_json(405, {"error": "Use POST for a barcode check."})
            return
        super().do_GET()

    def _send_json(self, status, data):
        content = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, _format, *_args):
        return


if __name__ == "__main__":
    address = ("127.0.0.1", 8010)
    print("FoodGrade Care at http://127.0.0.1:8010")
    ThreadingHTTPServer(address, FoodGradeHandler).serve_forever()
