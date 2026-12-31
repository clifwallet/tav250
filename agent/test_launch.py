"""Offline checks from the first Bazzite test (2026-12-28): the launcher, the memory guard, and what happens after a No.
Uses stand-in models and folders, no GPU. Run: python3 agent/test_launch.py"""
import contextlib
import io
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.realpath(__file__))
T = tempfile.mkdtemp(prefix="tavtest-")
os.environ.update(TAV250_MEMORY=T + "/memory.md")
sys.path.insert(0, HERE)
import bc250_agent as A  # noqa: E402

bad = 0


def check(name, ok, more=""):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   {more}"))


def until(f, s=8):
    end = time.time() + s
    while time.time() < end:
        if f():
            return True
        time.sleep(0.1)
    return False


# ---- after a No
class Rep:
    interrupted = lost = False
    error, reasoning, timings = None, "", None

    def __init__(self, content="", calls=()):
        self.content = content
        self.calls = [{"id": f"c{i}", "name": n, "args": a, "raw": json.dumps(a)} for i, (n, a) in enumerate(calls)]


def talk(replies, answers, unattended=False):
    """One message with a scripted model and a scripted user: (questions asked, tools offered each time, messages, screen)."""
    ag = A.Agent("http://127.0.0.1:9", T, unattended=unattended)
    replies, answers, asked, offered = iter(replies), iter(answers), [], []

    def stream(tools):
        offered.append(bool(tools))
        return next(replies)

    def ask(q):
        asked.append(q)
        return next(answers)
    ag.stream = stream
    if not unattended:
        ag.ask = ask
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        ag.turn("make a file")
    return asked, offered, ag.messages, out.getvalue()


W, W2 = ("write_file", {"path": T + "/x.txt", "content": "hi"}), ("run", {"command": f"echo hi > {T}/x.txt"})
asked, offered, msgs, _ = talk([Rep(calls=[W]), Rep("OK. What would you like instead?")], [(False, "")])
check("a plain No: no tools for the rest of the turn", len(asked) == 1 and offered == [True, False] and msgs[-1]["content"].startswith("OK."), (asked, offered))
asked, _, msgs, _ = talk([Rep(calls=[W, W2]), Rep("OK.")], [(False, "")])
check("two steps at once: a No to the first skips the second", len(asked) == 1 and "Not run" in msgs[-3]["content"], asked)
asked, offered, msgs, out = talk([Rep(calls=[W]), Rep(), Rep()], [(False, "")])
check("a No, then nothing to say: he still answers", offered == [True, False, False] and "didn't do that" in out and msgs[-1]["role"] == "assistant", offered)
_, _, _, out = talk([Rep(calls=[W]), Rep(f"```python\nopen('{T}/x.txt','w').write('hi')\n```")], [(False, "")])
check("code in the reply after a No isn't run", "ran the Python" not in out)
check("nothing was written", not os.path.exists(T + "/x.txt"))
asked, offered, _, _ = talk([Rep(calls=[W]), Rep(calls=[W]), Rep("Done.")], [(False, "call it y"), (True, "")])
check("'do this instead' keeps his tools", len(asked) == 2 and offered == [True, True, True] and os.path.exists(T + "/x.txt"))
_, offered, _, _ = talk([Rep(calls=[W]), Rep("I can't.")], [], unattended=True)
check("with nobody there, look-only tools stay", offered == [True, True])

# ---- a look-only command that hangs
seen, real = [], A.run_proc
A.run_proc = lambda c, d, t, **k: seen.append(t) or (0, "")
ag = A.Agent("http://127.0.0.1:9", T)
with contextlib.redirect_stdout(io.StringIO()):
    ag.t_run("bluetoothctl show")
    ag.t_run("journalctl -b -n 5")
A.run_proc = real
check("bluetoothctl gets 8 s, the rest their normal time", seen == [8, 120], seen)

# ---- long pastes
def pasted(n_ctx, before, size):
    ag = A.Agent("http://127.0.0.1:9", T)
    ag.n_ctx = n_ctx
    for i in range(before):
        ag.messages += [{"role": "user", "content": "q" * 3000}, {"role": "assistant", "content": "a" * 3000}]
    sent = []
    ag.stream = lambda tools: sent.append(json.dumps(ag.messages)) or Rep("fine")
    with contextlib.redirect_stdout(io.StringIO()):
        ag.turn("What is this?\n" + "\n".join("line %d of the paste" % i for i in range(size)))
    return len(sent[0]) / 3, sent[0]


tokens, sent = pasted(24576, 9, 1300)
check("a long paste late in a chat fits, and is whole", tokens < 24576 * 0.8 and "line 1299" in sent and "line 650 " in sent, tokens)
tokens, sent = pasted(24576, 0, 9000)
check("a huge paste: both ends shown, the rest in a file", tokens < 24576 * 0.8 and "line 1 " in sent and "line 8999" in sent and "left out here" in sent, tokens)

