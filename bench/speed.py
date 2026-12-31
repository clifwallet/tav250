"""How fast each model is, the way Tav runs it: python3 bench/speed.py [house dynamic backup mini moonshine]
Per model: load time, wait for the first word, writing (three jobs, twice), reading and writing with a full tab, first look at a picture.
Timed from outside, the same for both engines. Only one model fits, so they run one after another. Close Tav first.
SPEED_PIC=file.png adds the picture."""
import base64, glob, json, os, random, statistics as st, subprocess, sys, tempfile, threading, time
HERE = os.path.dirname(os.path.abspath(__file__)); URL = "http://127.0.0.1:8099"
sys.path.append(HERE + "/../agent"); import door
JOBS = {"chat": "Write 300 words about keeping a small PC cool.", "code": "Write a Python class for a binary heap with push, pop, peek and update. Code only.",
        "shell": "Explain what each line of a typical /etc/fstab for btrfs does, with an example."}


def free(): return int(next(ln for ln in open("/proc/meminfo") if ln.startswith("MemAvailable")).split()[1]) // 1024


class Watch(threading.Thread):
    """Highest chip power and temperature, lowest free memory."""
    def __init__(self):
        super().__init__(daemon=True); self.w = self.t = 0; self.low = 99999; self.on = True; self.start()

    def run(self):
        d = [h for h in glob.glob("/sys/class/hwmon/hwmon*") if open(h + "/name").read().strip() == "amdgpu"]
        while self.on:
            self.low = min(self.low, free())
            for h in d:
                for f, k, by in (("power1_average", "w", 1e6), ("power1_input", "w", 1e6), ("temp1_input", "t", 1e3)):
                    try: setattr(self, k, max(getattr(self, k), int(open(f"{h}/{f}").read()) / by))
                    except (OSError, ValueError): pass
            time.sleep(.25)


def ask(content, n):
    """(seconds to the first word, tokens per second after it, prompt tokens, tokens written)"""
    body = {"messages": [{"role": "user", "content": content}], "max_tokens": n, "temperature": .6, "stream": True, "stream_options": {"include_usage": True}}
    s, first, last, use, k = time.perf_counter(), None, None, {}, 0
    with door.call(URL + "/v1/chat/completions", json.dumps(body).encode(), timeout=400) as r:
        for ln in r:
            if not ln.startswith(b"data: {"): continue
            d = json.loads(ln[6:]); use = d.get("usage") or use
            x = (d.get("choices") or [{}])[0].get("delta") or {}
            if x.get("content") or x.get("reasoning_content"):
                last = time.perf_counter(); first = first or last; k += 1
    out = use.get("completion_tokens") or k
    return first - s, (out - 1) / (last - first) if out > 1 else 0, use.get("prompt_tokens", 0), out


def serve(mode, look):
    log = tempfile.NamedTemporaryFile("w+", delete=False); s = time.perf_counter()
    env = dict(os.environ, XDG_RUNTIME_DIR=tempfile.mkdtemp(), LLM_PORT="8099", TAV250_LOOK="1" if look else "0")
    p = subprocess.Popen([HERE + "/../agent/model-server", mode], env=env, stdout=log, stderr=log)
    while True:
        try: door.call(URL + "/health", timeout=2); return p, time.perf_counter() - s
        except OSError:
            if p.poll() is not None: sys.exit(mode + " didn't start: " + open(log.name).read()[-300:])
            time.sleep(.2)


def stop(p): p.terminate(); p.wait(); time.sleep(3)


def pages(n): return f"Log {random.random()}\n" + "\n".join(f"{i}: item {random.randint(1000, 9999)} costs {random.randint(1, 97)}" for i in range(n))


res = {}
for mode in sys.argv[1:] or ["house", "dynamic", "backup", "mini", "moonshine"]:
    p, load = serve(mode, False); w = Watch(); r = res[mode] = {"load_s": load}
    ask("Say hi.", 5)
    r["first_word_s"] = st.median(ask(f"Hi {i}! One word.", 5)[0] for i in range(3))
    r["write"] = {k: [ask(q, 400)[1] for _ in range(2)] for k, q in JOBS.items()}
    for name, n in (("2K", 130), ("8K", 540), ("20K", 1350)):
        t, sp, pt, _ = ask(pages(n) + "\nWhich item costs the most? Explain.", 200)
        r["long " + name] = {"tokens": pt, "wait_s": t, "read": pt / t, "write": sp}
    w.on = False; r.update(watts=w.w, temp=w.t, low=w.low)
    if mode != "house": stop(p); p, r["load_eyes_s"] = serve(mode, True); ask("Say hi.", 5)
    pic = os.environ.get("SPEED_PIC")
    if pic:
        c = [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(open(pic, "rb").read()).decode()}}, {"type": "text", "text": "What does it say?"}]
        t, sp, pt, _ = ask(c, 200); r["picture"] = {"tokens": pt, "wait_s": t, "write": sp}
    stop(p)
    a = [x for v in r["write"].values() for x in v]; r["write_avg"] = st.mean(a)
    print(f"{mode}: load {load:.0f} s, first word {r['first_word_s']:.2f} s, writes {r['write_avg']:.1f} ({min(a):.1f}-{max(a):.1f}) tok/s | " +
          " | ".join(f"{k[5:]}: {v['tokens']} tok, wait {v['wait_s']:.1f} s, reads {v['read']:.0f}, writes {v['write']:.1f}" for k, v in r.items() if k.startswith("long")) +
          f" | picture {r.get('picture')} | eyes load {r.get('load_eyes_s', 0):.0f} s | {w.w:.0f} W, {w.t:.0f} C, lowest free {w.low}", flush=True)
f = HERE + time.strftime("/results/speed-%Y%m%d-%H%M.json"); json.dump(res, open(f, "w"), indent=1); print("saved", f)
