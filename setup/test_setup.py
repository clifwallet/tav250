"""Offline checks for the setup wizard, on pretend systems. Nothing on this PC is changed. Run: python3 setup/test_setup.py"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))


def module(name, path):
    ld = importlib.machinery.SourceFileLoader(name, path)
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader(name, ld))
    ld.exec_module(m)
    return m


M, W = module("limit", HERE + "/memory-limit"), module("wizard", HERE + "/wizard.py")
fails = 0


def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    fails += not ok


def quiet(f, *a):
    """(what it printed or why it stopped)"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            f(*a)
        except SystemExit as e:
            return str(e)
    return out.getvalue()


# ---- the admin part
class Pretend:
    def __init__(self, tools, kargs="quiet", board="0x13fe", ostree=False, rebuild_fails=False, cmdline="quiet"):
        self.dir = tempfile.TemporaryDirectory()
        r = M.ROOT = self.dir.name
        for d in ("etc/modprobe.d", "run", "proc", "sys/bus/pci/devices/0000:01:00.0"):
            os.makedirs(f"{r}/{d}")
        self.put("sys/bus/pci/devices/0000:01:00.0/vendor", "0x1002\n")
        self.put("sys/bus/pci/devices/0000:01:00.0/device", board + "\n")
        self.put("proc/cmdline", cmdline)
        if ostree:
            self.put("run/ostree-booted", "")
        self.kargs, self.ran, self.rebuild_fails = kargs.split(), [], rebuild_fails
        M.shutil = type("which", (), {"which": staticmethod(lambda n: "/usr/bin/" + n if n in tools else None)})
        M.run = self.run
        M.subprocess = type("sp", (), {"run": staticmethod(lambda c, **k: self.ran.append(tuple(c))), "CalledProcessError": subprocess.CalledProcessError})

    def put(self, p, text):
        with open(f"{self.dir.name}/{p}", "w") as f:
            f.write(text)

    def files(self):
        return sorted(os.path.relpath(os.path.join(d, f), self.dir.name) for d, _, fs in os.walk(self.dir.name + "/etc") for f in fs)

    def run(self, *c):
        self.ran.append(c)
        if c == ("rpm-ostree", "kargs"):
            return " ".join(self.kargs) + "\n"
        if c[0] == "rpm-ostree":
            for a in c[2:]:
                op, v = a.split("=", 1)
                if op == "--delete-if-present":
                    self.kargs = [k for k in self.kargs if k != v]
                elif v not in self.kargs:
                    self.kargs.append(v)
        elif self.rebuild_fails:
            raise subprocess.CalledProcessError(1, c)
        return ""


NEW = "ttm.pages_limit=3670016"
p = Pretend({"rpm-ostree"}, "quiet splash", ostree=True)
quiet(M.set_limit)
check("Bazzite: argument added, the rest kept", p.kargs == ["quiet", "splash", NEW])
check("Bazzite: second time changes nothing", "already" in quiet(M.set_limit) and p.kargs == ["quiet", "splash", NEW])
quiet(M.undo)
check("Bazzite: undo", p.kargs == ["quiet", "splash"] and p.files() == [])
p = Pretend({"rpm-ostree"}, "quiet ttm.pages_limit=3145728", ostree=True)
quiet(M.set_limit)
check("Bazzite: a smaller limit is replaced", p.kargs == ["quiet", NEW])
quiet(M.undo)
check("Bazzite: and put back by undo", p.kargs == ["quiet", "ttm.pages_limit=3145728"])
for tools, cmd in (({"limine-mkinitcpio", "mkinitcpio"}, ("limine-mkinitcpio",)), ({"mkinitcpio"}, ("mkinitcpio", "-P"))):
    p = Pretend(tools)
    quiet(M.set_limit)
    check(f"CachyOS ({cmd[0]}): one file, boot image rebuilt", p.files() == ["etc/modprobe.d/tav250-memory.conf"] and p.ran == [cmd] and "pages_limit=3670016" in M.read(M.CONF))
    quiet(M.undo)
    check(f"CachyOS ({cmd[0]}): undo", p.files() == [] and p.ran == [cmd, cmd])
p = Pretend({"mkinitcpio"}, rebuild_fails=True)
check("CachyOS: a failed rebuild takes the change back", "taken back" in quiet(M.set_limit) and p.files() == [])
p = Pretend({"mkinitcpio"}, cmdline="quiet ttm.pages_limit=100")
check("CachyOS: someone else's boot setting is left alone", "Nothing was changed" in quiet(M.set_limit) and not p.ran and p.files() == [])
p = Pretend({"mkinitcpio"})
p.put("etc/modprobe.d/tav250-memory.conf", "options ttm pages_limit=1\n")
check("CachyOS: undo leaves a changed file alone", "left alone" in quiet(M.undo) and len(p.files()) == 1)
p = Pretend({"mkinitcpio"}, board="0x731f")
check("not a BC-250: refused", "isn't a BC-250" in quiet(M.set_limit) and p.files() == [] and not p.ran)
p = Pretend(set())
check("unknown system: refused, says what to add", NEW in quiet(M.set_limit) and p.files() == [])
r = subprocess.run([sys.executable, "-I", HERE + "/memory-limit", "set", "999"], capture_output=True, text=True)
check("takes no values from outside", r.returncode != 0)
r = subprocess.run([sys.executable, "-I", HERE + "/memory-limit", "set"], capture_output=True, text=True) if os.geteuid() else None
check("does nothing without admin rights", r is None or "admin" in r.stderr)

