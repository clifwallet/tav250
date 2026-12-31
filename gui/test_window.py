"""Offline checks for the window's server, and for what the model's Python can reach. No model, no GPU, no browser."""
import base64
import contextlib
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
T = os.path.realpath(tempfile.mkdtemp(prefix="tavwindow-", dir=os.path.expanduser("~/.cache") if os.path.isdir(os.path.expanduser("~/.cache")) else None))
# A pretend home behind a link, as on systems where /home is a link to /var/home.
os.makedirs(T + "/var/u/.ssh")
os.makedirs(T + "/var/u/project")
os.symlink("var", T + "/home")
os.environ.update(HOME=T + "/home/u", XDG_RUNTIME_DIR=T, TAV250_TEST="1", TAV250_MEMORY=T + "/memory.md", FAKE_API_KEY="s3cret")
sys.path.insert(0, HERE)
import server as S  # noqa: E402
A = S.A
URL = "http://127.0.0.1:9"  # nothing answers there
bad = 0


def check(name, ok, more=""):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   {more}"))


def put(path, text):
    with open(path, "w") as f:
        f.write(text)


def quiet(f, *a):
    with contextlib.redirect_stdout(io.StringIO()):
        return f(*a)


# ---- the sandbox for the model's Python
P, home = T + "/var/u/project", T + "/var/u"
put(home + "/.ssh/id_rsa", "KEYDATA")
put(home + "/mine.txt", "ORIGINAL")
put(P + "/.env", "PASSWORD=x\n")
put(P + "/a.txt", "PASSWORD in a plain file\n")
ag = A.Agent(URL, P)
if ag.jail:
    py = lambda code, a=ag: quiet(a.t_python, code)  # noqa: E731
    for name in ("_run.py", "transcript.json", "paste1.txt"):
        py(f"import os\np = {ag.session!r} + '/{name}'\ntry: os.remove(p)\nexcept OSError: pass\nos.symlink({home + '/mine.txt'!r}, p)")
    py("print('from the model')")
    ag.save()
    quiet(ag.save_paste, "x\n" * 2000)
    with open(home + "/mine.txt") as f:
        check("Python can't plant a link that changes a file outside", f.read() == "ORIGINAL")
    check("Python can still use its own work folder", "7" in py("open('/tmp/x','w').write('7'); import os\nopen(os.environ['HOME'] + '/y', 'w').write('7')\nprint(open(os.environ['HOME'] + '/y').read())"))
    check("Python reads the project", "plain file" in py("print(open('a.txt').read())"))
    check("Python can't read the project's .env", "Permission" in py("print(open('.env').read())"))
    check("Python doesn't get keys from the environment", "s3cret" not in py("import os; print(dict(os.environ))"))
    whole = A.Agent(URL, T + "/home/u")  # the whole home as the project
    check("a home behind a link stays hidden", "KEYDATA" not in py(f"print(open({home + '/.ssh/id_rsa'!r}).read())", whole))
    check("a home behind a link isn't copied as a project", whole.folder_files() is None)
else:
    print("skip the sandbox checks: bubblewrap is missing")
found = quiet(ag.t_search, "PASSWORD")
put(P + "/server.pem", "PASSWORD=pem\n")
check("search leaves keys out and says so", "plain file" in found and "=pem" not in quiet(ag.t_search, "PASSWORD") and "left out" in quiet(ag.t_search, "PASSWORD"))

shown = io.StringIO()
with contextlib.redirect_stdout(shown):
    ag.tool("read_file", {"path": "a\n$ ls\x1b]0;x\x07"})
check("a path can't pass for a command or send terminal codes", shown.getvalue().count("\n") == 1 and "\x1b" not in shown.getvalue().replace(A.RST, "").replace(A.CYAN or "\0", ""))
long = "".join(f"line {i}\n" for i in range(1000))
with contextlib.redirect_stdout(shown):
    ag.show_diff("", long, "x")
check("the window shows a long change in full", "line 999" in shown.getvalue())

# ---- a conversation that Stop cut in the middle of two tool calls
ag.messages = [{"role": "system", "content": ""}, {"role": "user", "content": "x"},
               {"role": "assistant", "content": "", "tool_calls": [{"id": "a"}, {"id": "b"}]}, {"role": "tool", "tool_call_id": "a", "content": "1"}]
