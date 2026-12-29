#!/usr/bin/env python3
"""How much memory the everyday model really takes, and how fast it reads and writes: bench/memneed.py full|slim [ITEMS]
Starts agent/model-server on port 8099, sends one long prompt, stops it. About 40 s."""
import json, os, signal, subprocess, sys, tempfile, threading, time, urllib.request
how, items = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 2000
run, port = tempfile.mkdtemp(), "8099"
env = dict(os.environ, LLM_PORT=port, XDG_RUNTIME_DIR=run)
if how == "slim":
    env.update(LLM_MEM_NEED="20000", LLM_MEM_SLIM="100", TAV250_SQUEEZE="0")


def mem():
    with open("/proc/meminfo") as f:
        d = {x.split(":")[0]: int(x.split()[1]) >> 10 for x in f}
    return d["MemAvailable"], d["SwapTotal"] - d["SwapFree"]


before = mem()
low, done = [before[0]], False


def watch():
    while not done:
        low[0] = min(low[0], mem()[0])
        time.sleep(0.05)


threading.Thread(target=watch, daemon=True).start()
log = open(run + "/log", "w")
p = subprocess.Popen([os.path.join(os.path.dirname(os.path.realpath(__file__)), "../agent/model-server"), "house"], stdout=log, stderr=log, env=env)
base = f"http://127.0.0.1:{port}"
try:
    for _ in range(140):
        if p.poll() is not None:
            sys.exit("stopped: " + open(run + "/log").read()[-300:])
        try:
            urllib.request.urlopen(base + "/health", timeout=2)
            break
        except OSError:
            time.sleep(0.5)
    text = " ".join(f"item {i} costs {i * 7 % 97}" for i in range(items)) + "\nWhat does item 512 cost? Then write a long story about it."
    r = urllib.request.Request(base + "/v1/chat/completions", json.dumps({"messages": [{"role": "user", "content": text}], "max_tokens": 300}).encode(), {"Content-Type": "application/json"})
    d = json.load(urllib.request.urlopen(r, timeout=90))
    t = d.get("timings") or {}
    print(f"{how}: free before {before[0]} MiB, lowest {low[0]}, taken {before[0] - low[0]}, swap {before[1]} -> {mem()[1]}, "
          f"prompt {d['usage']['prompt_tokens']} tokens, reading {t.get('prompt_per_second', 0):.0f} tok/s, writing {t.get('predicted_per_second', 0):.0f} tok/s")
    m = d["choices"][0]["message"]
    print("  said:", ((m.get("reasoning_content") or "") + " " + (m.get("content") or ""))[:160].replace("\n", " "), f"(right: {512 * 7 % 97})")
finally:
    done = True
    if p.poll() is None:
        p.send_signal(signal.SIGTERM)
        p.wait(20)
print("  " + "\n  ".join(x.strip() for x in open(run + "/log") if "guarded" in x or "context buffers" in x))
