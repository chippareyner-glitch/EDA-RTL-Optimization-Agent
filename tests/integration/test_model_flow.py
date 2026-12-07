"""Integration check for the HTTP model path with a deterministic loopback service.

Runs the ordinary CLI against real Yosys/ABC. No remote model or API key is needed.
"""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
import unittest

from src.config import WORKSPACE_ROOT


class ModelFlowTest(unittest.TestCase):
    def test_repair_through_cli(self):
        source = ("module arithmetic(input [3:0] a,b,c,d, input choose, output [7:0] result);\n"
                  "assign result = choose ? a*b : c*d;\nendmodule\n")
        bad = source.replace("choose ? a*b : c*d", "a*b")
        good = source.replace("choose ? a*b : c*d", "(choose ? a : c) * (choose ? b : d)")
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                if self.path != "/v1/chat/completions":
                    self.send_error(404)
                    return
                req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append(req["messages"][0]["content"])
                content = bad if len(requests) == 1 else good
                data = json.dumps({"choices": [{"finish_reason": "stop", "message": {"content": content}}],
                                   "usage": {"prompt_tokens": 120, "completion_tokens": 80}}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, format, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server, tempfile.TemporaryDirectory() as tmp:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                root = Path(tmp)
                rtl = root / "unseen.v"
                rtl.write_text(source, encoding="utf-8")
                env = dict(os.environ, DEEPSEEK_API_KEY="local-fixture",
                           DEEPSEEK_BASE_URL=f"http://127.0.0.1:{server.server_port}/v1",
                           DEEPSEEK_MODEL="loopback-fixture", NO_PROXY="127.0.0.1")
                proc = subprocess.run([sys.executable, "-m", "src.main", "--rtl", str(rtl),
                                       "--out", str(root / "out"), "--backend", "deepseek",
                                       "--rounds", "2", "--max-depth", "100"],
                                      cwd=WORKSPACE_ROOT, env=env, capture_output=True, text=True,
                                      timeout=180)
                self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
                p = next((root / "out").rglob("report.json"))
                result = json.loads(p.read_text(encoding="utf-8"))
                self.assertEqual(2, result["api_attempts"])
                self.assertEqual((240, 160), (result["prompt_tokens"], result["completion_tokens"]))
                self.assertEqual([False, True], [r["verified"] for r in result["rounds"]])
                self.assertIn("Previous rejected candidate", requests[1])
                self.assertLess(result["final"]["area"], result["baseline"]["area"])
            finally:
                server.shutdown()
                thread.join()
