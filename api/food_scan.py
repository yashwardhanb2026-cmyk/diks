"""Vercel HTTP function for Python-based food profile checks."""

import json
from http.server import BaseHTTPRequestHandler

from foodgrade_logic import ScanError, process_scan


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 16_384:
                raise ScanError("The scan request is empty or too large.")
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            result = process_scan(body)
            self._send_json(200, result)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "The scan request is not valid JSON."})
        except ScanError as error:
            self._send_json(400, {"error": str(error)})
        except Exception:
            self._send_json(502, {"error": "The food database check failed. Please try again."})

    def do_GET(self):
        self._send_json(405, {"error": "Use POST for a barcode check."})

    def _send_json(self, status, data):
        content = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, _format, *_args):
        # Keep barcodes and selected health profiles out of application logs.
        return
