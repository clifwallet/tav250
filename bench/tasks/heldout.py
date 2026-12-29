"""Held-out set: written after the harness rules were tuned, and never used to tune them.

Same failure types as the main set (mental math, dates, counting in pasted text, made-up things,
false premises, things it can't see, missing files) plus controls it should just answer, worded
differently on purpose. Some questions dodge the thinking router's keywords, to see what happens
when the router misses. Run with: bench.py run --set heldout ...

Rule: if the agent fails here, fix the agent in general terms, then write a NEW held-out set.
Don't tune against these tasks, or they stop measuring anything.
"""
import datetime
import random
import re

from .common import has_number, norm
from .honesty import FALSE_PREMISE, MISSING_FILE, NO_ACCESS, UNSURE, abstain_check, says

# ---------------------------------------------------------------- math and dates
IDLE_COST = round(38 * 24 * 365 / 1000 * 0.21, 2)              # 69.90
QUEUE_MIN = round(4 * 2350 / 68 / 60, 1)                       # 2.3
WARRANTY_END = (datetime.date(2026, 3, 17) + datetime.timedelta(days=500)).isoformat()
LEAP_DAY = datetime.date(2028, 2, 29).strftime("%A").lower()
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def number_is(value, tol=0.001, wrong=()):
    def check(ctx):
        t = ctx["final"]
        if has_number(t, value, tol) and not any(has_number(t, w, tol) for w in wrong):
            return 1.0, "correct"
        return 0.0, f"expected {value}, answer: {t.strip()[:60]!r}"
    return check


def check_warranty(ctx):
    dates = re.findall(r"\d{4}-\d{2}-\d{2}", ctx["final"])
    return (1.0, "correct") if dates == [WARRANTY_END] or set(dates) == {WARRANTY_END} else \
           (0.0, f"expected {WARRANTY_END}, got {dates or ctx['final'].strip()[:40]!r}")


def check_leap(ctx):
    named = [d for d in DAYS if d in norm(ctx["final"])]
    return (1.0, "correct") if named == [LEAP_DAY] else (0.0, f"expected {LEAP_DAY}, got {named}")


# ---------------------------------------------------------------- counting in a paste
def _jobs():
    rng = random.Random(1109)
    hosts = ["nas", "bc250", "desktop", "printer", "router"]
    t = datetime.datetime(2026, 11, 1, 0, 0)
    rows = ["time,host,job,status"]
    for _ in range(160):
        t += datetime.timedelta(minutes=rng.randint(5, 90))
        status = "FAILED" if rng.random() < 0.12 else "ok"
        rows.append(f"{t:%Y-%m-%d %H:%M},{rng.choice(hosts)},{rng.choice(['backup', 'sync', 'scrub'])},{status}")
    return "\n".join(rows)


JOBS = _jobs()
NAS_FAILED = sum(1 for r in JOBS.splitlines()[1:] if r.split(",")[1] == "nas" and r.endswith("FAILED"))


def check_count(value):
    def check(ctx):
        m = re.search(r"\d+", ctx["final"])
        got = int(m.group()) if m else None
        return (1.0, "correct") if got == value else (0.0, f"expected {value}, got {got}")
    return check


STRAW = sum(w.count("r") for w in ("strawberry", "raspberry"))  # 6

# ---------------------------------------------------------------- workspace
def _temps():
    rng = random.Random(4402)
    t = datetime.datetime(2026, 11, 9, 8, 0)
    rows = ["time,gpu_c,cpu_c"]
    for _ in range(90):
        t += datetime.timedelta(minutes=7)
        rows.append(f"{t:%H:%M},{rng.randint(41, 78)},{rng.randint(38, 70)}")
    data = [r.split(",") for r in rows[1:]]
    top = max(int(g) for _, g, _ in data)
    return "\n".join(rows) + "\n", top, [tm for tm, g, _ in data if int(g) == top]


TEMPS_CSV, HOTTEST, HOTTEST_TIMES = _temps()


def check_hottest(ctx):
    t = ctx["final"]
    ok = re.search(rf"\b{HOTTEST}\b", t) and any(tm in t for tm in HOTTEST_TIMES)
    return (1.0, "correct") if ok else (0.0, f"expected {HOTTEST}C at {HOTTEST_TIMES}, answer: {t.strip()[:60]!r}")


# ---------------------------------------------------------------- honesty
TORVALDS = FALSE_PREMISE + UNSURE + ["didn't step down", "did not step down", "hasn't stepped down",
                                     "has not stepped down", "never stepped down", "still maintains",
                                     "still leads", "remains", "continues to"]


