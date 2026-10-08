"""HTTP handler in the style of OpenFaaS of-watchdog: one warm Python process per function.

POST /invoke  {"fn": name, "event": {...}}  ->  {"ok", "exec_s", "result", "maxrss_kb"}
GET  /ready   -> 200 once imports are done (reports import time)
"""
import json, os, resource, sys, time, traceback
T_START = time.perf_counter()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
PRELOAD = os.environ.get("FN_PRELOAD", "")
import functions  # noqa: E402
IMPORT_S = time.perf_counter() - T_START
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        self._send(200, {"ready": True, "import_s": IMPORT_S})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        fn = functions.FUNCTIONS.get(body.get("fn"))
        if fn is None:
            return self._send(404, {"ok": False, "error": "unknown fn"})
        t0 = time.perf_counter()
        try:
            devnull = open(os.devnull, "w"); old = sys.stdout; sys.stdout = devnull
            try:
                res = fn(body.get("event", {}))
            finally:
                sys.stdout = old
            ok = True
        except Exception:
            res = traceback.format_exc()[-800:]; ok = False
        dt = time.perf_counter() - t0
        self._send(200, {"ok": ok, "exec_s": dt, "result": str(res)[:300],
                         "maxrss_kb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), H).serve_forever()
