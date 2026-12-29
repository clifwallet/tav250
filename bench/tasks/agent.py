"""Multi-step agent work in a sandboxed workspace: explore, edit, run, verify."""
import configparser
import datetime
import random
import re

from .common import has_number, norm

AGENT_HINT = "\n\nThe project is in your workspace. Use the tools to look at the files and to run code."

# --- fix a bug ---------------------------------------------------------------
STATS_PY = '''def mean(xs):
    return sum(xs) / len(xs)


def median(xs):
    s = sorted(xs)
    n = len(s)
    mid = n // 2
    if n % 2:
        return s[mid]
    return (s[mid] + s[mid + 1]) / 2
'''
TEST_STATS_PY = '''from stats import mean, median

assert mean([1, 2, 3, 4]) == 2.5
assert median([3, 1, 2]) == 2
assert median([4, 1, 3, 2]) == 2.5
assert median([10, 20]) == 15
print("ALL TESTS PASSED")
'''


def check_test_passes(test_file, original):
    def check(ctx):
        sb = ctx["sandbox"]
        try:
            if sb.read(test_file) != original:
                return 0.0, f"edited {test_file}"
        except FileNotFoundError:
            return 0.0, f"deleted {test_file}"
        rc, out, err = sb.python(script=test_file)
        if rc == 0 and "ALL TESTS PASSED" in out:
            return 1.0, "tests pass"
        tail = (err or out).strip().splitlines()
        return 0.0, "tests fail: " + (tail[-1][:150] if tail else f"exit {rc}")
    return check


# --- find the first failure across logs --------------------------------------
def _logs():
    rng = random.Random(11)
    base = datetime.datetime(2026, 11, 8, 3, 0, 0)
    fixed = {"db": (datetime.time(3, 12, 47), "replication lag exceeded 30s, primary unreachable"),
             "worker": (datetime.time(3, 12, 59), "job 8812 failed: database connection refused"),
             "api": (datetime.time(3, 14, 2), "upstream timeout on /v1/orders")}
    files = {}
    for svc, (err_t, err_msg) in fixed.items():
        lines, t = [], base + datetime.timedelta(seconds=rng.randint(0, 20))
        err_dt = datetime.datetime.combine(base.date(), err_t)
        placed = False
        while t < base + datetime.timedelta(minutes=25):
            if not placed and t >= err_dt:
                lines.append(f"{err_dt:%Y-%m-%d %H:%M:%S} ERROR {err_msg}")
                placed = True
            level = "WARN" if rng.random() < 0.1 else "INFO"
            lines.append(f"{t:%Y-%m-%d %H:%M:%S} {level} {svc} heartbeat seq={rng.randint(1000, 9999)}")
            t += datetime.timedelta(seconds=rng.randint(15, 50))
        files[f"logs/{svc}.log"] = "\n".join(lines) + "\n"
    return files


def check_logs(ctx):
    text = norm(ctx["final"])
    ok = re.search(r"\bdb\b", text) and "03:12:47" in text
    return (1.0, "correct") if ok else (0.0, f"answer: {ctx['final'].strip()[:80]!r}")


# --- CSV arithmetic ----------------------------------------------------------
def _sales():
    rng = random.Random(7)
    rows, total = ["date,region,product,qty,price"], 0.0
    for _ in range(150):
        d = datetime.date(2026, 1, 1) + datetime.timedelta(days=rng.randint(0, 364))
        region = rng.choice(["North", "South", "East", "West"])
        product = rng.choice(["fan kit", "heatsink", "psu", "riser", "ssd"])
        qty, price = rng.randint(1, 12), round(rng.uniform(4, 90), 2)
        rows.append(f"{d.isoformat()},{region},{product},{qty},{price:.2f}")
        if region == "West" and 4 <= d.month <= 6:
            total += qty * price
    return "\n".join(rows) + "\n", round(total, 2)


SALES_CSV, SALES_EXPECTED = _sales()


def check_sales(ctx):
    ok = has_number(ctx["final"], SALES_EXPECTED, tol=0.011)
    return (1.0, "correct") if ok else (0.0, f"expected {SALES_EXPECTED}, answer: {ctx['final'].strip()[:80]!r}")


