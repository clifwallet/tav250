"""Offline checks for bc250-profile: a stand-in governor, no hardware touched."""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = tmp
os.environ["BC250_GOVERNOR_CONFIG"] = os.path.join(tmp, "config.toml")
loader = importlib.machinery.SourceFileLoader("prof", os.path.join(HERE, "bc250-profile"))
P = importlib.util.module_from_spec(importlib.util.spec_from_loader("prof", loader))
loader.exec_module(P)
live, bad = [1000, 2100], 0


def fake(*a):
    if a[0] == "get-property":
        return f"u {live[0 if a[-1] == 'Min' else 1]}"
    live[:] = [int(a[-2]), int(a[-1])]
    return ""


def check(name, ok):
    global bad
    bad += not ok
    print(("ok   " if ok else "FAIL ") + name)


def config(rng, points=(500, 1000, 1500, 2000, 2100)):
    with open(P.CONFIG, "w") as f:
        f.write(f"[gpu]\nset-method = \"smu\"\n[frequency-range]\n{rng}\n[timing]\nburst = 1\n" + "".join(f"[[safe-points]]\nfrequency = {p}\nvoltage = 900\n" for p in points)
                + "# [[safe-points]]\n# frequency = 2400\n")


def refused(f):
    before = list(live)
    try:
        f()
    except P.Problem:
        return live == before
    return False


P.bus = fake
config("min = 1000    # MHz\nmax = 2_100   # MHz")
check("reads your normal range", P.normal() == (1000, 2100))
sys.argv = ["x", "set-ai", "1000", "1600"]
check("saves an AI range", P.main() == 0 and P.ai() == (1000, 1600))
P.use("ai"); check("AI on", live == [1000, 1600] and P.current_name() == "ai")
P.use("game"); check("Game brings normal back", live == [1000, 2100] and P.current_name() == "game")
def tav(word):
    sys.argv = ["x", *word.split()]
    return P.main() == 0


check("Tav opens: AI; closes: Game", tav("tav-opens") and live == [1000, 1600] and tav("tav-closes") and live == [1000, 2100])
live[:] = [1000, 1800]
check("your own range is left alone", tav("tav-opens") and tav("tav-closes") and live == [1000, 1800])
P.use("game")
check("auto off: nothing switches, AI range kept", tav("auto off") and tav("tav-opens") and live == [1000, 2100] and P.ai() == (1000, 1600) and tav("auto on"))
sys.argv = ["x", "set-ai", "1000", "2200"]
check("can't save above your maximum", P.main() == 1 and P.ai() == (1000, 1600))
config("min = 1000\nmax = 1500")
check("AI never goes above a lower maximum", P.ai() == (1000, 1500))
config("min = 0\nmax = 0")
check("0 means the safe points' ends, never 'no limit'", P.normal() == (500, 2100))
check("refuses 0", refused(lambda: P.apply(0, 0)) and refused(lambda: P.apply(1000, 0)) and refused(lambda: P.apply(1000, 2400)))
config("min = 1000\nmax = 9000")
check("nonsense config changes nothing", refused(lambda: P.use("game")))
os.unlink(P.CONFIG)
check("missing config changes nothing", refused(lambda: P.use("game")) and refused(lambda: P.use("ai")))
print("all ok" if not bad else f"{bad} FAILED")
sys.exit(bool(bad))
