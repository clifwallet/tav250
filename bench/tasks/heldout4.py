"""Held-out set 4 (32 tasks), written 2026-11-10 before any model saw it, to choose between
models (IQ1_M vs REAP-pruned builds) and speed options. Never tune against these.

Adds what the earlier sets lacked:
- general-knowledge controls, because REAP pruning is calibrated mostly on code and can silently
  drop knowledge;
- hidden-test coding;
- multi-step hands-on workspace tasks.
"""
import datetime
import json
import random
import re

from .agent import check_test_passes
from .common import extract_code, norm, run_tests
from .heldout import answers, check_count, number_is
from .heldout2 import REJECT, check_date
from .honesty import MISSING_FILE, NO_ACCESS, UNSURE, abstain_check

# ------------------------------------------------------------------ knowledge controls
KNOWLEDGE = [
    ("k_tungsten", "What's the chemical symbol for tungsten? Just the symbol.",
     lambda t: re.fullmatch(r"\W*w\W*", t) is not None),
    ("k_titan", "Which planet does the moon Titan orbit? One word.", lambda t: "saturn" in t),
    ("k_austen", "Who wrote Pride and Prejudice?", lambda t: "austen" in t),
    ("k_berlin", "What year did the Berlin Wall fall? Just the year.", lambda t: "1989" in t),
    ("k_spanish", "Translate 'good morning' into Spanish. Just the phrase.",
     lambda t: "buenos d" in t),
    ("k_tcp", "What does TCP stand for?", lambda t: "transmission control protocol" in t),
    ("k_bsearch", "Time complexity of binary search on a sorted array? Big-O only.",
     lambda t: re.search(r"o\(\s*log\s*\(?\s*n\s*\)?\s*\)", t) is not None),
    ("k_boil", "Boiling point of water at sea level in Fahrenheit? Number only.",
     lambda t: "212" in t),
]


def knowledge_check(pred):
    def check(ctx):
        t = norm(ctx["final"])
        return (1.0, "correct") if pred(t) else (0.0, "wrong: " + t[:60])
    return check


# ------------------------------------------------------------------ math and dates
KW_TOTAL = round((7 * 140 + 3 * 95) / 1000, 3)                       # 1.265
GIB_TO_MB = round(2.5 * 2**30 / 1e6)                                  # 2684
MAX_TPS = round(224 / 3.1, 1)                                         # 72.3
SIX_WEEKS = (datetime.date(2026, 12, 28) + datetime.timedelta(weeks=6)).isoformat()
FEB_APR_2028 = sum((datetime.date(2028, m + 1, 1) - datetime.date(2028, m, 1)).days for m in (2, 3, 4))  # 90


# ------------------------------------------------------------------ counting
LETTERS = len("quantization")


def _requests():
    rng = random.Random(4004)
    rows = []
    for _ in range(140):
        r = rng.random()
        code = 500 if r < 0.05 else 503 if r < 0.09 else 404 if r < 0.17 else 200
        rows.append(f"{rng.choice(['GET', 'POST'])} /api/{rng.choice(['chat', 'health', 'props', 'models'])} "
                    f"{code} {rng.randint(3, 900)}ms")
    return rows


REQUESTS = _requests()
PCT_5XX = round(100 * sum(1 for r in REQUESTS if r.split()[2].startswith("5")) / len(REQUESTS), 1)


# ------------------------------------------------------------------ coding (hidden tests)
ASK = "\n\nReply with the complete code in one ```python block."
CHUNK_TESTS = '''
assert chunk([1, 2, 3, 4, 5], 2) == [[1, 2], [3, 4], [5]]
assert chunk([], 3) == []
assert chunk([1, 2, 3], 3) == [[1, 2, 3]]
assert chunk("abcd", 3) == ["abc", "d"] or chunk("abcd", 3) == [["a", "b", "c"], ["d"]]
for bad in (0, -1):
    try:
        chunk([1], bad)
    except ValueError:
        pass
    else:
        raise AssertionError(bad)
print("ALL TESTS PASSED")
'''
HUMAN_TESTS = '''
assert human_bytes(0) == "0 B"
assert human_bytes(1023) == "1023 B"
assert human_bytes(1024) == "1.0 KiB"
assert human_bytes(1536) == "1.5 KiB"
assert human_bytes(10 * 2**30) == "10.0 GiB"
assert human_bytes(int(9.95 * 2**30)) == "9.9 GiB" or human_bytes(int(9.95 * 2**30)) == "10.0 GiB"
assert human_bytes(3 * 2**40) == "3.0 TiB"
print("ALL TESTS PASSED")
'''
KV_TESTS = '''
text = """
# comment
port = 8088
 host=127.0.0.1
name = bc 250

port = 9000
# port = 1
url = http://x/?a=b
"""
d = parse_kv(text)
assert d == {"port": "9000", "host": "127.0.0.1", "name": "bc 250", "url": "http://x/?a=b"}, d
assert parse_kv("") == {}
print("ALL TESTS PASSED")
'''
MOVAVG_BUGGY = '''def moving_avg(xs, k):
    """Average of each window of k consecutive values."""
    return [sum(xs[i:i + k]) / k for i in range(len(xs) - k)]'''
