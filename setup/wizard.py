#!/usr/bin/env python3
"""Set up M.O.E.'S Tav250 step by step, in your language. Run it again any time: it checks what's there and carries on.

  setup/wizard.py              the wizard            --check   only look, change nothing
  setup/wizard.py --undo       take the memory setting back       --lang en|pt_BR|es

It shows what it wants to change and asks first. Only setup/memory-limit runs with admin rights.
"""
import json
import locale
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
REPO = os.path.dirname(HERE)
HOME = os.path.expanduser("~")
STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or HOME + "/.local/state", "tav250", "setup.json")
LANGS = {"en": "English", "pt_BR": "Português (Brasil)", "es": "Español"}
GIB = 1 << 30
CC_PAGE = "https://github.com/movacx/bc250-control-center#installation"
GOV_PAGE = "https://github.com/filippor/cyan-skillfish-governor"
BACKUP = HOME + "/models/Qwen3.6-35B-A3B-UD-IQ1_M.gguf"
LIBRARY = HOME + "/.local/share/tav250/library/library.db"
MOONSHINE = HOME + "/models/qwen4-heretic-v3/Qwen4-35B-A3B-Uncensored-Heretic-v3-GSQ-RCO-IQ2_S-0000{}-of-00002.gguf"
DYNAMIC = HOME + "/models/qwen4-dynamic/Qwen4-35B-A3B-UD-IQ2_XXS-0000{}-of-00002.gguf"
MINI = HOME + "/models/mini/Ornith-1.5-9B-Q4_K_M.gguf"
WORDS = {}


def load(lang):
    for name in ("en", lang):  # English fills any gap
        with open(os.path.join(HERE, "lang", name + ".json"), encoding="utf-8") as f:
            WORDS.update(json.load(f))


def t(key, **k):
    return WORDS[key].format(**k)


def say(key, **k):
    print("\n" + t(key, **k), flush=True)


def yes(key, **k):
    while True:
        try:
            a = input("\n" + t(key, **k) + f" [{t('yes')}/{t('no')}] ").strip().lower()
        except EOFError:
            return False
        if a in (t("yes"), t("yes")[0], "y", "yes"):
            return True
        if a in ("", t("no"), "n", "no"):
            return False


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def guess_lang():
    code = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or locale.getlocale()[0] or "en")[:2]
    return {"pt": "pt_BR", "es": "es"}.get(code, "en")


def pick_lang(saved):
    first = saved if saved in LANGS else guess_lang()
    names = list(LANGS)
    print("\n" + "   ".join(f"{i}) {LANGS[n]}" for i, n in enumerate(names, 1)))
    try:
        a = input(f"[{names.index(first) + 1}] ").strip()
    except EOFError:
        a = ""
    return names[int(a) - 1] if a.isdigit() and 1 <= int(a) <= len(names) else first


# ------------------------------------------------------------------ looking (no changes)
def facts():
    f = {"bc250": False, "vram": 0, "gtt": 0, "card": 0}
    base = "/sys/bus/pci/devices"
    for d in os.listdir(base) if os.path.isdir(base) else []:
        f["card"] = max(f["card"], int(read(f"{base}/{d}/mem_info_vram_total") or 0))
        if read(f"{base}/{d}/vendor") == "0x1002" and read(f"{base}/{d}/device") == "0x13fe":
            f["bc250"] = True
            f["vram"] = int(read(f"{base}/{d}/mem_info_vram_total") or 0)
            f["gtt"] = int(read(f"{base}/{d}/mem_info_gtt_total") or 0)
    rel = dict(ln.split("=", 1) for ln in read("/etc/os-release").splitlines() if "=" in ln)
    f["os"] = rel.get("PRETTY_NAME", "Linux").strip('"')
    f["ours"] = "ours" in subprocess.run([sys.executable, "-I", HERE + "/memory-limit", "show"], capture_output=True, text=True).stdout
    f["cmdline_limit"] = "ttm.pages_limit=" in read("/proc/cmdline") and not os.path.exists("/run/ostree-booted")
    f["can_set"] = bool(shutil.which("rpm-ostree") or shutil.which("mkinitcpio"))
    f["free"] = shutil.disk_usage(HOME).free
    f["cc"] = bool(shutil.which("bc250-control-center"))
    f["profile"] = subprocess.run([sys.executable, REPO + "/profiles/bc250-profile", "status"], capture_output=True).returncode == 0
    f["model"] = os.path.exists(HOME + "/models/qwen4-preonstar/bcq.json")
    f["backup"], f["library"] = os.path.exists(BACKUP), os.path.exists(LIBRARY)
    f["moonshine"] = all(os.path.exists(MOONSHINE.format(n)) for n in (1, 2))
    f["dynamic"] = all(os.path.exists(DYNAMIC.format(n)) for n in (1, 2))
    f["mini"] = os.path.exists(MINI)
    return f


def memory_state(f):
    """What to do about memory:
    ok        512 MB fixed + 14 GiB borrowed, the split Tav's main model was tested on
    backup    a big fixed split: the smaller backup model fits, the main one wasn't tested there
    vram      the fixed part has to go down to 512 MB first
    limit     the fixed part is right; the limit has to go up
    restart   the limit is set and waits for a restart
    manual    a limit is set in the boot settings by someone else, or this system isn't supported"""
    if f["vram"] <= 0.6 * GIB:
        if f["gtt"] >= 13.4 * GIB:
            return "ok"
        if f["ours"]:
            return "restart"
        return "manual" if f["cmdline_limit"] or not f["can_set"] else "limit"
    return "backup" if f["vram"] >= 11.5 * GIB else "vram"


