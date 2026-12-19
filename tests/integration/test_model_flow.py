"""Integration check for the HTTP model path with a deterministic loopback service.

Runs the ordinary CLI against real Yosys/ABC. No remote model or API key is needed.
"""

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
import unittest
from contextlib import closing

from src.config import WORKSPACE_ROOT


class ModelFlowTest(unittest.TestCase):
    def test_repair_through_cli(self):
        source = ("module arithmetic(input [3:0] a,b,c,d, input choose, output [7:0] result);\n"
                  "assign result = choose ? a*b : c*d;\nendmodule\n")
        bad = source.replace("choose ? a*b : c*d", "a*b")
        good = source.replace("choose ? a*b : c*d", "(choose ? a : c) * (choose ? b : d)")
        other = ("module other(input [4:0] a,b,c,d, input select_arm, output [9:0] result);\n"
                 "assign result = select_arm ? a*b : c*d;\nendmodule\n")
        other_improved = other.replace(
            "select_arm ? a*b : c*d", "(select_arm ? a : c) * (select_arm ? b : d)",
        )
        tag = '// rtl-experience: {"tags":["mux","multiply"],"strategy":"Share mutually exclusive multipliers",'
        tag += '"conditions":"Both products have the same width and signedness"}\n'
        responses = [tag + bad, tag + good, other_improved]
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                if self.path != "/v1/chat/completions":
                    self.send_error(404)
                    return
                req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append(req["messages"][0]["content"])
                content = responses[len(requests) - 1]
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
                experience = root / "skills.sqlite3"
                env = dict(os.environ, DEEPSEEK_API_KEY="local-fixture",
                           DEEPSEEK_BASE_URL=f"http://127.0.0.1:{server.server_port}/v1",
                           DEEPSEEK_MODEL="loopback-fixture", NO_PROXY="127.0.0.1")
                proc = subprocess.run([sys.executable, "-m", "src.main", "--rtl", str(rtl),
                                       "--out", str(root / "out"), "--backend", "deepseek",
                                       "--rounds", "2", "--max-depth", "100",
                                       "--experience", str(experience)],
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
                self.assertNotIn("experience_recorded", result["rounds"][0])
                learned = result["rounds"][1]["experience_recorded"]
                with closing(sqlite3.connect(experience)) as db:
                    self.assertEqual(1, db.execute("SELECT count(*) FROM rtl_experience").fetchone()[0])
                self.assertNotIn("rtl-experience", p.with_name("optimized.v").read_text(encoding="utf-8"))

                rtl.write_text(other, encoding="utf-8")
                proc = subprocess.run([sys.executable, "-m", "src.main", "--rtl", str(rtl),
                                       "--out", str(root / "reuse"), "--backend", "hybrid",
                                       "--rounds", "0", "--model-rounds", "1", "--max-depth", "100",
                                       "--experience", str(experience)],
                                      cwd=WORKSPACE_ROOT, env=env, capture_output=True, text=True,
                                      timeout=180)
                self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
                p = next((root / "reuse").rglob("report.json"))
                reused = json.loads(p.read_text(encoding="utf-8"))
                self.assertIn("Share mutually exclusive multipliers", requests[2])
                self.assertEqual([learned], reused["rounds"][0]["experience_used"])
                self.assertEqual("verified_candidate", reused["selection"])
            finally:
                server.shutdown()
                thread.join()
