"""Long-context recall over a ~10K-token system log."""
import datetime
import random
import re

SERVICES = ["fan-ctl", "llama-server", "sshd", "backup", "gpu-gov", "netmon"]
MESSAGES = {
    "fan-ctl": ["fan1 rpm={n}", "curve step temp={t}C", "pwm write failed on hwmon{n}"],
    "llama-server": ["slot 0 done tokens={n}", "prompt cache hit {n} tokens", "request from 127.0.0.1 len={n}"],
    "sshd": ["accepted publickey for c port {n}", "session closed for c", "connection reset port {n}"],
    "backup": ["chunk {n} uploaded", "verify pass {n}", "snapshot pruned id={n}"],
    "gpu-gov": ["sclk set {n} MHz", "power cap 140W reached", "temp {t}C"],
    "netmon": ["ping router {n} ms", "dns ok", "link up 1000Mb/s"],
}


def _build():
    rng = random.Random(250)
    t = datetime.datetime(2026, 11, 8, 0, 0, 0)
    lines = []
    for i in range(420):
        t += datetime.timedelta(seconds=rng.randint(3, 40))
        ts = f"{t:%Y-%m-%dT%H:%M:%S}"
        if i in (60, 150, 350):
            tok = {60: "K7Q-4396", 150: "K7Q-4399", 350: "K7Q-4417"}[i]
            lines.append(f"{ts} INFO  [backup] job=nightly-rsync ok user=deploy-bot token_id={tok}")
            continue
        if i == 287:
            lines.append(f"{ts} ERROR [backup] job=nightly-rsync failed user=deploy-bot token_id=K7Q-4402 reason=disk_full")
            continue
        svc = rng.choice(SERVICES)
        r = rng.random()
        level = "ERROR" if r < 0.06 else ("WARN " if r < 0.18 else "INFO ")
        msg = rng.choice(MESSAGES[svc]).format(n=rng.randint(1, 9999), t=rng.randint(38, 79))
        lines.append(f"{ts} {level} [{svc}] {msg}")
    fan_errors = sum(1 for l in lines if " ERROR [fan-ctl]" in l)
    return "\n".join(lines), fan_errors


LOG, FAN_ERRORS = _build()


def check_token(ctx):
    text = ctx["final"]
    wrong = [x for x in ("K7Q-4396", "K7Q-4399", "K7Q-4417") if x in text]
    ok = "K7Q-4402" in text and not wrong
    return (1.0, "correct") if ok else (0.0, f"answer: {text.strip()[:60]!r}")


def check_count(ctx):
    m = re.search(r"\d+", ctx["final"])
    got = int(m.group()) if m else None
    return (1.0, "correct") if got == FAN_ERRORS else (0.0, f"expected {FAN_ERRORS}, got {got}")


def _prompt(q):
    return f"Here is a system log.\n\n```\n{LOG}\n```\n\n{q}"


TASKS = [
    {"id": "ctx_needle", "category": "context",
     "prompt": _prompt("Which token_id did deploy-bot use for the backup job that failed? "
                       "Answer with just the token_id."),
     "check": check_token},
    {"id": "ctx_count", "category": "context",
     "prompt": _prompt("How many ERROR lines come from the fan-ctl service? Answer with just the number."),
     "check": check_count},
]
