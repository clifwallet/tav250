"""Offline checks for picking a model: the big ones, mini mode, what's remembered, and falling back. Stand-in servers, no GPU."""
import contextlib
import io
import os
import socket
import sys
import tempfile

T = tempfile.mkdtemp(prefix="tavmodes-")
for k in ("TAV250_ENGINE", "LLM_MODEL", "TAV250_TEST", "TAV250_LOOK", "TAV250_EYES"):
    os.environ.pop(k, None)
os.environ.update(XDG_RUNTIME_DIR=T, TAV250_MEMORY=T + "/memory.md", TAV250_CHOICE=T + "/conf/model")
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import bc250_agent as A  # noqa: E402
import modes  # noqa: E402

SERVER = r'''
import http.server, json, os, sys
T, mode = os.environ["XDG_RUNTIME_DIR"], sys.argv[1]
if mode == "house" and os.environ.get("TAV250_ENGINE") == "llama": mode = "standin"
if os.path.exists(T + "/no-" + mode):
    print("guarded: not enough memory: only 900 MiB"); sys.exit(75)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s):
        b = json.dumps({"model_path": mode + ".gguf", "n_ctx": 32768, "modalities": {"vision": os.environ.get("TAV250_LOOK") == "1" and not os.path.exists(T + "/blind")}}).encode()
        s.send_response(200); s.send_header("Content-Length", str(len(b))); s.end_headers(); s.wfile.write(b)
    def log_message(s, *a): pass
http.server.HTTPServer(("127.0.0.1", int(os.environ["LLM_PORT"])), H).serve_forever()
'''
with open(T + "/guarded", "w") as f:
    f.write(SERVER)
with open(T + "/model-server", "w") as f:
    f.write(f'#!/bin/sh\necho "$$ $1" > {T}/tav250-server\nexec {sys.executable} {T}/guarded $1\n')
os.chmod(T + "/model-server", 0o755)
for m in ("dynamic", "mini", "backup", "moonshine"):
    p = f"{T}/{m}.gguf"
    open(p, "w").close()
    os.environ[f"LLM_{m.upper()}_MODEL"] = p
modes.PREON = T + "/dynamic.gguf"  # any file that's there
modes.HERE, modes.LOG = T, T + "/log"
s = socket.socket()
s.bind(("127.0.0.1", 0))
URL = f"http://127.0.0.1:{s.getsockname()[1]}"
s.close()
bad = 0


def check(name, ok, more=""):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   {more}"))


def typed(ag, *lines):
    """What the terminal shows for these lines."""
    lines, old, out = iter([*lines, None]), A.read_message, io.StringIO()
    A.read_message = lambda: next(lines)
    try:
        with contextlib.redirect_stdout(out):
            A.chat(ag, T + "/history")
    finally:
        A.read_message = old
    return out.getvalue()


def block(m, on=True):
    p = f"{T}/no-{m}"
    open(p, "w").close() if on else os.unlink(p)


try:
    check("nothing picked yet: the default", modes.big() == modes.DEFAULT)
    modes.start(URL, "house")
    ag = A.Agent(URL, T)
    out = typed(ag, "/model")
    check("/model lists the three big ones, not mini", all(n in out for n in ("1. ", "2. ", "3. ", "on now")) and "4. " not in out and "mini" not in out, out)
    typed(ag, "/model 2")
    check("/model 2 switches and is remembered", ag.mode == "dynamic" and ag.model == "dynamic.gguf" and modes.big() == "dynamic", ag.model)
    typed(ag, "/mini")
    check("mini mode runs the small one, the pick stays", ag.model == "mini.gguf" and modes.big() == "dynamic", ag.model)
    typed(ag, "/big")
    check("/big goes back to the pick", ag.model == "dynamic.gguf", ag.model)
    typed(ag, "/moonshine", "/big")
    check("moonshine isn't remembered either", ag.model == "dynamic.gguf" and modes.big() == "dynamic")
    typed(ag, "/model 3")
    check("the backup by hand", ag.model == "backup.gguf" and modes.big() == "backup" and not modes.on_backup())
    block("dynamic")
    out = typed(ag, "/model 2")
    check("one that won't start: the old one comes back, says so, pick unchanged", ag.model == "backup.gguf" and "wouldn't start" in out and modes.big() == "backup", out)
    block("dynamic", False)
    check("a number that isn't there", "no model 9" in typed(ag, "/model 9"))
    typed(ag, "/model 2")
    block("dynamic")
    modes.stop(modes.running()[0])
    with open(modes.LOG, "w") as f:
        f.write("guarded: only 500 MiB of memory left\n")
    back, note = modes.revive(URL, "dynamic")
    ag.look_up_model()
    check("dynamic stopped for memory: the backup takes over", back and "lighter backup" in note and ag.model == "backup.gguf" and modes.big() == "dynamic", (back, note, ag.model))
    block("dynamic", False)
    typed(ag, "/model 2")
    check("and it can be picked again", ag.model == "dynamic.gguf", ag.model)
    block("house")
    typed(ag, "/model 1")
    check("house won't fit: its stand-in runs", ag.model == "standin.gguf" and modes.on_backup(), ag.model)
    block("house", False)
    typed(ag, "/model 1")
    check("picking house again tries the real one", ag.model == "house.gguf" and not modes.on_backup(), ag.model)
    typed(ag, "/model 2")
    check("no eyes on this PC: can't look", not ag.can_see())
    open(f"{T}/{modes.EYES['dynamic']}", "w").close()
    pid = modes.running()[0]
    check("eyes stay on the SSD until a picture comes", ag.can_see() and not ag.sees)
    ag.stream = lambda tools: A.Reply()
    ag.session = T  # its own folder: tests that start in the same second would share one
    PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
    with contextlib.redirect_stdout(io.StringIO()):
        ag.turn("hi")
    check("text alone doesn't fetch them", modes.running()[0] == pid and not ag.sees)
    with contextlib.redirect_stdout(io.StringIO()):
        ag.turn("whats this", [PNG])
    check("the first picture fetches them, same model", ag.sees and ag.mode == "dynamic" and modes.running()[0] != pid and any(m.get("pictures") for m in ag.messages))
    pid = modes.running()[0]
    with contextlib.redirect_stdout(io.StringIO()):
        ag.turn("and this", [PNG])
    check("the second picture doesn't load anything", modes.running()[0] == pid)
    typed(ag, "/clear", "/mini", "/model 2")
    check("a new conversation: the next model starts without them", not ag.sees)
    open(T + "/blind", "w").close()
    n, out = len(ag.messages), io.StringIO()
    with contextlib.redirect_stdout(out):
        ag.turn("whats this", [PNG])
    check("no memory for them: he says so and doesn't guess", "enough free memory for my eyes" in out.getvalue() and len(ag.messages) == n, out.getvalue())
    os.unlink(T + "/blind")
    modes.forget_pictures()
    del ag.stream
    os.unlink(os.environ["LLM_DYNAMIC_MODEL"])
    check("the picked model was deleted: the launcher gets another", modes.big() == "house")
    typed(ag, "/model 1")
    out = typed(ag, "/model 2")
    check("not on this PC: says how to get it, nothing stops", "get-model" in out and ag.model == "house.gguf" and modes.healthy(URL), out)
    with open(modes.CHOICE, "w") as f:
        f.write("rm -rf\n")
    check("nonsense in the settings file is ignored", modes.big() in modes.BIG)
finally:
    if modes.running()[0]:
        modes.stop(modes.running()[0])
print("all ok" if not bad else f"{bad} FAILED")
sys.exit(bool(bad))