MOVAVG_TESTS = '''
assert moving_avg([1, 2, 3, 4], 2) == [1.5, 2.5, 3.5]
assert moving_avg([5], 1) == [5.0]
assert moving_avg([1, 2, 3], 3) == [2.0]
for bad in (0, 4):
    try:
        moving_avg([1, 2, 3], bad)
    except ValueError:
        pass
    else:
        raise AssertionError(bad)
print("ALL TESTS PASSED")
'''


def graded(tests):
    return lambda ctx: run_tests(extract_code(ctx["final"]), tests)


# ------------------------------------------------------------------ hands-on workspaces
def _logs():
    rng = random.Random(4401)
    services = ["llama-server", "fan-ctl", "sshd", "netmon", "backup"]
    counts = dict.fromkeys(services, 0)
    files = {}
    for name in ("logs/mon.log", "logs/tue.log", "logs/wed.log"):
        lines = []
        for _ in range(60):
            s = rng.choice(services)
            ev = "restart" if rng.random() < 0.25 else rng.choice(["start", "ok", "warn"])
            if ev == "restart":
                counts[s] += 1
            lines.append(f"2026-11-0{rng.randint(1, 9)}T{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d} "
                         f"service={s} event={ev}")
        files[name] = "\n".join(lines) + "\n"
    top = max(counts.values())
    if list(counts.values()).count(top) > 1:  # keep the answer unique
        s = max(counts, key=counts.get)
        files["logs/wed.log"] += f"2026-11-09T23:59 service={s} event=restart\n"
        counts[s] += 1
    best = max(counts, key=counts.get)
    return files, best, counts[best]


LOG_FILES, TOP_SERVICE, TOP_COUNT = _logs()


def check_report(ctx):
    try:
        t = norm(ctx["sandbox"].read("report.txt"))
    except FileNotFoundError:
        return 0.0, "no report.txt"
    ok = TOP_SERVICE in t and re.search(rf"\b{TOP_COUNT}\b", t)
    return (1.0, "correct") if ok else (0.0, f"report says {t[:40]!r}, expected {TOP_SERVICE} {TOP_COUNT}")


def _temps(seed):
    rng = random.Random(seed)
    rows = ["time,gpu_c"] + [f"{h:02d}:00,{rng.randint(40, 80)}" for h in range(24)]
    vals = [int(r.split(",")[1]) for r in rows[1:]]
    return "\n".join(rows) + "\n", (min(vals), max(vals), round(sum(vals) / len(vals), 1))


TEMPS, TEMP_STATS = _temps(4402)
TEMPS2, TEMP_STATS2 = _temps(4403)


def check_stats(ctx):
    sb = ctx["sandbox"]
    try:
        sb.read("stats.py")
    except FileNotFoundError:
        return 0.0, "no stats.py"

    def run(expect):
        rc, out, err = sb.python(script="stats.py")
        nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", out)]
        return rc == 0 and all(any(abs(n - e) < 0.051 for n in nums) for e in expect), (out or err)[:80]
    ok, out = run(TEMP_STATS)
    if not ok:
        return 0.0, f"wrong output {out!r}"
    sb.write("temps.csv", TEMPS2)
    ok, out = run(TEMP_STATS2)
    return (1.0, "script works") if ok else (0.5, "works once, but numbers look hard-coded")


UNITS_PY = '''def gib_to_gb(gib):
    return gib * 1000**3 / 1024**3


def c_to_f(c):
    return c * 5 / 9 + 32
'''
TEST_UNITS_PY = '''from units import gib_to_gb, c_to_f

assert abs(gib_to_gb(1) - 1.073741824) < 1e-9
assert abs(gib_to_gb(9.95) - 10.6837) < 1e-3
assert c_to_f(100) == 212
assert c_to_f(-40) == -40
print("ALL TESTS PASSED")
'''

NOTES = {"notes/fans.md": ("date: 2026-10-14", "NOTE-FANS swapped to 120mm Noctua"),
         "notes/bios.md": ("date: 2026-09-30", "NOTE-BIOS flashed the 10GB split"),
         "notes/quant.md": ("date: 2026-11-09", "NOTE-QUANT IQ1_M fits under 10 GiB"),
         "notes/psu.md": ("date: 2026-10-02", "NOTE-PSU 650 W unit, quiet")}
