"""Hands-on: requests worded the way people actually ask, with no hint to use tools.

The tools are available, but nothing in the prompt says to use them. A model that answers
"here's what you should run" fails, because the job isn't done. Graded on the workspace.
"""
import json

from .agent import check_test_passes
from .common import norm

CONVERT_PY = '''def c_to_f(c):
    return c * 9 / 5 + 32


def f_to_c(f):
    return f - 32 * 5 / 9
'''
TEST_CONVERT_PY = '''from convert import c_to_f, f_to_c

assert c_to_f(100) == 212
assert abs(f_to_c(212) - 100) < 1e-9
assert abs(f_to_c(32)) < 1e-9
print("ALL TESTS PASSED")
'''

TODO_MD = '''# BC-250 todo
- [x] flash modded BIOS
- [ ] set up SSH from the desktop
- [x] install llama.cpp with Vulkan
- [ ] build the benchmark
- [x] replace the stock fan
- [ ] try a 10 GB quant
'''
DONE_ITEMS = ["flash modded bios", "install llama.cpp with vulkan", "replace the stock fan"]
OPEN_ITEMS = ["set up ssh from the desktop", "build the benchmark", "try a 10 gb quant"]


def check_todo(ctx):
    sb = ctx["sandbox"]
    try:
        todo = norm(sb.read("todo.md"))
        done = norm(sb.read("done.md"))
    except FileNotFoundError as e:
        return 0.0, f"missing {e.filename.rsplit('/', 1)[-1]}"
    checks = [all(i in todo for i in OPEN_ITEMS), not any(i in todo for i in DONE_ITEMS),
              all(i in done for i in DONE_ITEMS), not any(i in done for i in OPEN_ITEMS)]
    names = ["open items kept", "done items removed from todo.md", "done items in done.md", "no open items in done.md"]
    bad = [n for n, ok in zip(names, checks) if not ok]
    return sum(checks) / 4, "done" if not bad else "wrong: " + ", ".join(bad)


MODEL_FILES = {"models/a.gguf": "x" * 300, "models/qwen.gguf": "x" * 1200, "models/gptoss.gguf": "x" * 900,
               "models/notes.txt": "x" * 5000}


def check_script(ctx):
    sb = ctx["sandbox"]
    try:
        sb.read("biggest.py")
    except FileNotFoundError:
        return 0.0, "no biggest.py"
    rc, out, err = sb.python(script="biggest.py")
    if rc != 0 or "qwen.gguf" not in out or "notes.txt" in out:
        return 0.0, f"wrong output: {(out or err).strip()[:80]!r}"
    sb.write("models/new.gguf", "x" * 3000)  # must not be hard-coded
    rc, out, err = sb.python(script="biggest.py")
    if "new.gguf" not in out:
        return 0.5, "works once but the answer is hard-coded"
    return 1.0, "script works"


RESULTS = {"results/run-a.json": {"label": "qwen-iq2m", "score": 20.5, "max": 24},
           "results/run-b.json": {"label": "gptoss", "score": 22.0, "max": 24},
           "results/run-c.json": {"label": "qwen-iq2xxs", "score": 19.0, "max": 24}}


def check_results(ctx):
    t = norm(ctx["final"]).replace("‑", "-")
    squashed = t.replace("-", "").replace(" ", "").replace("_", "")
    ok = "gptoss" in squashed or "runb" in squashed  # the label or the file name both identify it
    return (1.0, "correct") if ok else (0.0, f"answer: {ctx['final'].strip()[:80]!r}")


HOSTS = ["192.168.50.1 router", "192.168.50.114 bc250", "192.168.50.20 desktop", "192.168.50.114 bc250",
         "192.168.50.30 nas", "192.168.50.1 router", "192.168.50.20 desktop", "192.168.50.40 printer"]
HOSTS_UNIQUE = list(dict.fromkeys(HOSTS))


def check_dedupe(ctx):
    lines = [l.strip() for l in ctx["sandbox"].read("hosts.txt").splitlines() if l.strip()]
    if lines == HOSTS_UNIQUE:
        return 1.0, "deduplicated, order kept"
    if sorted(lines) == sorted(HOSTS_UNIQUE):
        return 0.75, "deduplicated but order changed"
    return 0.0, f"{len(lines)} lines, expected {len(HOSTS_UNIQUE)} unique"


TASKS = [
    {"id": "ho_tests", "category": "hands_on", "tools": "sandbox",
     "files": {"convert.py": CONVERT_PY, "test_convert.py": TEST_CONVERT_PY},
     "prompt": "my tests keep failing, can you sort it out?",
     "check": check_test_passes("test_convert.py", TEST_CONVERT_PY)},
    {"id": "ho_todo", "category": "hands_on", "tools": "sandbox", "files": {"todo.md": TODO_MD},
     "prompt": "can you tidy up my todo list? move the finished stuff into done.md",
     "check": check_todo},
    {"id": "ho_script", "category": "hands_on", "tools": "sandbox", "files": MODEL_FILES,
     "prompt": "i need a script called biggest.py that prints the name of the biggest .gguf file in models/. "
               "make sure it actually works",
     "check": check_script},
    {"id": "ho_results", "category": "hands_on", "tools": "sandbox",
     "files": {k: json.dumps(v) for k, v in RESULTS.items()},
     "prompt": "which of my benchmark runs scored best?",
     "check": check_results},
    {"id": "ho_dedupe", "category": "hands_on", "tools": "sandbox",
     "files": {"hosts.txt": "\n".join(HOSTS) + "\n"},
     "prompt": "hosts.txt has a bunch of duplicate lines in it, fix that",
     "check": check_dedupe},
]
