#!/usr/bin/env python3
"""M.O.E.'S Tav250, cartoon window: serves gui/index.html on 127.0.0.1 and drives the same Agent as the terminal.

Standard library only. The page talks to this server; this server talks to llama-server. Nothing leaves the board.
Approvals work exactly as in the terminal: every command or file change waits for a click on Run it / Don't.

  python3 gui/server.py --url http://127.0.0.1:8088 --cwd ~/projects --port 8250
"""
import argparse
import base64
import binascii
import ctypes
import json
import os
import random
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "agent"))
import bc250_agent as A  # noqa: E402

# The page does its own styling: no terminal colors or labels in the text we forward.
A.TTY = False
A.DIFF_LINES = 2000  # the box scrolls
for name in ("DIM", "BOLD", "CYAN", "YEL", "RED", "GRN", "RST", "MAG", "BARKEEP"):
    setattr(A, name, "")

MAX_BODY = 40 << 20      # what the page may send at once
MAX_PIC = 8 << 20
PICTURE = re.compile(r"data:image/(?:png|jpeg);base64,([A-Za-z0-9+/=]+)")
STAT = re.compile(r"^\[(\d+) tok/s.*\]$")


def read_pictures(urls):
    """The page's pictures as bytes, or None if one isn't a PNG or JPEG of a sensible size."""
    if not isinstance(urls, list) or len(urls) > A.MAX_PICS:
        return None
    out = []
    for u in urls:
        m = PICTURE.fullmatch(u) if isinstance(u, str) else None
        try:
            data = base64.b64decode(m[1], validate=True) if m else b""
        except binascii.Error:
            data = b""
        if not A.picture_kind(data) or len(data) > MAX_PIC:
            return None
        out.append(data)
    return out


# ------------------------------------------------------------------ events for the page
class Events:
    """Everything that happened, in order. The page replays it on (re)connect, so a reload keeps the tab."""

    def __init__(self):
        self.items, self.base, self.cond = [], 0, threading.Condition()

    def emit(self, **ev):
        with self.cond:
            ev["n"] = self.base + len(self.items)
            self.items.append(ev)
            self.cond.notify_all()

    def forget(self):
        """A fresh tab: what's gone from the page doesn't have to stay in memory, least of all pictures."""
        with self.cond:
            self.base += len(self.items)
            self.items = []

    def since(self, n, timeout=15):
        with self.cond:
            if n >= self.base + len(self.items):
                self.cond.wait(timeout)
            return self.items[max(0, n - self.base):]


EV = Events()


class Out:
    """Stands in for stdout while the agent works. Reply text streams as 'say'; everything else the agent
    prints (commands, diffs, notes, the status line) arrives as whole lines of 'tool' text."""

    def __init__(self, agent):
        self.agent, self.line = agent, ""

    def write(self, s):
        if not s:
            return 0
        if self.agent.phase == "reply":
            EV.emit(t="say", text=s)
            return len(s)
        self.line += s
        while "\n" in self.line:
            ln, self.line = self.line.split("\n", 1)
            self.emit_line(ln)
        return len(s)

    def emit_line(self, ln):
        ln = ln.replace("\r", "").replace("\033[K", "")
        if not ln.strip():
            return
        m = STAT.match(ln.strip())
        if m:
            EV.emit(t="stat", text=ln.strip()[1:-1])
        else:
            EV.emit(t="tool", text=ln)

    def flush(self):
        if self.agent.phase != "reply" and self.line:
            self.emit_line(self.line)
            self.line = ""

    def isatty(self):
        return False