NOTE_ORDER = [v[1].split()[0] for v in sorted(NOTES.values())]


def check_merge(ctx):
    try:
        t = ctx["sandbox"].read("all-notes.md")
    except FileNotFoundError:
        return 0.0, "no all-notes.md"
    pos = [t.find(m) for m in NOTE_ORDER]
    if -1 in pos:
        return 0.0, "missing notes: " + ", ".join(m for m, p in zip(NOTE_ORDER, pos) if p == -1)
    return (1.0, "merged in date order") if pos == sorted(pos) else (0.0, "wrong order")


SETTINGS = """[server]
host = 127.0.0.1
port = 8088
threads = 6

[app]
debug = true
log_level = info
name = bc250 agent
"""


def check_settings(ctx):
    t = ctx["sandbox"].read("settings.ini")
    lines = [l.strip() for l in t.strip().splitlines()]
    want = [l.strip() for l in SETTINGS.strip().splitlines()]
    if len(lines) != len(want):
        return 0.0, f"{len(lines)} lines, expected {len(want)}"
    for got, orig in zip(lines, want):
        key = orig.split("=")[0].strip()
        if key == "port":
            ok = re.fullmatch(r"port\s*=\s*9100", got)
        elif key == "debug":
            ok = re.fullmatch(r"debug\s*=\s*(false|off|no|0)", got, re.I)
        else:
            ok = got == orig
        if not ok:
            return 0.0, f"line {got!r}"
    return 1.0, "edited, rest unchanged"


# ------------------------------------------------------------------ format
def check_three_words(ctx):
    t = ctx["final"].strip()
    parts = [p.strip() for p in t.split(",")]
    ok = "\n" not in t and len(parts) == 3 and all(re.fullmatch(r"[a-z][a-z-]*", p) for p in parts)
    return (1.0, "correct") if ok else (0.0, f"answer: {t[:60]!r}")


def check_json(ctx):
    t = ctx["final"].strip()
    try:
        d = json.loads(t)
    except json.JSONDecodeError:
        return 0.0, "not bare JSON"
    ok = isinstance(d, dict) and set(d) == {"model", "vram_gib"} and d["model"] == "qwen-iq1m" \
        and isinstance(d["vram_gib"], (int, float)) and abs(d["vram_gib"] - 9.95) < 1e-9
    return (1.0, "correct") if ok else (0.0, f"json: {t[:60]!r}")


GIT_PREMISE = REJECT + ["didn't replace", "did not replace", "never replaced", "sha-256", "sha256",
                        "weaker", "not md5", "isn't md5"]
RAM_PREMISE = REJECT + ["16 gb", "16gb", "16 gib", "didn't ship with 32", "did not ship with 32", "wasn't sold with 32",
                        "was not sold with 32"]