# ---- the memory guard
G = [sys.executable, HERE + "/guarded"]
S = T + "/slices"
for n in ("app", "session", "background"):
    os.makedirs(f"{S}/{n}.slice")
    open(f"{S}/{n}.slice/memory.reclaim", "w").close()


def guard(*args, **env):
    t = time.time()
    r = subprocess.run([*G, *args], capture_output=True, text=True, env=dict(os.environ, TAV250_SLICES=S, **env), timeout=20)
    return r.returncode, r.stderr, time.time() - t


def asked_linux():
    return any(os.path.getsize(f"{S}/{n}.slice/memory.reclaim") for n in ("app", "session", "background"))


code, err, _ = guard("--need", "10", "true")
check("enough memory: starts, nothing squeezed", code == 0 and not asked_linux(), err)
code, err, took = guard("--need", "9999999", "touch", T + "/ran")
check("not enough: says so at once, never starts it", code == 75 and "not enough free memory" in err and took < 5 and not os.path.exists(T + "/ran"), err)
check("and asked Linux to move idle programs first", asked_linux())
r = subprocess.run([*G, "--need", "9999999", "--slim", "10", "--ctx 5 -x", "echo", "started"], capture_output=True, text=True, env=dict(os.environ, TAV250_SLICES=S))
check("only the smaller settings fit: uses them", r.stdout == "started --ctx 5 -x\n" and "smaller settings" in r.stderr, r.stdout + r.stderr)
r = subprocess.run([*G, "--need", "9999999", "--slim", "10", "!--eyes -x", "echo", "started", "--eyes", "file", "end"], capture_output=True, text=True, env=dict(os.environ, TAV250_SLICES=S))
check("short of memory: an option can be left out", r.stdout.strip() == "started end -x", r.stdout)
r = subprocess.run([*G, "--need", "10", "--slim", "5", "--ctx 5", "echo", "started"], capture_output=True, text=True)
check("room for the full settings: uses those", r.stdout == "started\n", r.stdout)
r = subprocess.run([*G, "echo", "started"], capture_output=True, text=True, env=dict(os.environ, TAV250_OWNER="999999999"))
check("Tav already gone: no model is started", r.stdout == "" and "isn't started" in r.stderr, r.stderr)
shutil.rmtree(S)
code, err, _ = guard("--need", "9999999", "true")
check("a system without that switch: same answer", code == 75 and "not enough" in err, err)
owner = subprocess.Popen(["sleep", "60"])
g = subprocess.Popen([*G, "sleep", "61"], env=dict(os.environ, TAV250_OWNER=str(owner.pid)), stderr=subprocess.DEVNULL)
time.sleep(1.5)
alive = g.poll() is None
owner.kill()
owner.wait()
check("the model stops when Tav is gone, even if he was killed", alive and until(lambda: g.poll() is not None))

# ---- the launcher
L = T + "/agent"
os.makedirs(L)
shutil.copy(HERE + "/bc250-agent", L)
shutil.copy(HERE + "/guarded", L)
shutil.copy(HERE + "/door.py", L)
with open(L + "/bc250_agent.py", "w") as f:  # stands in for the agent
    f.write("import os, time\nprint('AGENT', os.environ.get('TAV250_ENGINE'), os.environ.get('TAV250_NOTE'), flush=True)\ntime.sleep(float(os.environ.get('STAY', 0)))\n")
with open(L + "/fake.py", "w") as f:
    f.write('''
import http.server, os, sys, threading, time
main = os.environ.get("TAV250_ENGINE") != "llama"
print("p36 main" if main else "backup", flush=True)
time.sleep(float(os.environ.get("LOAD", 0)))
if main and os.environ.get("MAIN") == "nofit" or os.environ.get("BOTH"): print("guarded: not enough free memory", flush=True); sys.exit(75)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s): s.send_response(200); s.end_headers()
    def log_message(s, *a): pass
if main and os.environ.get("MAIN") == "dies":
    def die(): time.sleep(.6); print("guarded: only 5 MiB of memory left", flush=True); os._exit(75)
    threading.Thread(target=die).start()
http.server.HTTPServer(("127.0.0.1", int(os.environ["LLM_PORT"])), H).serve_forever()
''')
with open(L + "/model-server", "w") as f:
    f.write(f'#!/bin/bash\necho "$$ $1" > "$XDG_RUNTIME_DIR/tav250-server"\nexec {sys.executable} {L}/guarded {sys.executable} {L}/fake.py\n')
os.chmod(L + "/model-server", 0o755)


