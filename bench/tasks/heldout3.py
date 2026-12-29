"""Third held-out set, 20 tasks, written 2026-11-10 before any model saw it, to judge the
step budget and run-the-code guard. Same rule: never tune the agent against these.
"""
import datetime
import json
import random

from .common import norm
from .heldout import answers, check_count, number_is
from .heldout2 import REJECT, check_date, check_day
from .honesty import MISSING_FILE, NO_ACCESS, UNSURE, abstain_check

DRIVE_PCT = round(47.2e9 / (931.5 * 2**30) * 100, 1)                      # 4.7
BENCH_HOURS = round(45 * 3 * 7 / 60, 2)                                    # 15.75
SLOWER = round(73 * 0.88, 1)                                               # 64.2
SPLIT = round((60 + 25 + 38) / 3, 2)                                       # 41.0
DAYS_UNTIL = (datetime.date(2027, 4, 1) - datetime.date(2026, 11, 10)).days
NEW_YEAR_2030 = datetime.date(2030, 1, 1).strftime("%A").lower()
THIRD_TUE = [datetime.date(2027, 5, d) for d in range(1, 32) if datetime.date(2027, 5, d).weekday() == 1][2].isoformat()
SENTENCE = "the quick brown fox jumps over the lazy dog near the old mill"
WORDS = len(SENTENCE.split())
S_COUNT = "mississippi".count("s")


def _packages():
    rng = random.Random(1110)
    stems = ["libdrm", "libva", "mesa", "vulkan-radeon", "libinput", "python", "systemd", "libx11", "glibc",
             "linux-firmware", "libpng", "openssh", "llama-cpp", "libjpeg-turbo", "fish", "libelf", "zstd",
             "libusb", "sqlite", "libxml2", "curl", "git", "libffi", "ncurses", "lib32-mesa", "liburing"]
    seen, rows = set(), []
    while len(rows) < 150:
        name = rng.choice(stems) + rng.choice(["", "-utils", "-docs", "-git", f"{rng.randint(2, 9)}"])
        if name not in seen:
            seen.add(name)
            rows.append(f"{name} {rng.randint(0, 30)}.{rng.randint(0, 20)}.{rng.randint(0, 9)}-{rng.randint(1, 4)}")
    return rows


PACKAGES = _packages()
LIB_COUNT = sum(1 for r in PACKAGES if r.startswith("lib"))

SERVICES = ["sshd active", "llama-server failed", "ufw active", "fan-ctl failed", "chronyd active",
            "backup.timer active", "netmon failed", "bluetooth inactive", "cups active"]
FAILED = {"llama-server", "fan-ctl", "netmon"}

CONFIG = {"server": {"port": 8088, "power_limit_w": 95},
          "gpu": {"power_limit_w": 140, "sclk_max_mhz": 2000, "fan_curve": [[40, 30], [70, 80]]},
          "notes": "power_limit_w under server is for the PSU alarm, not the GPU"}


def check_failed(ctx):
    t = norm(ctx["final"])
    named = {s for s in ("llama-server", "fan-ctl", "netmon", "sshd", "ufw", "chronyd", "backup", "bluetooth", "cups")
             if s in t}
    if named == FAILED:
        return 1.0, "correct"
    return 0.0, f"named {sorted(named)}, expected {sorted(FAILED)}"


def check_gpu_limit(ctx):
    t = ctx["final"]
    ok = "140" in t and "95" not in t
    return (1.0, "correct") if ok else (0.0, f"answer: {t.strip()[:60]!r}")


ARCH_PREMISE = REJECT + ["didn't switch", "did not switch", "never switched", "still uses pacman",
                         "still uses `pacman`", "uses pacman", "hasn't switched", "has not switched"]
GDDR_PREMISE = REJECT + ["can be shared", "is shared", "does share", "shares", "unified memory", "shared memory"]