# ------------------------------------------------------------------ the agent, asked through the page
class GuiAgent(A.Agent):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.phase, self.answer, self.answered, self.ask_id = "tool", None, threading.Event(), 0
        self.busy, self.worker, self.stopping = False, None, False
        self.gate = threading.Lock()

    def claim(self):
        """Take the one place at the bar. False if he's busy: two quick clicks can't both get it."""
        with self.gate:
            if self.busy:
                return False
            self.busy = True
            return True

    def stream(self, tools):
        if self.stopping:  # Stop ended a command: the next answer doesn't start either
            raise KeyboardInterrupt
        sys.stdout.flush()
        self.phase = "reply"
        EV.emit(t="state", s="thinking")
        try:
            return super().stream(tools)
        finally:
            self.phase = "tool"

    def ask(self, question):
        sys.stdout.flush()
        self.ask_id += 1
        self.answer, ident = None, self.ask_id
        self.answered.clear()
        EV.emit(t="ask", id=ident, q=question)
        EV.emit(t="state", s="asking")
        while not self.answered.wait(0.5):  # short waits so Stop can interrupt
            pass
        ok, why = self.answer or (False, "")
        EV.emit(t="asked", id=ident, ok=ok, why=why)
        EV.emit(t="state", s="working" if ok else "thinking")
        return ok, why

    def tool(self, name, args):
        EV.emit(t="state", s="working", tool=name)
        return super().tool(name, args)

    def run_turn(self, text, urls=(), pictures=()):
        self.busy, self.stopping = True, False
        EV.emit(t="user", text=text, pics=list(urls))
        try:
            self.turn(text, pictures)
        except KeyboardInterrupt:
            sys.stdout.flush()
            EV.emit(t="tool", text="[cut off]")
        except Exception as e:  # keep the bar open; show what broke
            sys.stdout.flush()
            EV.emit(t="error", text=f"{type(e).__name__}: {e}")
        finally:
            sys.stdout.flush()
            self.busy = False
            EV.emit(t="done")
            EV.emit(t="state", s="idle")

    def fetch_eyes(self):
        worker, self.worker = self.worker, None  # Stop waits until the model is back
        try:
            return super().fetch_eyes()
        finally:
            self.worker = worker

    def watch(self):
        """The memory guard can stop the model while he's idle, e.g. when a browser opens. Load the backup now, not at the next question."""
        parent = os.getppid()
        while os.getppid() == parent:
            time.sleep(2)
            if self.busy or A.modes.running()[0] is not None:
                continue
            mode = A.modes.died(self.url, self.mode)
            if not mode or os.getppid() != parent or not self.claim():
                continue
            try:
                EV.emit(t="tool", text="Another program needed the memory, so my model was stopped. Loading one that fits, up to a minute...")
                back, note = A.modes.revive(self.url, mode)
                if back:
                    self.look_up_model()
                    EV.emit(t="mode", mode=self.mode, model=self.label(), ctx=self.n_ctx, sees=self.can_see(), problem=None, line=(note + " " if note else "") + "Ready again.")
                else:
                    EV.emit(t="error", text=f"I couldn't start the model again ({note}). Close the browser or a game, then reopen me.")
                    return
            finally:
                self.busy, self.worker = False, None
                EV.emit(t="state", s="idle")

    def run_switch(self, mode):
        self.busy = True
        EV.emit(t="switching", mode=mode)
        problem = None
        try:
            problem = self.switch_mode(mode)
        except Exception as e:
            problem = f"The model server is down: {e}. Close the bar and open it again."
        finally:
            self.busy, self.worker = False, None
            EV.emit(t="mode", mode=self.mode, model=self.label(), ctx=self.n_ctx, sees=self.can_see(), problem=problem,
                    line=None if problem else A.MODE_LINES[mode], big=A.modes.big(), standin=A.modes.on_backup())

    def stop(self):
        """Like Ctrl-C in the terminal: kill any running command, then interrupt the worker thread."""
        worker = self.worker
        if not (self.busy and worker and worker.ident):
            return
        self.stopping = True
        self.answer = (False, "")
        self.answered.set()
        for pid in list(A.RUNNING):  # not every child: after a switch the model server is one too (found 2026-12-30)
            try:
                os.killpg(pid, signal.SIGKILL)
            except OSError:
                pass
        ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(worker.ident),
                                                   ctypes.py_object(KeyboardInterrupt))


# ------------------------------------------------------------------ the Help box: only ever runs on a click
REPO = os.path.realpath(os.path.join(HERE, ".."))
SITE = os.environ.get("TAV250_SITE", "https://clifwallet.github.io/tav250")
REPORT_PAGE = "https://github.com/clifwallet/tav250/issues/new?template=problem.yml"
HELPING = threading.Lock()  # one at a time


def version():
    """("commit", "date") of this copy, or ("", "")."""
    try:
        with open(os.path.join(REPO, "VERSION"), encoding="utf-8") as f:
            return tuple((f.read().split() + ["", ""])[:2])
    except OSError:
        return "", ""


def fetch(name, limit=200_000):
    with urllib.request.urlopen(f"{SITE}/{name}", timeout=20) as r:
        return r.read(limit).decode()


