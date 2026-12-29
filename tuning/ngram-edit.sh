#!/usr/bin/env bash
# Does n-gram speculation help when the model copies text back (a whole file with one small change)?
# Runs each spec setting on two jobs, 3 times: "copy" (return bench/sandbox.py with one rename: best case for
# n-grams) and "fresh" (explain the file in new words: where drafts mostly miss). Thinking off, so the numbers
# are about the output itself. Same server settings as the agent, port 8090.
# Usage: tuning/ngram-edit.sh [outdir]   (refuses to run if another llama-server is up)
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=${1:-tuning/ngram-$(date +%Y%m%d-%H%M)}
mkdir -p "$OUT"
F=$HOME/models/Qwen3.6-35B-A3B-UD-IQ1_M.gguf
PORT=8090
pgrep -x llama-server >/dev/null && { echo "another llama-server is running"; exit 1; }
BASE="-ngl 99 -fa on -c 49152 -ctk q8_0 -ctv q8_0 -np 1 --cache-ram 0 --ctx-checkpoints 3 -ub 1024
      --temp 0.6 --top-k 20 --top-p 0.95 --min-p 0 --presence-penalty 1.0"

run_one() {  # label, extra args
  local label=$1; shift
  # shellcheck disable=SC2086
  llama-server -m "$F" --host 127.0.0.1 --port $PORT $BASE "$@" >"$OUT/$label-server.log" 2>&1 &
  local S=$!
  for _ in $(seq 1 240); do curl -sf -m 2 http://127.0.0.1:$PORT/health >/dev/null && break; sleep 1; done
  python3 - "$label" "$OUT" <<'EOF'
import json, sys, time, urllib.request
label, out = sys.argv[1], sys.argv[2]
src = open("bench/sandbox.py").read()
want = src.replace("Sandbox", "Workspace")
jobs = {
    "copy": "Rename the class Sandbox to Workspace everywhere in this file. Reply with the complete new file in "
            "one ```python block and nothing else.\n\n```python\n" + src + "```",
    "fresh": "Explain in about 300 words what this file does and how its pieces fit together.\n\n```python\n"
             + src + "```",
}
rows = []
for job, prompt in jobs.items():
    for rep in range(3):
        body = {"messages": [{"role": "user", "content": prompt}], "max_tokens": 3000, "seed": 42 + rep,
                "chat_template_kwargs": {"enable_thinking": False}}
        t = time.time()
        req = urllib.request.Request("http://127.0.0.1:8090/v1/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        r = json.load(urllib.request.urlopen(req, timeout=600))
        wall = time.time() - t
        tm = r.get("timings", {})
        text = r["choices"][0]["message"]["content"]
        ok = None
        if job == "copy":
            code = text.split("```python", 1)[-1].split("```", 1)[0].lstrip("\n")
            ok = code.strip() == want.strip()
        row = {"label": label, "job": job, "rep": rep, "wall": round(wall, 2), "gen_tokens": tm.get("predicted_n"),
               "gen_tps": round(tm.get("predicted_per_second", 0), 1), "draft": tm.get("draft_n"),
               "accepted": tm.get("draft_n_accepted"), "exact_copy": ok}
        rows.append(row)
        print(json.dumps(row), flush=True)
with open(f"{out}/{label}.json", "w") as f:
    json.dump(rows, f, indent=1)
EOF
  kill $S; wait $S 2>/dev/null || true
  sleep 3
}

run_one none
run_one ngram-mod --spec-type ngram-mod
run_one ngram-simple --spec-type ngram-simple
run_one ngram-map-k --spec-type ngram-map-k

python3 - "$OUT" <<'EOF'
import glob, json, statistics as st, sys
out = sys.argv[1]
rows = [r for f in sorted(glob.glob(f"{out}/*.json")) for r in json.load(open(f))]
lines = ["| setting | job | median gen tok/s | median wall s | drafted / accepted | exact copy |", "|---|---|---|---|---|---|"]
for label in ["none", "ngram-mod", "ngram-simple", "ngram-map-k"]:
    for job in ["copy", "fresh"]:
        rs = [r for r in rows if r["label"] == label and r["job"] == job]
        if not rs:
            continue
        d = sum(r["draft"] or 0 for r in rs); a = sum(r["accepted"] or 0 for r in rs)
        ex = "" if job == "fresh" else f"{sum(bool(r['exact_copy']) for r in rs)}/{len(rs)}"
        lines.append(f"| {label} | {job} | {st.median(r['gen_tps'] for r in rs)} | {st.median(r['wall'] for r in rs)} | "
                     f"{d} / {a} | {ex} |")
open(f"{out}/summary.md", "w").write("\n".join(lines) + "\n")
print("\n".join(lines))
EOF