# ---- what the wizard decides
G = W.GIB
base = {"ours": False, "cmdline_limit": False, "can_set": True}
for want, vram, gtt, more in (("ok", .5, 14, {}), ("ok", .5, 14, {"cmdline_limit": True}), ("limit", .5, 7.5, {}), ("restart", .5, 7.5, {"ours": True}), ("manual", .5, 12, {"cmdline_limit": True}),
                              ("manual", .5, 7.5, {"can_set": False}), ("vram", 4, 6, {}), ("vram", 8, 4, {}), ("backup", 12, 1.8, {})):
    check(f"{vram} GB fixed, {gtt} GB borrowed {more or ''}: {want}", W.memory_state({**base, "vram": vram * G, "gtt": gtt * G, **more}) == want)

# ---- the questions
words = {n: json.load(open(f"{HERE}/lang/{n}.json", encoding="utf-8")) for n in W.LANGS}
blanks = lambda s: sorted(re.findall(r"{(\w+)}", s))  # noqa: E731
for n in W.LANGS:
    check(f"{n}: complete, with the same blanks", words[n].keys() == words["en"].keys() and all(v and blanks(v) == blanks(words["en"][k]) for k, v in words[n].items()))
with open(HERE + "/wizard.py", encoding="utf-8") as f:
    used = set(re.findall(r'\b(?:say|yes|t)\("(\w+)"', f.read()))
check("every message used exists", {u for u in used if not u.endswith('_')} <= words["en"].keys())
check("every memory state has a message", all("check_" + s in words["en"] for s in ("ok", "backup", "vram", "limit", "restart", "manual")))
tmp = tempfile.TemporaryDirectory()
W.STATE = tmp.name + "/s/setup.json"
f = {**base, "vram": .5 * G, "gtt": 7.5 * G, "bc250": True, "cc": False, "profile": False, "os": "x", "free": 9 * G, "model": False, "card": 0, "backup": False, "library": False, "moonshine": False, "dynamic": False, "mini": False}


def play(answers, facts):
    """Run the wizard with these answers: (admin actions, install choices)."""
    it, did, got = iter(answers), [], []
    W.input = lambda *_: next(it)
    W.facts = lambda: facts
    W.as_root = lambda a: did.append(a) or True
    W.install = lambda _f, s: got.append(s) or True
    W.try_out = lambda: None
    sys.argv = ["wizard.py", "--lang", "es"]
    geteuid, os.geteuid = os.geteuid, lambda: 1000
    try:
        quiet(W.main)
    finally:
        os.geteuid = geteuid
    return did, got


check("no means no change and no install", play(["no"], f) == ([], []))
check("just Enter means no", play([""], f) == ([], []))
check("yes sets the limit, then waits for the restart", play(["sí"], f) == (["set"], []))
check("remembers how it was", json.load(open(W.STATE))["before"]["gtt"] == 7.5 * G and json.load(open(W.STATE))["lang"] == "es")
check("after the restart it carries on", play([], {**f, "gtt": 14 * G}) == ([], ["ok"]))
check("a 12 GB board can keep it, with the backup model", play(["s"], {**f, "vram": 12 * G, "gtt": 1.8 * G}) == ([], ["backup"]))
check("a 4 GB board is told what to change, nothing done", play([], {**f, "vram": 4 * G}) == ([], []))
check("another PC: only if they insist", play(["no"], {**f, "bc250": False}) == ([], []) and play(["sí"], {**f, "bc250": False}) == ([], ["ok"]))


def choices(answers, facts):
    """What the wizard passes to install.sh, and the questions it asked."""
    it, asked, got = iter(answers), [], []
    real = W2.subprocess.run
    W2.input = lambda q="": asked.append(q) or next(it)
    W2.subprocess.run = lambda c, env=None, **k: got.append(env["TAV250_GET"]) or type("r", (), {"returncode": 0})
    try:
        quiet(W2.install, {**f, "free": 900 * G, **facts}, "ok")
    finally:
        W2.subprocess.run = real
    return got[0].split(), " ".join(asked)


W2 = module("wizard2", HERE + "/wizard.py")
W2.load("en")
got, asked = choices([], {"model": True, "backup": True, "library": True, "moonshine": True, "dynamic": True, "mini": True})
check("everything there already: nothing is asked again", got == ["preon", "backup", "mini", "dynamic", "moonshine", "library"] and not asked)
got, asked = choices(["yes", "no", "no", "no", "yes", "no"], {})
check("Moonshine: offered, and says what it is", got == ["preon", "moonshine"] and "turns down far fewer" in asked)
got, asked = choices(["yes", "yes", "yes", "no"], {"free": 55 * G})
check("Moonshine: not offered when the disk would fill up", got == ["preon", "backup", "mini"] and "Moonshine" not in asked and "dynamic" not in asked)
got, asked = choices(["yes", "no", "yes", "yes", "no"], {"free": 80 * G})
check("each yes counts against the disk space left", got == ["preon", "mini", "dynamic"] and "Moonshine" not in asked)
got, asked = choices(["yes", "no"], {"bc250": False, "card": 8 * G})
check("another PC: only the small model, not called a backup", got == ["other", "backup"] and "backup" not in asked and "24 GB" not in asked and "Moonshine" not in asked and "mini mode" not in asked)
said = quiet(W2.report, {**f, "bc250": False})
check("another PC: no BC-250 memory numbers, no BC-250 advice", "0.0 GB" not in said and quiet(W2.extras, {**f, "bc250": False}) == "")
print("\n" + (f"{fails} FAILED" if fails else "all ok"))
sys.exit(bool(fails))
