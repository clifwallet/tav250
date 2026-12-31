"""Offline checks for the model server's password (door.py). Stand-in servers, no GPU. Run: python3 agent/test_door.py"""
import http.server
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.realpath(__file__))
T = tempfile.mkdtemp(prefix="tavdoor-")
KEY = T + "/conf/server-key"
os.environ.update(TAV250_KEY_FILE=KEY, TAV250_MEMORY=T + "/memory.md")
sys.path.insert(0, HERE)
import bc250_agent as A  # noqa: E402
import door  # noqa: E402
import modes  # noqa: E402
import safety as S  # noqa: E402

bad = 0


def check(name, ok, more=""):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   {more}"))


# ---- the file
os.umask(0)
runs = [subprocess.Popen([sys.executable, HERE + "/door.py", "make"], stdout=subprocess.PIPE, text=True) for _ in range(8)]
said = [p.communicate()[0].strip() for p in runs]
first = door.key()
check("the password is made once, also with many starts at once", said == [KEY] * 8 and len(first) == 64 and os.listdir(T + "/conf") == ["server-key"], said)
check("only this user can read it", stat.S_IMODE(os.stat(KEY).st_mode) == 0o600)
os.chmod(KEY, 0o644)
door.make()
check("a file others could read is closed again, with the same password", stat.S_IMODE(os.stat(KEY).st_mode) == 0o600 and door.key() == first)
open(KEY, "w").close()
door.make()
check("an empty file gets a new password", len(door.key()) == 64 and door.key() != first)
check("he can't read it without asking", S.is_private("~/.config/tav250/server-key"))
check("its place isn't passed on to commands", "TAV250_KEY_FILE" not in S.clean_env())

# ---- the server
seen = []


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        seen.append(self.headers.get("Authorization"))
        ok = self.path == "/health" or seen[-1] == "Bearer " + door.key()
        b = json.dumps({"model_path": "x.gguf", "n_ctx": 32768}).encode()
        self.send_response(200 if ok else 401)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        ok = self.headers.get("Authorization") == "Bearer " + door.key()
        self.send_response(200 if ok else 401)
        self.end_headers()
        if ok:
            self.wfile.write(b'data: {"choices": [{"delta": {"content": "hello"}, "finish_reason": "stop"}]}\n\ndata: [DONE]\n\n')

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_port
URL = f"http://127.0.0.1:{PORT}"
try:
    urllib.request.urlopen(URL + "/props", timeout=5)
    code = 200
except urllib.error.HTTPError as e:
    code = e.code
ag = A.Agent(URL, T, unattended=True)
ag.messages.append({"role": "user", "content": "hi"})
r = ag.stream(None)
check("Tav gets in, a program without the password doesn't", code == 401 and ag.n_ctx == 32768 and r.content == "hello", (code, r.error))
check("a healthy server is seen as healthy", modes.healthy(URL))

# ---- somebody else's program on the port
real, before = os.getuid, len(seen)
os.getuid = lambda: real() + 1  # now the server above looks like another user's
try:
    r = ag.stream(None)
    check("he doesn't talk to another user's program on the model's port", "another user's program" in (r.error or "") and not modes.healthy(URL) and len(seen) == before, r.error)
finally:
    os.getuid = real
check("the launcher's check agrees about our own", subprocess.run([sys.executable, HERE + "/door.py", "mine", str(PORT)]).returncode == 0)

# ---- both engines are started with it
os.makedirs(T + "/preon/x")
os.makedirs(T + "/pm")
open(T + "/pm/bcq.json", "w").close()
open(T + "/m.gguf", "w").close()
for f in ("/preon/p36-server", "/llama"):
    with open(T + f, "w") as out:
        out.write('#!/bin/sh\necho "ARGS $*"\n')
    os.chmod(T + f, 0o755)
env = dict(os.environ, XDG_RUNTIME_DIR=T, TAV250_PREON=T + "/preon", TAV250_PREON_MODEL=T + "/pm", LLAMA_SERVER=T + "/llama", LLM_MEM_NEED="1", LLM_MEM_FLOOR="1",
           TAV250_SQUEEZE="0", **{f"LLM_{m}_MODEL": T + "/m.gguf" for m in ("BACKUP", "DYNAMIC", "MINI", "MOONSHINE")})
for k in ("LLM_MODEL", "TAV250_ENGINE", "TAV250_OWNER"):
    env.pop(k, None)
for mode in ("house", "dynamic", "backup", "mini", "moonshine"):
    out = subprocess.run([HERE + "/model-server", mode], env=env, capture_output=True, text=True, timeout=20).stdout
    check(f"{mode} starts with the password, which isn't on its command line", f"--api-key-file {KEY}" in out and door.key() not in out, out)

srv.shutdown()
subprocess.run(["rm", "-rf", T])
print("all ok" if not bad else f"{bad} FAILED")
sys.exit(bool(bad))