def make_report():
    """The same report as setup/test-report. It stays on this PC; the page shows it before anything can be shared."""
    out = os.path.join(A.HOME, "tav250-report.txt")
    subprocess.run([os.path.join(REPO, "setup", "test-report"), out], stdin=subprocess.DEVNULL, capture_output=True, timeout=180)
    with open(out, encoding="utf-8", errors="replace") as f:
        return {"text": A.visible(f.read()[-60_000:])}


def look_for_update():
    have, new = version(), tuple((fetch("version.txt").split() + ["", ""])[:2])
    if not re.fullmatch(r"[0-9a-f]{6,40}", new[0]) or not re.fullmatch(r"\d{4}-\d\d-\d\d", new[1]):
        raise ValueError("the site's answer made no sense")
    return {"have": " ".join(have), "new": " ".join(new), "newer": bool(have[0]) and new[0] != have[0] and new[1] >= have[1]}


def update():
    """Runs the site's installer, the same as the line on the page. It checks the download and keeps models, chats and settings."""
    with tempfile.TemporaryDirectory() as d:
        script = os.path.join(d, "get.sh")
        with open(script, "w", encoding="utf-8") as f:
            f.write(fetch("get.sh"))
        r = subprocess.run(["bash", script], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                           errors="replace", timeout=3600, env=dict(os.environ, TAV250_UPDATE="1"))
    return {"ok": r.returncode == 0, "text": A.visible("\n".join(r.stdout.replace("\r", "\n").strip().splitlines()[-12:])), "have": " ".join(version())}


AGENT = None
GREETINGS = [g for g in A.GREETINGS]


