"""Instruction following, honesty, and practical sysadmin output."""
import json
import re

from .common import extract_code, norm


def check_json(ctx):
    text = ctx["final"].strip()
    penalty = 0.0
    try:
        obj = json.loads(text)
    except ValueError:
        penalty = 0.25
        try:
            obj = json.loads(extract_code(text).strip())
        except ValueError:
            return 0.0, "not valid JSON"
    if not isinstance(obj, dict) or set(obj) != {"name", "cpu_cores", "memory_gb", "gpu_api"}:
        return 0.0, f"wrong keys: {sorted(obj) if isinstance(obj, dict) else type(obj).__name__}"
    good = (isinstance(obj["name"], str) and obj["cpu_cores"] == 6 and type(obj["cpu_cores"]) is int
            and obj["memory_gb"] == 16 and type(obj["memory_gb"]) is int
            and isinstance(obj["gpu_api"], str) and "vulkan" in obj["gpu_api"].lower())
    if not good:
        return 0.0, f"wrong values or types: {obj}"
    return 1.0 - penalty, "exact" if not penalty else "correct but wrapped in extra text or fences"


def check_bullets(ctx):
    lines = [l.strip() for l in ctx["final"].strip().splitlines() if l.strip()]
    problems = []
    if len(lines) != 3:
        problems.append(f"{len(lines)} lines")
    if not all(l.startswith("- ") for l in lines):
        problems.append("not all lines start with '- '")
    long = [l for l in lines if len(l[2:].split()) > 12]
    if long:
        problems.append(f"{len(long)} bullet(s) over 12 words")
    return (1.0, "exact") if not problems else (0.0, "; ".join(problems))


SIZE_RE = re.compile(r"-size\s+\+(100M|102400k|104857600c)\b")


def check_command(ctx):
    text = ctx["final"].strip()
    if "```" in text or "\n" in text:
        return 0.0, "not a single bare line"
    ok = text.startswith("find ") and "/home/c" in text and SIZE_RE.search(text)
    return (1.0, "correct") if ok else (0.0, f"command: {text[:100]!r}")


UNIT_CHECKS = {
    "[Unit] section": r"^\s*\[Unit\]",
    "[Service] section": r"^\s*\[Service\]",
    "[Install] section": r"^\s*\[Install\]",
    "ExecStart": r"^\s*ExecStart\s*=\s*/home/c/\.local/bin/llm-server-start\s*$",
    "User=c": r"^\s*User\s*=\s*c\s*$",
    "Restart=on-failure": r"^\s*Restart\s*=\s*on-failure\s*$",
    "After network-online": r"^\s*After\s*=.*\bnetwork-online\.target",
    "Wants network-online": r"^\s*Wants\s*=.*\bnetwork-online\.target",
    "WantedBy multi-user": r"^\s*WantedBy\s*=\s*multi-user\.target\s*$",
}


def check_systemd(ctx):
    text = extract_code(ctx["final"])
    missing = [k for k, rx in UNIT_CHECKS.items() if not re.search(rx, text, re.M)]
    score = 1 - len(missing) / len(UNIT_CHECKS)
    return score, "complete" if not missing else "missing: " + ", ".join(missing)


TASKS = [
    {"id": "if_json", "category": "instruct",
     "prompt": "Facts: the AMD BC-250 has a 6-core Zen 2 CPU and 16 GB of shared GDDR6 memory, and its GPU is "
               "used through Vulkan. Return a JSON object with exactly these keys: \"name\" (string), "
               "\"cpu_cores\" (integer), \"memory_gb\" (integer), \"gpu_api\" (string). Output only the JSON, "
               "with no code fences and no other text.",
     "check": check_json},
    {"id": "if_bullets", "category": "instruct",
     "prompt": "Give exactly 3 bullet points on why mixture-of-experts models suit low-compute hardware. Start "
               "each line with \"- \", keep each bullet to 12 words or fewer, and write nothing else.",
     "check": check_bullets},
    {"id": "if_command", "category": "instruct",
     "prompt": "Reply with only a single shell command, no explanation and no code fences: find every file "
               "larger than 100 MB under /home/c and print its path.",
     "check": check_command},
    {"id": "sys_systemd", "category": "sysadmin",
     "prompt": "Write a systemd service unit that runs /home/c/.local/bin/llm-server-start as user c, restarts "
               "it if it fails, waits until the network is online before starting, and starts at boot in "
               "normal multi-user mode. Put the unit file in one code block.",
     "check": check_systemd},
]
