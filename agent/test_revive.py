"""Offline check: the agent restarts its model server when the memory guard stops it. Uses stand-in servers, no GPU."""
import contextlib
import io
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time

T = tempfile.mkdtemp()
os.environ.update(XDG_RUNTIME_DIR=T, TAV250_MEMORY=T + "/memory.md", HOME_REAL=os.path.expanduser("~"))
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import bc250_agent as A  # noqa: E402
import modes  # noqa: E402

FAKE = r'''
import http.server, json, os, sys
T, big = os.environ["XDG_RUNTIME_DIR"], os.environ.get("TAV250_ENGINE") != "llama"
if big and os.path.exists(T + "/toobig") or os.path.exists(T + "/broken"):
    print("guarded: only 500 MiB of memory left"); sys.exit(75)
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def do_GET(s):
        b = json.dumps({"model_path": "x", "model_alias": "Big-BCQ" if big else "Small.gguf", "n_ctx": 32768}).encode()
        s.send_response(200); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    def do_POST(s):
        s.rfile.read(int(s.headers["Content-Length"]))
        s.send_response(200); s.send_header("Transfer-Encoding", "chunked"); s.end_headers()
        def put(x):
            x = f"data: {x}\n\n".encode(); s.wfile.write(b"%x\r\n%s\r\n" % (len(x), x)); s.wfile.flush()
        put(json.dumps({"choices": [{"delta": {"content": "hello "}}]}))
        if os.path.exists(T + "/die"):
            os.unlink(T + "/die"); os._exit(9)
        put(json.dumps({"choices": [{"delta": {"content": "moe"}}]})); put("[DONE]"); s.wfile.write(b"0\r\n\r\n")
    def log_message(s, *a): pass
http.server.HTTPServer(("127.0.0.1", int(os.environ["LLM_PORT"])), H).serve_forever()
'''
open(T + "/guarded", "w").write(FAKE)
with open(T + "/model-server", "w") as f:
    f.write(f'#!/bin/sh\necho "$$ $1" > {T}/tav250-server\nexec {sys.executable} {T}/guarded\n')
os.chmod(T + "/model-server", 0o755)
modes.HERE, modes.LOG = T, T + "/log"
s = socket.socket(); s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]; s.close()
URL, bad = f"http://127.0.0.1:{PORT}", 0


def check(name, ok, *_):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + name)


def ask(ag):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        ag.turn("hi")
    return out.getvalue()


def flag(n):
    open(f"{T}/{n}", "w").close()


try:
    modes.start(URL, "house")
    ag = A.Agent(URL, T)
    check("normal answer", ag.messages is not None and "hello moe" in ask(ag))
    first = modes.running()[0]
    flag("die")
    out = ask(ag)
    check("dies mid-answer: restarted and answered", "starting it again" in out and ag.messages[-1]["content"] == "hello moe" and modes.running()[0] not in (None, first))
    os.kill(modes.running()[0], signal.SIGKILL)
    out = ask(ag)
    check("already dead when asked: restarted and answered", "starting it again" in out and ag.messages[-1]["content"] == "hello moe")
    check("the question isn't doubled", [m["role"] for m in ag.messages] == ["system"] + ["user", "assistant"] * 3)
    os.kill(modes.running()[0], signal.SIGKILL); flag("toobig")
    out = ask(ag)
    check("big model won't fit: the lighter one takes over", "lighter backup" in out and ag.model == "Small.gguf" or "Small" in ag.model)
    os.environ.pop("TAV250_ENGINE", None)
    os.kill(modes.running()[0], signal.SIGKILL); flag("broken")
    t = time.time(); out = ask(ag)
    check("nothing starts: says so once and stops", "couldn't start the model again" in out and "close the browser" in out and time.time() - t < 20)
    check("the unanswered question is dropped", ag.messages[-1]["role"] == "assistant")
    os.unlink(T + "/broken")
    os.unlink(T + "/tav250-server")
    ag.mode = "house"
    out = ask(ag)
    check("another Tav stopped it and cleaned up: loaded again", "starting it again" in out and ag.messages[-1]["content"] == "hello moe", out)
    before = modes.running()
    os.environ["LLM_MOONSHINE_MODEL"] = T + "/none-00001-of-00002.gguf"
    now, why = modes.switch(URL, "moonshine")
    check("Moonshine not installed: says how to get it, the running model stays", now == before[1] and "get-moonshine" in why and modes.running() == before and modes.healthy(URL))
    modes.stop(modes.running()[0])
    os.unlink(T + "/tav250-server")
    ag.mode = None  # what it is when the server was never ours
    out = ask(ag)
    check("a server that isn't ours is never started", "starting it again" not in out and "isn't running" in out)
finally:
    pid = modes.running()[0]
    if pid:
        modes.stop(pid)
print("all ok" if not bad else f"{bad} FAILED")
sys.exit(bool(bad))