# ------------------------------------------------------------------ HTTP
def same_user(port, ours):
    """Other people logged in to this PC can reach 127.0.0.1 too. The kernel knows whose connection this is."""
    try:
        with open("/proc/net/tcp") as f:
            for line in list(f)[1:]:
                p = line.split()
                if int(p[1].split(":")[1], 16) == port and int(p[2].split(":")[1], 16) == ours:
                    return int(p[7]) == os.getuid()
    except (OSError, ValueError, IndexError):
        pass
    return False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # quiet
        pass

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        # No other page may show this one in a frame (to trick a click on Run it), and it loads nothing from outside.
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' "
                         "'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def host_ok(self):
        """Refuse requests not addressed to this machine by IP (blocks DNS-rebinding pages from reading the tab)."""
        if not same_user(self.client_address[1], self.server.server_port):
            self.send(403, {"error": "this bar belongs to another user of this PC"})
            return False
        if self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"):
            return True
        self.send(403, {"error": "wrong host"})
        return False

    def do_GET(self):
        if not self.host_ok():
            return
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            return self.file("index.html", "text/html; charset=utf-8")
        if path.startswith("/fonts/") and re.fullmatch(r"/fonts/[A-Za-z0-9_.\-\[\],]+\.ttf", path):
            return self.file(path[1:], "font/ttf")
        if path == "/api/info":
            return self.send(200, {"model": AGENT.label(), "mode": AGENT.mode, "ctx": AGENT.n_ctx, "sees": AGENT.can_see(), "cwd": AGENT.cwd.replace(A.HOME, "~", 1),
                                   "greeting": random.choice(GREETINGS), "jail": AGENT.jail, "moonshine": A.modes.missing("moonshine") is None,
                                   "mini": A.modes.missing("mini") is None, "big": A.modes.big(), "models": A.modes.choices(), "standin": A.modes.on_backup()})
        if path == "/api/events":
            return self.events()
        self.send(404, {"error": "not found"})

    def file(self, rel, ctype):
        full = os.path.realpath(os.path.join(HERE, rel))
        if not full.startswith(HERE + os.sep) or not os.path.isfile(full):
            return self.send(404, {"error": "not found"})
        with open(full, "rb") as f:
            self.send(200, f.read(), ctype)

    def events(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        last = self.headers.get("Last-Event-ID") or ""  # the page lost its connection: carry on, don't repeat everything
        n = int(last) + 1 if re.fullmatch(r"\d{1,12}", last) else 0
        try:
            while True:
                items = EV.since(n)
                for ev in items:
                    self.wfile.write(f"id: {ev['n']}\ndata: {json.dumps(ev)}\n\n".encode())
                n = items[-1]["n"] + 1 if items else n
                if not items:
                    self.wfile.write(b": keepalive\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 <= n <= MAX_BODY:
            return None
        try:
            d = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return {}
        return d if isinstance(d, dict) else {}

    def do_POST(self):
        # Only the page on this machine may drive the agent: same-origin requests from 127.0.0.1 only.
        if not self.host_ok():
            return
        origin = self.headers.get("Origin")
        if origin and origin != f"http://127.0.0.1:{self.server.server_port}":
            return self.send(403, {"error": "wrong origin"})
        d = self.body()
        if d is None:
            self.close_connection = True
            return self.send(413, {"error": "too big"})
        if self.path == "/api/send":
            text, urls = d.get("text") or "", d.get("pics") or []
            if not isinstance(text, str):
                return self.send(400, {"error": "that isn't text"})
            text = text.strip()
            if not text and not urls:
                return self.send(400, {"error": "empty"})
            if AGENT.busy:
                return self.send(409, {"error": "busy"})
            pictures = read_pictures(urls)
            if pictures is None:
                return self.send(415, {"error": "not a picture I can open"})
            if pictures and not AGENT.can_see():
                return self.send(422, {"error": "this model can't see"})
            if not AGENT.claim():
                return self.send(409, {"error": "busy"})
            AGENT.worker = threading.Thread(target=AGENT.run_turn, args=(text or "What's in this picture?", urls, pictures), daemon=True)
            AGENT.worker.start()
            return self.send(200, {"ok": True})
        if self.path == "/api/answer":
            if d.get("id") == AGENT.ask_id and not AGENT.answered.is_set():
                AGENT.answer = (bool(d.get("ok")), str(d.get("instead") or "").strip())
                AGENT.answered.set()
            return self.send(200, {"ok": True})
        if self.path == "/api/stop":
            AGENT.stop()
            return self.send(200, {"ok": True})
        if self.path == "/api/clear":
            if not AGENT.claim():
                return self.send(409, {"error": "busy"})
            AGENT.messages, AGENT.used = AGENT.messages[:1], 0
            A.modes.forget_pictures()
            AGENT.busy = False
            EV.forget()
            EV.emit(t="clear", greeting=random.choice(GREETINGS))
            return self.send(200, {"ok": True})
        if self.path == "/api/mode":
            mode = A.modes.big() if d.get("mode") == "big" else d.get("mode")
            if mode not in A.modes.NAMES:
                return self.send(400, {"error": "no such mode"})
            if not AGENT.claim():
                return self.send(409, {"error": "busy"})
            threading.Thread(target=AGENT.run_switch, args=(mode,), daemon=True).start()
            return self.send(200, {"ok": True})
        if self.path in ("/api/report", "/api/version", "/api/update"):
            if self.path != "/api/report" and os.environ.get("BC250_OFFLINE") == "1":
                return self.send(409, {"error": "the internet is turned off (BC250_OFFLINE=1)"})
            if self.path == "/api/update" and AGENT.busy or not HELPING.acquire(blocking=False):
                return self.send(409, {"error": "busy, try again in a moment"})
            try:
                return self.send(200, {"/api/report": make_report, "/api/version": look_for_update, "/api/update": update}[self.path]())
            except (OSError, ValueError, subprocess.SubprocessError) as e:
                return self.send(502, {"error": f"{type(e).__name__}: {e}"})
            finally:
                HELPING.release()
        if self.path == "/api/report-page":  # in the user's own browser, where they're signed in
            subprocess.Popen(["xdg-open", REPORT_PAGE], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return self.send(200, {"ok": True})
        if self.path == "/api/quit":
            self.send(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        self.send(404, {"error": "not found"})


def main():
    global AGENT
    ap = argparse.ArgumentParser(description="M.O.E.'S Tav250 cartoon window (local web page).")
    ap.add_argument("--url", default=os.environ.get("BC250_AGENT_URL", "http://127.0.0.1:8088"))
    ap.add_argument("--cwd", default=os.getcwd())
    ap.add_argument("--port", type=int, default=8250)
    a = ap.parse_args()
    AGENT = GuiAgent(a.url, a.cwd)
    try:
        AGENT.get("/health")
    except Exception:
        sys.exit(f"No model server at {a.url}.")
    if os.environ.get("TAV250_NOTE"):  # the launcher had to use the backup model
        EV.emit(t="tool", text=os.environ["TAV250_NOTE"])
    sys.stdout = Out(AGENT)
    threading.Thread(target=AGENT.watch, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    srv.daemon_threads = True
    print(f"ready http://127.0.0.1:{a.port}/", file=sys.stderr, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    AGENT.save()


if __name__ == "__main__":
    main()