ag.mend()
check("a call without a result gets one", [m.get("tool_call_id") for m in ag.messages[3:]] == ["a", "b"])

# ---- the server
S.AGENT = G = S.GuiAgent(URL, P)
S.sys.stdout, out = S.Out(G), sys.stdout
sys.stdout = out
srv = S.ThreadingHTTPServer(("127.0.0.1", 0), S.Handler)
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_port


def ask(path, body=None, **headers):
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=None if body is None else json.dumps(body).encode(), headers=headers)
    try:
        with urllib.request.urlopen(r, timeout=5) as a:
            return a.status
    except urllib.error.HTTPError as e:
        return e.code


def events(last=None):
    """What a page that connects now is sent."""
    with socket.create_connection(("127.0.0.1", PORT)) as c:
        c.settimeout(0.7)
        c.sendall(f"GET /api/events HTTP/1.1\r\nHost: 127.0.0.1:{PORT}\r\n{f'Last-Event-ID: {last}' + chr(13) + chr(10) if last is not None else ''}\r\n".encode())
        got = b""
        with contextlib.suppress(TimeoutError):
            while True:
                part = c.recv(65536)
                if not part:
                    break
                got += part
    return [json.loads(ln[6:]) for ln in got.decode().splitlines() if ln.startswith("data: ")]


check("another website can't give orders", ask("/api/clear", {}, Origin="https://evil.example") == 403)
check("another name for this PC is refused", ask("/api/info", None, Host="evil.example") == 403)
check("text that isn't text is refused", ask("/api/send", {"text": 5}) == 400)

ran = []
closing = threading.Event()
G.run_turn = lambda *a: (ran.append(1), closing.wait(30), setattr(G, "busy", False))
codes = []
ts = [threading.Thread(target=lambda: codes.append(ask("/api/send", {"text": "hi"}))) for _ in range(12)]
[t.start() for t in ts]
[t.join() for t in ts]
closing.set()
check("many clicks at once start one answer", len(ran) == 1 and sorted(codes) == [200] + [409] * 11, codes)
time.sleep(0.2)
del G.run_turn

for i in range(5):
    S.EV.emit(t="tool", text=str(i))
all_ = events()
check("a new page gets everything", [e["text"] for e in all_ if e["t"] == "tool"] == list("01234"))
check("a page that lost its connection gets only the rest", [e["text"] for e in events(all_[2]["n"])] == ["3", "4"])
S.EV.emit(t="user", text="look", pics=["data:image/png;base64," + base64.b64encode(b"x" * 1_000_000).decode()])
check("a fresh tab is allowed", ask("/api/clear", {}) == 200)
check("a fresh tab lets go of old pictures", len(json.dumps(S.EV.items)) < 1000)
S.EV.emit(t="tool", text="after")
check("the page carries on after a fresh tab", [e["t"] for e in events(all_[-1]["n"])] == ["clear", "tool"] and [e["t"] for e in events()] == ["clear", "tool"])

# ---- Stop: ends the running command, not the model server (which is this program's child after a switch)
model = subprocess.Popen(["sleep", "60"], start_new_session=True)
done = []


def work():
    try:
        done.append(quiet(A.run_proc, ["sleep", "50"], P, 60))
        time.sleep(0.1)
    except KeyboardInterrupt:
        done.append("stopped")


G.busy, G.worker = True, threading.Thread(target=work, daemon=True)
G.worker.start()
time.sleep(0.5)
cmd = list(A.RUNNING)
G.stop()
G.worker.join(1.5)
check("Stop ends the command", len(cmd) == 1 and not os.path.exists(f"/proc/{cmd[0]}") and "stopped" in str(done), done)
try:
    G.stream(None)
    went_on = True
except KeyboardInterrupt:
    went_on = False
check("after Stop he doesn't start another answer", not went_on)
check("Stop leaves the model server alone", model.poll() is None)
model.kill()

srv.shutdown()
subprocess.run(["rm", "-rf", T])
print("all ok" if not bad else f"{bad} FAILED")
sys.exit(bool(bad))
