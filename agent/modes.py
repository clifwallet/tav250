"""Switch between the big models (house, dynamic, backup), the small one for mini mode, and moonshine (the abliterated one).
Only one fits in memory, so a switch stops the running model server and starts the other; if the new one won't start,
the old one comes back. The big model picked last is remembered. `modes.py big` prints it, for the launcher."""
import os
import signal
import subprocess
import sys
import time

import door

HERE = os.path.dirname(os.path.realpath(__file__))
STATE = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "tav250-server")
LOG = os.path.expanduser("~/.cache/llm-agent-server.log")
MOONSHINE = "~/models/qwen4-heretic-v3/Qwen4-35B-A3B-Uncensored-Heretic-v3-GSQ-RCO-IQ2_S-00001-of-00002.gguf"
DYNAMIC = "~/models/qwen4-dynamic/Qwen4-35B-A3B-UD-IQ2_XXS-00001-of-00002.gguf"
MINI = "~/models/mini/Ornith-1.5-9B-Q4_K_M.gguf"
BACKUP = "~/models/Qwen3.6-35B-A3B-UD-IQ1_M.gguf"
PREON = "~/models/qwen4-preonstar/bcq.json"
EYES = {"moonshine": "mmproj-Qwen4-35B-A3B-Q8_0.gguf", "dynamic": "mmproj-Qwen4-35B-A3B-Q8_0.gguf",  # next to the model
        "mini": "mmproj-Ornith-1.5-9B-BF16.gguf", "backup": "mmproj-Qwen3.6-35B-A3B-Q8_0.gguf"}
NAMES = {"house": "Qwen4 on PreonStar", "dynamic": "Qwen4 dynamic", "backup": "Qwen3.6, the backup", "mini": "the mini model", "moonshine": "moonshine"}
BIG = {"house": "The fastest, about 100 tokens/s. Can look at pictures.", "dynamic": "Scored slightly higher on hard tasks. Slower, about 70 tokens/s. Can look at pictures.", "backup": "The older model. Uses the least memory of the three. Can look at pictures."}  # the ones to pick from, and what to say about each
DEFAULT = "house"
CHOICE = os.environ.get("TAV250_CHOICE") or (os.devnull if os.environ.get("TAV250_TEST") else os.path.expanduser("~/.config/tav250/model"))


def big():
    """The big model to use: the one picked last, else the default; never one that isn't on this PC."""
    try:
        with open(CHOICE) as f:
            want = f.read().strip()
    except OSError:
        want = ""
    want = want if want in BIG else DEFAULT
    return want if want == "house" or not missing(want) else "house"


def remember(mode):
    if mode in BIG and CHOICE != os.devnull:
        os.makedirs(os.path.dirname(CHOICE), exist_ok=True)
        with open(CHOICE + ".new", "w") as f:
            f.write(mode + "\n")
        os.replace(CHOICE + ".new", CHOICE)


def on_backup():
    """Is the backup standing in for the house model? Then picking the house model again means: try the real one."""
    return os.environ.get("TAV250_ENGINE") == "llama"


def choices():
    """The big models for the picker."""
    return [{"mode": m, "name": NAMES[m], "about": about, "missing": missing(m)} for m, about in BIG.items()]


def missing(mode):
    """What to say if this mode's model isn't on this PC, or None. Asked first, so the running model isn't stopped for nothing."""
    if mode == "house":  # without PreonStar it's the backup model, as before there was a choice
        there = any(os.path.isfile(os.path.expanduser(f)) for f in (PREON, BACKUP)) or os.environ.get("LLM_MODEL") or os.environ.get("TAV250_PREON_MODEL")
        return None if there else f"That model isn't on this PC yet. To get it (24 GB), run this in a terminal: {os.path.join(HERE, 'get-preonstar')} all"
    first = os.environ.get(f"LLM_{mode.upper()}_MODEL") or os.path.expanduser({"moonshine": MOONSHINE, "dynamic": DYNAMIC, "mini": MINI, "backup": BACKUP}[mode])
    if all(os.path.isfile(f) for f in (first, first.replace("-00001-of-", "-00002-of-"))):
        return None
    if mode == "moonshine":
        return f"The Moonshine model isn't on this PC yet. To get it (24 GB), run this in a terminal: {os.path.join(HERE, 'get-moonshine')}"
    if mode == "backup":
        return "The backup model isn't on this PC yet. install.sh can get it (10 GB)."
    size = {"dynamic": "24 GB", "mini": "6 GB"}[mode]
    return f"That model isn't on this PC yet. To get it ({size}), run this in a terminal: {os.path.join(HERE, 'get-model')} {mode}"


