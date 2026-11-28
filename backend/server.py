"""HTTP + Server-Sent-Events server (standard library only)."""
import json
import mimetypes
import os
import queue
import socketserver
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import config
import llm
from agents import Engine

ENGINE = None
PAGES = {"/": "index.html", "/console": "console.html", "/traveller": "traveller.html", "/kiosk": "kiosk.html"}
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("application/manifest+json", ".webmanifest")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ResiliRoute/1.0"

    def log_message(self, fmt, *args):  # quiet console
        pass

    # ---------------------------------------------------------------- helpers
    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    def _static(self, rel):
        path = os.path.normpath(os.path.join(config.FRONTEND_DIR, rel.lstrip("/")))
        if not path.startswith(os.path.normpath(config.FRONTEND_DIR)) or not os.path.isfile(path):
            self.send_error(404)
            return
        with open(path, "rb") as f:
            body = f.read()
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    # ---------------------------------------------------------------- routes
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        p = u.path.rstrip("/") or "/"
        qs = urllib.parse.parse_qs(u.query)
        if p in PAGES:
            return self._static(PAGES[p])
        if p == "/api/state":
            return self._json(ENGINE.snapshot())
        if p == "/api/stream":
            return self._sse()
        if p == "/api/health":
            return self._json({"ok": True, "build": BUILD, "gemini": llm.STATUS, "speed": config.DEMO_SPEED})
        if p == "/api/sample-pnrs":
            return self._json(ENGINE.sample_pnrs())
        if p.startswith("/api/traveller/"):
            r = ENGINE.traveller(p.rsplit("/", 1)[1])
            return self._json(r or {"error": "PNR not found"}, 200 if r else 404)
        if p == "/api/weather":
            code = (qs.get("code") or ["DEL"])[0].upper()
            w = ENGINE.city_wx(code)
            return self._json(w or {"error": "unavailable", "live": llm.weather_on()})
        if p == "/api/crowd":
            return self._json(ENGINE.crowd())
        if p.startswith("/static/") or p.startswith("/assets/"):
            return self._static(p.replace("/static/", "/", 1))
        if p in ("/manifest.webmanifest", "/favicon.svg", "/sw.js"):
            return self._static(p)
        self.send_error(404)

    def do_POST(self):
        p = urllib.parse.urlparse(self.path).path.rstrip("/")
        b = self._body()
        if p == "/api/scenario":
            ok = ENGINE.inject(b.get("name", ""))
            return self._json({"ok": ok})
        if p == "/api/tts":
            audio = llm.tts(str(b.get("text", ""))[:600], b.get("lang", "en"))
            if not audio:
                return self._json({"error": "tts unavailable", "detail": llm.STATUS.get("tts_error")}, 503)
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(audio)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(audio)
            return
        if p == "/api/live":
            llm.set_live(b.get("on", True))
            ENGINE.say("Supervisor", "Live AI switched %s: %s." % (
                "ON" if llm.LIVE["on"] else "OFF", "Gemini and live weather are used" if llm.LIVE["on"] else
                "demo mode, built-in explainer, parser and simulated weather"), "info", 0.0)
            ENGINE.log("Controller", "Live AI " + ("on" if llm.LIVE["on"] else "off"))
            ENGINE.push_state()
            return self._json({"ok": True, "live": llm.LIVE["on"]})
        if p == "/api/newday":
            return self._json({"ok": True, "seed": ENGINE.new_day()})
        if p == "/api/custom":
            return self._json({"ok": ENGINE.inject_custom(b.get("text", ""))})
        if p == "/api/ask":
            return self._json(ENGINE.ask(str(b.get("question", ""))[:400], b.get("option")))
        if p == "/api/ask/adopt":
            return self._json({"ok": ENGINE.adopt_whatif()})
        if p == "/api/reset":
            ENGINE.reset()
            return self._json({"ok": True})
        if p == "/api/preview":
            r = ENGINE.preview(b.get("option"), b.get("excluded", []))
            return self._json(r or {"error": "no option"}, 200 if r else 400)
        if p == "/api/approve":
            ok, msg = ENGINE.approve(b.get("option"), b.get("excluded", []), b.get("reason", ""),
                                     b.get("controller", "Controller"))
            return self._json({"ok": ok, "msg": msg}, 200 if ok else 409)
        if p == "/api/rank":
            with ENGINE.lock:
                if not ENGINE.options:
                    return self._json({"recommended": None})
                w = {k: float(b.get(k, v)) for k, v in ENGINE.WEIGHTS.items()}
                rec = ENGINE._recommend(ENGINE.options, w)
                return self._json({"recommended": rec, "scores": {o["id"]: o["score"] for o in ENGINE.options}})
        if p.startswith("/api/traveller/") and p.endswith("/choose"):
            pnr = p.split("/")[3]
            r = ENGINE.choose(pnr, b.get("trip"), b.get("channel", "traveller app"))
            return self._json(r or {"error": "not found"}, 200 if r else 404)
        if p.startswith("/api/workorder/") and p.endswith("/advance"):
            return self._json({"ok": ENGINE.advance_wo(p.split("/")[3])})
        if p == "/api/kiosk":
            return self._json(ENGINE.kiosk(b.get("session"), b.get("lang", "en"), b.get("text", "")))
        if p == "/api/vision":
            img = b.get("image", "")
            if "," in img[:80]:
                img = img.split(",", 1)[1]
            r = ENGINE.vision(img, b.get("zone"))
            return self._json(r or {"source": "unavailable"})
        self.send_error(404)

    def _sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        q = queue.Queue(maxsize=500)
        ENGINE.listeners.append(q)
        try:
            self.wfile.write(b"retry: 1500\n\n")
            self.wfile.flush()
            last = time.time()
            while True:
                try:
                    evt = q.get(timeout=10)
                    self.wfile.write(("data: %s\n\n" % json.dumps(evt, ensure_ascii=False)).encode("utf-8"))
                    self.wfile.flush()
                except queue.Empty:
                    pass
                if time.time() - last > 10:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last = time.time()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            if q in ENGINE.listeners:
                ENGINE.listeners.remove(q)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows this would let two copies share one port


BUILD = "1.7 (map + camera zoom, live city weather)"


def serve(port=None):
    """Bind first (so a busy port is detected before anything starts), then create the engine."""
    global ENGINE
    port = port or config.PORT
    httpd = None
    for p in range(port, port + 10):
        try:
            httpd = Server(("0.0.0.0", p), Handler)
            break
        except OSError:
            continue
    if httpd is None:
        raise OSError("No free port between %d and %d" % (port, port + 9))
    ENGINE = Engine()
    llm.check_async()
    return httpd
