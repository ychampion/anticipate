"""Live demo: speak or type a shopping request and watch the agent read it word by word.

    python demo/server.py            # then open http://127.0.0.1:8765

Speech-to-text runs in the browser (Web Speech API, Chrome/Edge); each recognised word is sent
here and fed to the same Agent class the benchmark scores. Standard library only.
"""
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import evaluate as E                   # noqa: E402  (its Tools class counts searches)
from anticipate.agent import Agent    # noqa: E402

tools = E.Tools()
agent = Agent(tools)
HTML = (Path(__file__).with_name("index.html")).read_text(encoding="utf-8")


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.split("?")[0] in ("/", "/index.html"):
            return self._send(200, HTML, "text/html; charset=utf-8")
        self._send(404, "{}")

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        req = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/start":
            tools.searches = 0
            agent.start("demo")
            return self._send(200, json.dumps(agent.snapshot()))
        if self.path == "/mode":
            # how much expected gain the gate asks for before it shows a product (0: benchmark setting)
            agent.gate.min_ev = float(req.get("min_ev", 0.0))
            return self._send(200, json.dumps({"min_ev": agent.gate.min_ev}))
        if self.path == "/word":
            t0 = time.perf_counter()
            out = agent.observe(str(req.get("word", ""))) or {}
            ms = (time.perf_counter() - t0) * 1000
            snap = agent.snapshot()
            snap.update(out=out, ms=round(ms, 2))
            return self._send(200, json.dumps(snap))
        if self.path == "/finish":
            final = agent.finish()
            snap = agent.snapshot(final=True)
            snap["final"] = final
            hit = agent.seen.get(final)
            snap["final_product"] = hit and {k: hit[k] for k in ("product_id", "title", "brand", "category",
                                                                  "colour", "size", "price")}
            return self._send(200, json.dumps(snap))
        self._send(404, "{}")


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print(f"AgentX demo on http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