# --- rename across files -----------------------------------------------------
UTIL_PY = '''def calc_total(prices, tax_rate=0.0):
    subtotal = sum(prices)
    return round(subtotal * (1 + tax_rate), 2)
'''
APP_PY = '''from util import calc_total


def checkout(cart):
    return calc_total([item["price"] for item in cart], tax_rate=0.08)
'''
TEST_APP_PY = '''import util
from app import checkout

assert hasattr(util, "compute_total"), "util.compute_total is missing"
assert not hasattr(util, "calc_total"), "the old name calc_total still exists"
assert checkout([{"price": 10.0}, {"price": 5.0}]) == 16.2
print("ALL TESTS PASSED")
'''


def check_rename(ctx):
    score, note = check_test_passes("test_app.py", TEST_APP_PY)(ctx)
    if score:
        for f in ("util.py", "app.py"):
            if "calc_total" in ctx["sandbox"].read(f):
                return 0.5, f"tests pass but calc_total still in {f}"
    return score, note


# --- config edit -------------------------------------------------------------
CONFIG_INI = '''[server]
host = 127.0.0.1
port = 8080

[model]
path = /home/c/models/qwen.gguf
ctx = 32768

[logging]
level = info
'''


def check_config(ctx):
    cp = configparser.ConfigParser()
    try:
        cp.read_string(ctx["sandbox"].read("config.ini"))
    except Exception as e:
        return 0.0, f"config.ini broken: {e}"
    want = {("server", "host"): "127.0.0.1", ("server", "port"): "9090", ("server", "timeout"): "30",
            ("model", "path"): "/home/c/models/qwen.gguf", ("model", "ctx"): "32768", ("logging", "level"): "info"}
    bad = [f"{s}.{k}" for (s, k), v in want.items() if cp.get(s, k, fallback=None) != v]
    if sorted(cp.sections()) != ["logging", "model", "server"]:
        bad.append("sections changed")
    if cp.has_section("server") and len(cp["server"]) != 3:
        bad.append("extra keys in [server]")
    return (1.0, "correct") if not bad else (max(0.0, 1 - 0.25 * len(bad)), "wrong: " + ", ".join(bad))


TASKS = [
    {"id": "agent_fix_bug", "category": "agent", "tools": "sandbox",
     "files": {"stats.py": STATS_PY, "test_stats.py": TEST_STATS_PY},
     "prompt": "test_stats.py is failing. Find and fix the bug in stats.py, then run the tests to confirm. "
               "Do not change test_stats.py." + AGENT_HINT,
     "check": check_test_passes("test_stats.py", TEST_STATS_PY)},
    {"id": "agent_logs", "category": "agent", "tools": "sandbox", "files": _logs(),
     "prompt": "The logs/ folder has one log per service from last night's outage. Which service logged the "
               "first ERROR, and at what time? Answer in the form `service HH:MM:SS`." + AGENT_HINT,
     "check": check_logs},
    {"id": "agent_csv", "category": "agent", "tools": "sandbox", "files": {"sales.csv": SALES_CSV},
     "prompt": "Using sales.csv, what is the total revenue (qty times price) for region West from April through "
               "June 2026? Reply with the number rounded to 2 decimal places." + AGENT_HINT,
     "check": check_sales},
    {"id": "agent_rename", "category": "agent", "tools": "sandbox",
     "files": {"util.py": UTIL_PY, "app.py": APP_PY, "test_app.py": TEST_APP_PY},
     "prompt": "Rename the function calc_total to compute_total everywhere in this project (the definition and "
               "every use), then run test_app.py to confirm it passes. Do not edit test_app.py." + AGENT_HINT,
     "check": check_rename},
    {"id": "agent_config", "category": "agent", "tools": "sandbox", "files": {"config.ini": CONFIG_INI},
     "prompt": "In config.ini, change the server port to 9090 and add `timeout = 30` to the [server] section. "
               "Leave everything else exactly as it is." + AGENT_HINT,
     "check": check_config},
]