def report(f):
    if not f["bc250"]:  # the memory lines and the BC-250 tools mean nothing on another PC
        return say("found_other", os=f["os"], board=t("board_no"), free=f"{f['free'] / GIB:.0f}")
    say("found", os=f["os"], board=t("board_yes" if f["bc250"] else "board_no"), vram=f"{f['vram'] / GIB:.1f}",
        gtt=f"{f['gtt'] / GIB:.1f}", free=f"{f['free'] / GIB:.0f}", cc=t("there" if f["cc"] else "missing"),
        gov=t("there" if f["profile"] else "missing"))


# ------------------------------------------------------------------ doing
def as_root(action):
    cmd = ["/usr/bin/python3", "-I", HERE + "/memory-limit", action]
    ask = ["sudo"] if shutil.which("sudo") and sys.stdin.isatty() else ["pkexec"]
    return subprocess.run(ask + cmd).returncode == 0


def keep(**k):
    old = {}
    if read(STATE):
        try:
            old = json.loads(read(STATE))
        except ValueError:
            pass
    old.update(k)
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(old, f, indent=1)
    return old


def memory(f):
    """True: go on with the install. False: stop here (a restart or a change by the user comes first)."""
    state = memory_state(f)
    if state == "ok":
        say("mem_ok")
        return True
    if state in ("backup", "vram"):
        say("mem_backup" if state == "backup" else "mem_vram", vram=f"{f['vram'] / GIB:.0f}")
        say("vram_how_cc" if f["cc"] else "vram_how_bios")
        return state == "backup" and yes("go_backup")
    if state == "restart":
        say("restart_wait")
        return False
    if state == "manual":
        limit = re.search(r"ttm\.pages_limit=\S*", read("/proc/cmdline")) if f["cmdline_limit"] else None
        say("mem_limited", limit=limit[0]) if limit else say("mem_manual")
        return False
    say("mem_limit")
    if not yes("go_limit"):
        say("nothing")
        return False
    keep(before={"vram": f["vram"], "gtt": f["gtt"], "cmdline": read("/proc/cmdline")})
    if not as_root("set"):
        say("limit_failed")
        return False
    say("restart_now")
    return False


def extras(f):
    if f["bc250"] and not f["profile"]:
        say("gov_missing")
        print(GOV_PAGE)
        if not f["cc"]:
            say("cc_missing")
            print(CC_PAGE)


def install(f, state):
    get = []
    if f["bc250"] and state != "backup":
        if not f["model"] and f["free"] < 27 * GIB:
            say("no_space", free=f"{f['free'] / GIB:.0f}")
        elif f["model"] or yes("get_main", free=f"{f['free'] / GIB:.0f}"):
            get.append("preon")
    if not f["bc250"]:
        get.append("other")  # install.sh leaves the BC-250 model out and says why
        if 0 < f["card"] < 11 * GIB:
            say("small_card", card=f"{f['card'] / GIB:.0f}")
    if f["backup"]:
        get.append("backup")
    elif f["free"] > (39 if "preon" in get and not f["model"] else 12) * GIB and yes("get_backup" if f["bc250"] else "get_only"):
        get.append("backup")
    if f["bc250"] and state != "backup":  # not tested on a board with 12 GB set aside
        left = f["free"] / GIB - (24 if "preon" in get and not f["model"] else 0) - (10 if "backup" in get and not f["backup"] else 0)
        # Not offered when the disk is too full; get-model can add them later.
        for name, size in (("mini", 6), ("dynamic", 24)):
            if f[name]:
                get.append(name)
            elif left >= size + 3 and yes("get_" + name, free=f"{left:.0f}"):
                get.append(name)
                left -= size
        if f["moonshine"]:
            get.append("moonshine")
        elif left < 27:
            say("no_space_moonshine")
        elif yes("get_moonshine", free=f"{left:.0f}"):
            get.append("moonshine")
    if f["library"] or yes("get_library"):
        get.append("library")
    say("installing")
    return subprocess.run([REPO + "/install.sh"], env=dict(os.environ, TAV250_GET=" ".join(get) or "none")).returncode == 0


def try_out():
    if not yes("go_test"):
        return
    r = subprocess.run([REPO + "/agent/bc250-agent", "-p", t("test_question")], env=dict(os.environ, BC250_PLAIN="1"), stdin=subprocess.DEVNULL)
    say("test_ok" if r.returncode == 0 else "test_bad")


def main():
    args = sys.argv[1:]
    saved = json.loads(read(STATE) or "{}").get("lang") if read(STATE).startswith("{") else None
    lang = args[args.index("--lang") + 1] if "--lang" in args[:-1] else None
    if lang not in LANGS:
        lang = (saved or guess_lang()) if "--check" in args or "--undo" in args else pick_lang(saved)
    load(lang if lang in LANGS else "en")
    if os.geteuid() == 0:
        say("no_root")
        return 1
    if "--undo" in args:
        return 0 if yes("go_undo") and as_root("undo") else 1
    f = facts()
    if "--check" in args:
        report(f)
        say("check_" + memory_state(f) if f["bc250"] else "not_bc250")
        return 0
    keep(lang=lang)
    say("welcome")
    report(f)
    state = memory_state(f) if f["bc250"] else "ok"
    if not f["bc250"]:
        say("not_bc250")
        if not yes("go_anyway"):
            return 0
    elif not memory(f):
        return 0
    extras(f)
    if not install(f, state):
        say("install_failed")
        return 1
    if f["bc250"]:
        try_out()
    say("done")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
        sys.exit(130)