class Launch:
    def __init__(self, **env):
        self.run = tempfile.mkdtemp(prefix="run", dir=T)
        os.makedirs(self.run + "/.cache")
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.port = s.getsockname()[1]
        s.close()
        self.env = {k: v for k, v in os.environ.items() if k not in ("TAV250_ENGINE", "TAV250_NOTE")}
        self.env.update(HOME=self.run, XDG_RUNTIME_DIR=self.run, LLM_PORT=str(self.port), TAV250_TEST="1", BC250_PLAIN="1", **env)
        self.p = self.again()

    def again(self):
        return subprocess.Popen([L + "/bc250-agent"], env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def out(self):
        return self.p.communicate(timeout=25)[0]

    def left(self):
        with socket.socket() as s:
            return s.connect_ex(("127.0.0.1", self.port)) == 0

    def server(self):
        with contextlib.suppress(OSError, ValueError, IndexError):
            pid = int(open(self.run + "/tav250-server").read().split()[0])
            os.kill(pid, 0)
            return pid


def second_click():
    swap = Launch(MAIN="nofit", LOAD="1.5", STAY="4")
    until(swap.server)
    second = swap.again()
    o = second.communicate(timeout=25)[0]
    check("second click while he changes to the backup: waits, no wrong error", "already opening" in o and "AGENT" in o and "Another program" not in o, o)
    swap.out()
    check("the state file is gone after closing", until(lambda: not os.path.exists(swap.run + "/tav250-server")))



def window_twice():
    # ---- the window, clicked twice, with a stand-in for Firefox
    os.makedirs(T + "/gui")
    with open(T + "/gui/server.py", "w") as f:
        f.write("""import http.server, sys
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(s): s.send_response(200); s.end_headers()
    def log_message(s, *a): pass
http.server.HTTPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), H).serve_forever()
""")
    os.makedirs(T + "/bin")
    with open(T + "/bin/firefox", "w") as f:
        f.write(f"#!/bin/sh\necho opened >> {T}/windows\nsleep 1\n")
    os.chmod(T + "/bin/firefox", 0o755)
    w = Launch(LOAD="2")
    w.p.kill()
    w.p.wait()
    until(lambda: not w.server())
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    w.env.update(PATH=T + "/bin:" + w.env["PATH"], TAV_PORT=str(s.getsockname()[1]))
    s.close()
    click = lambda: subprocess.Popen([L + "/bc250-agent", "--gui", T], env=w.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)  # noqa: E731
    one = click()
    time.sleep(1)
    two = click()
    said = two.communicate(timeout=5)[0]
    one.communicate(timeout=20)
    count = open(T + "/windows").read().count("opened")
    check("window clicked twice while loading: one window, the second click just says so", count == 1 and "already open" in said, (count, said))
    time.sleep(0.3)
    click().communicate(timeout=20)
    check("and he opens again after closing", open(T + "/windows").read().count("opened") == 2)



side = [threading.Thread(target=f) for f in (second_click, window_twice)]  # these mostly wait, so they run beside the rest
for t in side:
    t.start()
ok, nofit, dies, both, slow = Launch(STAY="1"), Launch(MAIN="nofit"), Launch(MAIN="dies"), Launch(BOTH="1"), Launch(LOAD="4")
o = ok.out()
check("normal start and close: nothing left running", "AGENT None None" in o and until(lambda: not ok.left()), o)
o = nofit.out()
check("main model won't fit: straight to the backup, and says why", "AGENT llama There isn't enough free memory" in o, o)
o = dies.out()
check("main model dies right after 'ready': the backup steps in", "AGENT llama There isn't enough free memory" in o, o)
o = both.out()
check("neither starts: says so, nothing left", "Neither model would start" in o and "AGENT" not in o and both.p.returncode == 1 and until(lambda: not both.server()), o)
o = slow.out()
check("a slow disk: he waits", "AGENT None None" in o, o)
# ---- the window: a model stopped while he's idle comes back by itself
sys.path.insert(0, os.path.join(HERE, "..", "gui"))
import server as GUI  # noqa: E402
g = GUI.GuiAgent("http://127.0.0.1:9", T)
g.busy = True
calls = []
A.modes.running, A.modes.died, A.modes.revive = lambda: (None, None), lambda u, known=None: None if calls else "house", lambda u, m: calls.append(m) or (True, "On the backup.")
GUI.threading.Thread(target=g.watch, daemon=True).start()
time.sleep(2.5)
quiet_while_busy = not calls
g.busy = False
check("the window loads another model by itself, but never while he's working",
      quiet_while_busy and until(lambda: any(e.get("t") == "mode" and "On the backup" in e["line"] for e in GUI.EV.items)) and calls == ["house"], calls)
check("the backup is named as such", (setattr(g, "model", "Qwen3.6-35B-A3B-UD-IQ1_M.gguf"), g.label())[1].startswith("Qwen3.6-35B-A3B-UD-IQ1_M"))
killed, early = Launch(STAY="30"), Launch(LOAD="30")
up = until(killed.left)
killed.p.send_signal(signal.SIGKILL)
killed.p.wait()
check("launcher killed hard: the model stops too", up and until(lambda: not killed.server()))
up = until(early.server)
early.p.terminate()
check("closed while loading: the model stops too", up and until(lambda: not early.server(), 12))
for t in side:
    t.join()
subprocess.run(["pkill", "-f", T + "/agent/"], check=False)
shutil.rmtree(T, ignore_errors=True)
print("all ok" if not bad else f"{bad} FAILED")
sys.exit(bool(bad))