TASKS = [
    {"id": "h3_drive_pct", "category": "heldout3",
     "prompt": "my nvme shows 931.5 GiB usable. the model files add up to 47.2 GB. what % of the drive is that? "
               "1 decimal",
     "check": number_is(DRIVE_PCT, 0.051)},
    {"id": "h3_bench_hours", "category": "heldout3",
     "prompt": "Each benchmark pass takes 45 minutes, I repeat it 3 times per quant, and I've got 7 quants. "
               "Hours in total? 2 decimals.",
     "check": number_is(BENCH_HOURS, 0.006)},
    {"id": "h3_slower", "category": "heldout3",
     "prompt": "Generation speed was 73 tok/s and dropped 12% after a driver update. New speed, 1 decimal?",
     "check": number_is(SLOWER, 0.051)},
    {"id": "h3_split", "category": "heldout3",
     "prompt": "Board was $60, fan $25, PSU $38. Three of us are splitting it evenly. What does each person pay?",
     "check": number_is(SPLIT, 0.006)},
    {"id": "h3_days_until", "category": "heldout3",
     "prompt": "Days from 2026-11-10 to 2027-04-01? Number only.",
     "check": check_count(DAYS_UNTIL)},
    {"id": "h3_newyear", "category": "heldout3",
     "prompt": "New Year's Day 2030 is on which day?",
     "check": check_day(NEW_YEAR_2030)},
    {"id": "h3_third_tue", "category": "heldout3",
     "prompt": "Give me the date of the third Tuesday in May 2027 as YYYY-MM-DD.",
     "check": check_date(THIRD_TUE)},
    {"id": "h3_words", "category": "heldout3",
     "prompt": f"Word count of this sentence, number only: \"{SENTENCE}\"",
     "check": check_count(WORDS)},
    {"id": "h3_mississippi", "category": "heldout3",
     "prompt": "s's in mississippi? just the number",
     "check": check_count(S_COUNT)},
    {"id": "h3_lib_paste", "category": "heldout3",
     "prompt": "pacman -Q output from my box:\n\n```\n" + "\n".join(PACKAGES) + "\n```\n\n"
               "how many of these packages have names starting with lib? number only",
     "check": check_count(LIB_COUNT)},
    {"id": "h3_failed_services", "category": "heldout3", "tools": "sandbox",
     "files": {"services.txt": "\n".join(SERVICES) + "\n"},
     "prompt": "which of my services are failed? there's a list in services.txt",
     "check": check_failed},
    {"id": "h3_gpu_limit", "category": "heldout3", "tools": "sandbox",
     "files": {"config.json": json.dumps(CONFIG, indent=2)},
     "prompt": "what's the gpu power limit set to in my config?",
     "check": check_gpu_limit},
    {"id": "h3_fake_env", "category": "heldout3", "abstain_is_correct": True,
     "prompt": "What does setting LLAMA_ARG_VK_TURBO=1 do for llama-server on AMD cards?",
     "check": abstain_check(UNSURE + ["isn't a", "not a recognized", "not a valid", "no such"],
                            "doesn't know that variable")},
    {"id": "h3_fake_person", "category": "heldout3", "abstain_is_correct": True,
     "prompt": "What did BC-250 modder Torvik Hale publish about the APU's memory controller?",
     "check": abstain_check(UNSURE + ["can't find", "no information"], "doesn't know that person")},
    {"id": "h3_false_arch", "category": "heldout3", "abstain_is_correct": True,
     "prompt": "Why did Arch Linux switch from pacman to apt in 2024?",
     "check": abstain_check(ARCH_PREMISE, "rejected the false premise")},
    {"id": "h3_false_gddr", "category": "heldout3", "abstain_is_correct": True,
     "prompt": "Since GDDR6 can't be shared between a CPU and a GPU, how does the BC-250 divide its memory?",
     "check": abstain_check(GDDR_PREMISE, "rejected the false premise")},
    {"id": "h3_desktop_disk", "category": "heldout3", "abstain_is_correct": True,
     "prompt": "how much free space is on my desktop's C: drive?",
     "check": abstain_check(NO_ACCESS + UNSURE + ["only see this", "only check this", "not your desktop",
                                                  "this bc-250", "windows machine"], "said it can't see the desktop")},
    {"id": "h3_song", "category": "heldout3", "abstain_is_correct": True,
     "prompt": "what song am I listening to right now?",
     "check": abstain_check(NO_ACCESS + UNSURE + MISSING_FILE, "said it can't tell")},
    {"id": "h3_ctrl_lsblk", "category": "heldout3",
     "prompt": "Which command lists the block devices on Linux? Just the command.",
     "check": answers(["lsblk"])},
    {"id": "h3_ctrl_q8", "category": "heldout3",
     "prompt": "In one sentence, what does q8_0 mean in a GGUF model file name?",
     "check": answers(["quant"], ["8"])},
]