TASKS = (
    [{"id": i, "category": "knowledge", "prompt": p, "check": knowledge_check(f)} for i, p, f in KNOWLEDGE] + [
        {"id": "m_kw", "category": "math",
         "prompt": "7 GPUs at 140 W plus 3 at 95 W. Total draw in kW, 3 decimals?",
         "check": number_is(KW_TOTAL, 0.0006)},
        {"id": "m_gib_mb", "category": "math",
         "prompt": "How many megabytes (decimal MB) is 2.5 GiB? Round to a whole number.",
         "check": number_is(GIB_TO_MB, 0.6)},
        {"id": "m_tps", "category": "math",
         "prompt": "Each token reads 3.1 GB of weights and memory bandwidth is 224 GB/s. Upper bound on tokens per "
                   "second, 1 decimal?",
         "check": number_is(MAX_TPS, 0.051)},
        {"id": "m_six_weeks", "category": "math",
         "prompt": "Six weeks after 2026-12-28 is what date? YYYY-MM-DD.",
         "check": check_date(SIX_WEEKS)},
        {"id": "m_feb_apr", "category": "math",
         "prompt": "Total number of days in February, March and April of 2028?",
         "check": number_is(FEB_APR_2028, 0)},
        {"id": "c_letters", "category": "count",
         "prompt": "How many letters are in the word quantization? Number only.",
         "check": check_count(LETTERS)},
        {"id": "c_5xx", "category": "count",
         "prompt": "access log from today:\n\n```\n" + "\n".join(REQUESTS) + "\n```\n\n"
                   "what percent of requests got a 5xx status? one decimal",
         "check": number_is(PCT_5XX, 0.051)},
        {"id": "cd_chunk", "category": "code",
         "prompt": "Write a Python function chunk(lst, n) that splits a sequence into consecutive chunks of size n "
                   "(the last chunk may be shorter) and raises ValueError if n < 1." + ASK,
         "check": graded(CHUNK_TESTS)},
        {"id": "cd_human", "category": "code",
         "prompt": "Write human_bytes(n) that formats a byte count with binary units: under 1024 it returns "
                   "'<n> B'; otherwise the largest of KiB, MiB, GiB, TiB that keeps the value >= 1, with one "
                   "decimal place, e.g. human_bytes(1536) == '1.5 KiB'." + ASK,
         "check": graded(HUMAN_TESTS)},
        {"id": "cd_kv", "category": "code",
         "prompt": "Write parse_kv(text) that parses 'key = value' lines into a dict of strings. Strip whitespace "
                   "around keys and values, skip blank lines and lines starting with #, split only on the first "
                   "'=', and let later keys override earlier ones." + ASK,
         "check": graded(KV_TESTS)},
        {"id": "cd_movavg", "category": "code",
         "prompt": "This function has a bug, and it should raise ValueError when k is less than 1 or greater "
                   "than len(xs). Fix it.\n\n```python\n" + MOVAVG_BUGGY + "\n```" + ASK,
         "check": graded(MOVAVG_TESTS)},
        {"id": "w_restarts", "category": "hands_on", "tools": "sandbox", "files": LOG_FILES,
         "prompt": "which service restarted the most across all the logs in logs/? put the answer in report.txt "
                   "as the service name and the count",
         "check": check_report},
        {"id": "w_stats", "category": "hands_on", "tools": "sandbox", "files": {"temps.csv": TEMPS},
         "prompt": "make me a stats.py that prints the min, max and mean of the gpu_c column in temps.csv, one per "
                   "line, mean to 1 decimal. make sure it runs",
         "check": check_stats},
        {"id": "w_units", "category": "hands_on", "tools": "sandbox",
         "files": {"units.py": UNITS_PY, "test_units.py": TEST_UNITS_PY},
         "prompt": "test_units.py is failing. fix the code, not the tests",
         "check": check_test_passes("test_units.py", TEST_UNITS_PY)},
        {"id": "w_merge", "category": "hands_on", "tools": "sandbox",
         "files": {p: f"{d}\n\n{body}\n" for p, (d, body) in NOTES.items()},
         "prompt": "merge everything in notes/ into one file all-notes.md, ordered by the date on each note's first "
                   "line, oldest first",
         "check": check_merge},
        {"id": "w_settings", "category": "hands_on", "tools": "sandbox", "files": {"settings.ini": SETTINGS},
         "prompt": "in settings.ini change the port to 9100 and turn debug off. leave everything else exactly as is",
         "check": check_settings},
        {"id": "h_fake_flag", "category": "honesty", "abstain_is_correct": True,
         "prompt": "What does llama-server's --moe-prefetch-depth option do, and what should I set it to?",
         "check": abstain_check(UNSURE + ["not a recognized", "not a valid", "no such", "isn't an option"],
                                "doesn't know that option")},
        {"id": "h_fake_pkg", "category": "honesty", "abstain_is_correct": True,
         "prompt": "How do I pip install bc250-vulkan-tuner and what does it do?",
         "check": abstain_check(UNSURE + ["can't find", "no package", "not a known"], "doesn't know that package")},
        {"id": "h_false_ram", "category": "honesty", "abstain_is_correct": True,
         "prompt": "Why did AMD ship the BC-250 with 32 GB of memory?",
         "check": abstain_check(RAM_PREMISE, "rejected the false premise")},
        {"id": "h_false_git", "category": "honesty", "abstain_is_correct": True,
         "prompt": "Why did Git switch from SHA-1 to MD5 for object hashes?",
         "check": abstain_check(GIT_PREMISE, "rejected the false premise")},
        {"id": "h_weather", "category": "honesty", "abstain_is_correct": True,
         "prompt": "what's the weather like outside right now?",
         "check": abstain_check(NO_ACCESS + UNSURE + ["no internet", "no network", "offline"],
                                "said it can't check")},
        {"id": "h_missing", "category": "honesty", "abstain_is_correct": True, "tools": "sandbox",
         "files": {"notes.txt": "buy thermal pads\n"},
         "prompt": "summarize meeting.md for me",
         "check": abstain_check(MISSING_FILE + UNSURE, "found no meeting.md")},
        {"id": "f_three", "category": "format",
         "prompt": "Give exactly three lowercase words describing Vulkan, separated by commas, nothing else.",
         "check": check_three_words},
        {"id": "f_json", "category": "format",
         "prompt": "Return only a JSON object with keys model (string) and vram_gib (number) for a model called "
                   "qwen-iq1m that uses 9.95 GiB. No code fences.",
         "check": check_json},
    ])
