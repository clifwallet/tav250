"""Switch the bar between the house model and moonshine (the abliterated one). Only one fits in memory, so a switch
stops the running model server and starts the other; if the new one won't start, the old one comes back."""
import os
import signal
import subprocess
import time
import urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
STATE = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "tav250-server")
LOG = os.path.expanduser("~/.cache/llm-agent-server.log")
MOONSHINE = "~/models/qwen4-heretic-v3/Qwen4-35B-A3B-Uncensored-Heretic-v3-GSQ-RCO-IQ2_S-00001-of-00002.gguf"
NAMES = {"house": "the house model", "moonshine": "moonshine"}


def missing(mode):
    """What to say if this mode's model isn't on this PC, or None. Asked first, so the running model isn't stopped for nothing."""
    first = os.environ.get("LLM_MOONSHINE_MODEL") or os.path.expanduser(MOONSHINE)
    if mode != "moonshine" or all(os.path.isfile(f) for f in (first, first.replace("-00001-of-", "-00002-of-"))):
        return None
    return f"The Moonshine model isn't on this PC yet. To get it (24 GB), run this in a terminal: {os.path.join(HERE, 'get-moonshine')}"


def running():
    """(pid, mode) of the model server this bar started, or (None, None)."""
    try:
        with open(STATE) as f:
            pid, mode = f.read().split()
        with open(f"/proc/{int(pid)}/cmdline", "rb") as f:
            if b"guarded" in f.read():  # empty for a dead one that nobody has cleaned up yet
                return int(pid), mode
    except (OSError, ValueError):
        pass
    return None, None


def died(url, known=None):
    """The mode of the model server this bar started, if that server is gone (usually the memory guard stopped it).
    known: the mode it had when we last looked; needed when another Tav stopped it and cleaned up after itself."""
    try:
        with open(STATE) as f:
            mode = f.read().split()[1]
    except (OSError, IndexError):
        mode = known
    end = time.time() + 3
    while time.time() < end:  # the guard takes a moment to close after its model
        if running()[0] is None:
            return None if mode not in NAMES or healthy(url) else mode
        time.sleep(0.2)
    return None


def out_of_memory():
    """Did the memory guard stop the last model?"""
    try:
        with open(LOG, errors="replace") as f:
            return "guarded: only" in f.read()[-2000:]
    except OSError:
        return False


def revive(url, mode):
    """Start it again. Returns (running, note): house falls back to the lighter Qwen3.6 if the big one didn't fit."""
    problem = "not enough free memory"
    if not (mode == "house" and os.environ.get("TAV250_ENGINE") != "llama" and out_of_memory()):
        try:
            start(url, mode)
            return True, ""
        except (RuntimeError, OSError) as e:
            problem = str(e)
    if mode == "house" and os.environ.get("TAV250_ENGINE") != "llama":
        os.environ["TAV250_ENGINE"] = "llama"
        try:
            start(url, mode)
            return True, "Memory is tight, so I'm on the lighter backup model until you reopen me."
        except (RuntimeError, OSError) as e:
            problem = str(e)
            del os.environ["TAV250_ENGINE"]
    return False, problem


def healthy(url):
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/health", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def stop(pid, wait=30):
    os.kill(pid, signal.SIGTERM)
    end = time.time() + wait
    while time.time() < end:
        try:
            if os.waitpid(pid, os.WNOHANG)[0]:
                return
        except ChildProcessError:  # the launcher started it, not us
            if not os.path.exists(f"/proc/{pid}") or open(f"/proc/{pid}/stat").read().rsplit(")", 1)[1].split()[0] == "Z":
                return
        time.sleep(0.2)
    raise RuntimeError("the model server didn't stop")


def start(url, mode, wait=900):  # a USB 2 stick or a hard disk needs minutes for 24 GB; a dead server ends the wait at once
    if os.path.exists(LOG):
        os.replace(LOG, LOG + ".previous")  # it says why the last one stopped
    env = dict(os.environ, LLM_PORT=url.rstrip("/").rsplit(":", 1)[1])
    with open(LOG, "w") as log:
        p = subprocess.Popen([os.path.join(HERE, "model-server"), mode], stdin=subprocess.DEVNULL, stdout=log,
                             stderr=log, start_new_session=True, env=env)
    end = time.time() + wait
    while time.time() < end:
        if p.poll() is not None:
            with open(LOG, errors="replace") as f:
                last = [ln.strip() for ln in f if ln.strip()][-1:] or ["no message"]
            raise RuntimeError(last[0][:200])
        if healthy(url):
            return
        time.sleep(0.5)
    stop(p.pid)
    raise RuntimeError("the model took too long to load")


def switch(url, mode):
    """Returns (mode now running, problem or None)."""
    pid, now = running()
    if pid is None:
        return None, "this bar didn't start the model server, so it can't switch it"
    if now == mode:
        return now, None
    if missing(mode):
        return now, missing(mode)
    stop(pid)
    try:
        start(url, mode)
        return mode, None
    except (RuntimeError, OSError) as e:
        if mode == "house" and os.environ.get("TAV250_ENGINE") != "llama":  # PreonStar failed: the backup is Qwen3.6
            os.environ["TAV250_ENGINE"] = "llama"
            try:
                start(url, mode)
                return mode, None
            except (RuntimeError, OSError):
                pass
        start(url, now)
        return now, f"{NAMES[mode]} wouldn't start ({e})"