def can_look(mode):
    """Could this mode see pictures if it were started with its eyes? (PreonStar always has them.)"""
    if mode == "house":
        first, eyes = os.environ.get("LLM_MODEL") or os.path.expanduser(BACKUP), EYES["backup"]
    elif mode in EYES:
        first = os.environ.get(f"LLM_{mode.upper()}_MODEL") or os.path.expanduser({"moonshine": MOONSHINE, "dynamic": DYNAMIC, "mini": MINI, "backup": BACKUP}[mode])
        eyes = EYES[mode]
    else:
        return False
    return os.environ.get("TAV250_EYES") != "0" and os.path.isfile(os.path.join(os.path.dirname(first), eyes))


def look(url):
    """Start the running model again with its eyes; they stay on the SSD until the first picture. Returns a problem or None."""
    pid, now = running()
    if pid is None:
        return "this bar didn't start the model server"
    os.environ["TAV250_LOOK"] = "1"  # from now on, also for a model switched to: the conversation has pictures in it
    window = os.environ.pop("TAV250_WINDOW", None)  # it's open already, so no extra room is kept for it
    try:
        stop(pid)
        try:
            start(url, now)
        except (RuntimeError, OSError) as e:
            forget_pictures()
            start(url, now)
            return str(e)
    finally:
        if window:
            os.environ["TAV250_WINDOW"] = window
    return None


def forget_pictures():
    """A new conversation: the next model that starts leaves its eyes on the SSD again."""
    os.environ.pop("TAV250_LOOK", None)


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
    """Start it again. Returns (running, note): house and dynamic fall back to the lighter Qwen3.6 if they didn't fit."""
    problem = "not enough free memory"
    if not (mode in ("house", "dynamic") and not (mode == "house" and on_backup()) and out_of_memory()):
        try:
            start(url, mode)
            return True, ""
        except (RuntimeError, OSError) as e:
            problem = str(e)
    if mode == "dynamic" and not missing("backup"):
        try:
            start(url, "backup")
            return True, "Memory is tight, so I'm on the lighter backup model. Pick the other one again when there's room."
        except (RuntimeError, OSError) as e:
            problem = str(e)
    if mode == "house" and not on_backup():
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
        with door.call(url.rstrip("/") + "/health", timeout=2) as r:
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
    if now == mode and not (mode == "house" and on_backup()):
        remember(mode)
        return now, None
    if missing(mode):
        return now, missing(mode)
    stood_in = on_backup()
    if mode == "house":  # picked by hand: try the real one, also if it didn't fit before
        os.environ.pop("TAV250_ENGINE", None)
    stop(pid)
    try:
        start(url, mode)
        remember(mode)
        return mode, None
    except (RuntimeError, OSError) as e:
        if mode == "house" and os.environ.get("TAV250_ENGINE") != "llama":  # PreonStar failed: the backup is Qwen3.6
            os.environ["TAV250_ENGINE"] = "llama"
            try:
                start(url, mode)
                return mode, None
            except (RuntimeError, OSError):
                pass
        if now == "house" and stood_in:
            os.environ["TAV250_ENGINE"] = "llama"
        start(url, now)
        return now, f"{NAMES[mode]} wouldn't start ({e})"


if __name__ == "__main__" and sys.argv[1:] == ["big"]:
    print(big())
