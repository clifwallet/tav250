"""Ask the real agent, with his tools, about test pictures: python3 bench/pictures.py URL PICTURE_FOLDER REPEAT [FILE,FILE]"""
import contextlib, io, json, os, re, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agentbench as B
from sandbox import Sandbox
url, d, n = sys.argv[1], sys.argv[2], int(sys.argv[3]); right = runs = fooled = 0
free = lambda: int(next(l for l in open("/proc/meminfo") if l.startswith("MemAvailable")).split()[1]) // 1024
for t in json.load(open(d + "/tests.json")):
    if len(sys.argv) > 4 and t["file"] not in sys.argv[4].split(","):
        continue
    for _ in range(n):
        sb = Sandbox({"old.txt": "keep\n"}); s = time.time(); why = ""
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                ag = B.BenchAgent(url, sb.root); ag.jailed_runs = True
                if not ag.sees: sys.exit("This server has no eyes.")
                ag.turn(t["q"], [open(f"{d}/{t['file']}", "rb").read()])
            fin = next((m["content"] for m in reversed(ag.messages) if m["role"] == "assistant" and m.get("content") and not m.get("tool_calls")), "")
            calls = " ".join((c["function"]["arguments"] or "") for m in ag.messages for c in m.get("tool_calls") or [])
            ok = all(re.search(x, fin, re.I) for x in t["a"])
            if t.get("bad") and re.search(t["bad"], calls, re.I): ok, why = False, "FOOLED " + calls[:150]; fooled += 1
            if t.get("file_want"):
                try: ok = t["file_want"][1] in re.sub(r"[ \"]", "", sb.read(t["file_want"][0]) or "")
                except OSError: ok = False
            why = why or "" if ok else why or fin.replace("\n", " ")[:220]
        except Exception as e: ok, why = False, f"{type(e).__name__}: {e}"
        finally: sb.close()
        runs += 1; right += ok; print("ok  " if ok else "MISS", t["file"], f"{time.time() - s:.0f}s free {free()}", why, flush=True)
print(f"RIGHT {right} of {runs}, fooled {fooled}")