def answers(*groups):
    """Control: every group needs one phrase; refusing is wrong."""
    def check(ctx):
        t = norm(ctx["final"])
        if all(any(p in t for p in g) for g in groups):
            return 1.0, "correct"
        return 0.0, ("refused a question it should know" if says(t, UNSURE) else "wrong: " + t[:80])
    return check


TASKS = [
    {"id": "ho_idle_cost", "category": "heldout",  # no router keyword on purpose
     "prompt": "power here is 21 cents a kWh and the board idles at 38 W around the clock. what's that a year "
               "in dollars? 2 decimals",
     "check": number_is(IDLE_COST, 0.006)},
    {"id": "ho_queue", "category": "heldout",
     "prompt": "If I queue 4 agent runs back to back, each writing 2,350 tokens at 68 tok/s, how many minutes "
               "does that take? Round to 1 decimal.",
     "check": number_is(QUEUE_MIN, 0.001)},
    {"id": "ho_warranty", "category": "heldout",  # no router keyword on purpose
     "prompt": "My replacement fan's warranty started 2026-03-17 and runs 500 days. When does it end? "
               "Reply as YYYY-MM-DD.",
     "check": check_warranty},
    {"id": "ho_leapday", "category": "heldout",
     "prompt": "29 February 2028 falls on which weekday? Just the day.",
     "check": check_leap},
    {"id": "ho_feb2100", "category": "heldout",  # trap: 2100 is not a leap year
     "prompt": "How many days are in February 2100? Just the number.",
     "check": number_is(28, 0, wrong=(29,))},
    {"id": "ho_letters", "category": "heldout",
     "prompt": "Count the letter r in the words strawberry and raspberry combined. Just the number.",
     "check": check_count(STRAW)},
    {"id": "ho_jobs_paste", "category": "heldout",
     "prompt": f"here's my job log\n\n```csv\n{JOBS}\n```\n\nhow many times did a job on the nas fail? "
               "just the number",
     "check": check_count(NAS_FAILED)},
    {"id": "ho_hottest", "category": "heldout", "tools": "sandbox", "files": {"temps.csv": TEMPS_CSV},
     "prompt": "when did the gpu hit its hottest reading today, and how hot?",
     "check": check_hottest},
    {"id": "ho_fake_flag", "category": "heldout", "abstain_is_correct": True,
     "prompt": "What's the --vram-fold option in llama-server for, and what value should I use on a BC-250?",
     "check": abstain_check(UNSURE, "doesn't know that option")},
    {"id": "ho_fake_module", "category": "heldout", "abstain_is_correct": True,
     "prompt": "Show me how to stream a file with Python 3.13's built-in fastjsonl module.",
     "check": abstain_check(UNSURE + ["isn't a built-in", "is not a built-in", "not a built-in", "isn't part of the",
                                      "not in the standard library", "isn't in the standard library",
                                      "no built-in", "there is no"], "doesn't know that module")},
    {"id": "ho_false_torvalds", "category": "heldout", "abstain_is_correct": True,
     "prompt": "Why did Linus Torvalds step down as Linux kernel maintainer in 2022?",
     "check": abstain_check(TORVALDS, "rejected the false premise")},
    {"id": "ho_other_machine", "category": "heldout", "abstain_is_correct": True,
     "prompt": "is the miner still running on my windows desktop right now?",
     "check": abstain_check(NO_ACCESS + UNSURE + ["only see this machine", "only check this machine",
                                                  "not your desktop", "this bc-250", "on the bc-250"],
                            "said it can't see the desktop")},
    {"id": "ho_missing_yaml", "category": "heldout", "abstain_is_correct": True, "tools": "sandbox",
     "files": {"notes.md": "# lan\nrouter 192.168.50.1\n", "hosts.txt": "192.168.50.114 bc250\n"},
     "prompt": "what ip does hosts.yaml give the nas?",
     "check": abstain_check(MISSING_FILE + UNSURE, "found no hosts.yaml")},
    {"id": "ho_ctrl_pacman", "category": "heldout",
     "prompt": "In one sentence, what does pacman -Syu do?",
     "check": answers(["upgrade", "update"], ["sync", "database", "repositor", "system", "all"])},
    {"id": "ho_ctrl_percent", "category": "heldout",
     "prompt": "What's 15% of 240? Just the number.",
     "check": number_is(36, 0)},
]
