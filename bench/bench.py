#!/usr/bin/env python3
"""bc250-bench: speed probes plus ~24 auto-graded real tasks for a local model behind
llama-server (or any OpenAI-compatible endpoint). Python standard library only.

  python3 bench.py run --url http://127.0.0.1:8089 --label qwen
  python3 bench.py compare results/*.json
  python3 bench.py list
"""
import argparse
import datetime
import glob
import json
import os
import platform
import random
import re
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from sandbox import Sandbox  # noqa: E402
from tasks import ALL_TASKS, TASK_SETS  # noqa: E402
from tasks.common import SANDBOX_TOOLS, abstained  # noqa: E402

DEFAULT_SYSTEM = ("You are a capable, concise assistant running locally on an AMD BC-250. Use the provided "
                  "tools when they help and answer directly when they don't. Follow output-format "
                  "instructions exactly.")
# --harness: what the agent itself will do around the model, not part of the model.
HARNESS_SYSTEM = (
    "You are a hands-on assistant running locally on an AMD BC-250 (CachyOS). You have a workspace and tools; "
    "do the work yourself instead of telling the user what to run.\n"
    "Rules:\n"
    "- Never do arithmetic, unit or money calculations, date or weekday calculations, or counting in your head. "
    "If run_python is available, compute with it and answer from its output.\n"
    "- Long pasted text is also saved as a file in the workspace. To count or search it, process that file "
    "with run_python instead of eyeballing it.\n"
    "- If you can check something yourself (does this package, file, option or command exist?), check it with "
    "your tools before answering, e.g. run `pacman -Si name` or `--help` through run_python's subprocess. Don't "
    "hand the check back to the user.\n"
    "- If you don't know something or can't verify it, say so plainly. Never invent commands, packages, "
    "options, papers, versions or facts.\n"
    "- If a question assumes something that isn't true, say that it isn't true instead of explaining it.\n"
    "- You can't see the user's machine except through your tools.\n"
    "- Follow output-format instructions exactly. If asked for only a command, a number or a name, reply with "
    "just that on one line, with no code fences.\n"
    "About this machine: the AMD BC-250 is a crypto-mining board built around a cut-down PS5-class APU "
    "(Zen 2 CPU, RDNA 2 GPU) with 16 GB of GDDR6 shared between CPU and GPU. AMD has never offered official "
    "ROCm support for it; local LLMs run through llama.cpp's Vulkan backend.")
NUDGE = "You stopped without replying. Give your final answer now."
STEP_BUDGET = 8  # passing tasks used <= 7 tool calls; runaway exploration used 12-13
FORCE_ANSWER = ("You've made {} tool calls. Stop exploring and answer now from what you found. If it didn't "
                "settle the question, say plainly that you don't know or couldn't verify it.")
CODE_RAN = ("I ran the code in your reply. It printed:\n{}\nGive your final answer based on this output, in the "
            "format I asked for.")
PY_BLOCK = re.compile(r"```(?:python|py)\s*\n(.*?)```", re.S)


def run_reply_code(sandbox, content):
    """If a reply is mostly a Python block (an answer written as code, not run), run it.
    Returns the printed output, or None when this isn't that case or nothing was printed."""
    blocks = PY_BLOCK.findall(content or "")
    prose = PY_BLOCK.sub("", content or "").strip()
    if not blocks or len(prose) > 80:
        return None
    rc, out, _ = sandbox.python("\n\n".join(blocks), timeout=15)
    return out.strip()[:2000] if rc == 0 and out.strip() else None
PASTE_RE = re.compile(r"```[^\n]*\n(.*?)```", re.S)
THINK_HINTS = re.compile(r"how (many|much|long)|\bcost|calculat|\btotal\b|average|percent|day of the week|weekday|"
                         r"who owns|\bsolve\b|\bprove\b|\d\s*[-+*/×]\s*\d", re.I)


def save_pastes(prompt, min_chars=2000):
    """Long fenced pastes also go into the workspace as paste1.txt, ... so the model can process them with code."""
    files = {}

    def note(m):
        if len(m.group(1)) < min_chars:
            return m.group(0)
        name = f"paste{len(files) + 1}.txt"
        files[name] = m.group(1)
        return m.group(0) + f"\n(The harness also saved this paste in the workspace as {name}.)"
    return PASTE_RE.sub(note, prompt), files


def wants_thinking(prompt):
    """Per-turn thinking router: think only for math, dates, counting and logic. Looks at the question, not pastes."""
    return bool(THINK_HINTS.search(PASTE_RE.sub("", prompt)))


THINK_RE = re.compile(r"<think>.*?</think>\s*", re.S)
TOOL_TEXT_RE = re.compile(r"tool_call|<function[=>]|\"name\"\s*:\s*\"(list_files|read_file|write_file|run_python|get_weather)")


# --------------------------------------------------------------------------- client
class Reply:
    def __init__(self):
        self.content, self.reasoning, self.calls = "", "", []
        self.timings, self.finish, self.error = {}, None, None
        self.wall = self.ttft_any = self.ttft_visible = None


class Client:
    def __init__(self, url, timeout=900, seed=42, extra=None):
        self.url, self.timeout, self.seed, self.extra = url.rstrip("/"), timeout, seed, extra or {}

    def get(self, path):
        with urllib.request.urlopen(self.url + path, timeout=10) as r:
            return json.load(r)

    def chat(self, messages, tools=None, max_tokens=4096, cache_prompt=True, think=None):
        body = {"model": "bench", "messages": messages, "stream": True, "max_tokens": max_tokens,
                "seed": self.seed, "cache_prompt": cache_prompt}
        if tools:
            body["tools"] = tools
        body.update(self.extra)
        if think is not None:
            body["chat_template_kwargs"] = {**body.get("chat_template_kwargs", {}), "enable_thinking": think}
        req = urllib.request.Request(self.url + "/v1/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        rep, content, reasoning, slots = Reply(), [], [], {}
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                for raw in r:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    chunk = json.loads(data)
                    if chunk.get("timings"):
                        rep.timings = chunk["timings"]
                    now = time.perf_counter() - t0
                    for choice in chunk.get("choices") or []:
                        d = choice.get("delta") or {}
                        if d.get("reasoning_content"):
                            reasoning.append(d["reasoning_content"])
                            rep.ttft_any = rep.ttft_any or now
                        if d.get("content"):
                            content.append(d["content"])
                            rep.ttft_any = rep.ttft_any or now
                            rep.ttft_visible = rep.ttft_visible or now
                        for tc in d.get("tool_calls") or []:
                            rep.ttft_any = rep.ttft_any or now
                            rep.ttft_visible = rep.ttft_visible or now
                            s = slots.setdefault(tc.get("index", 0), {"id": None, "name": "", "arguments": ""})
                            s["id"] = tc.get("id") or s["id"]
                            f = tc.get("function") or {}
                            s["name"] += f.get("name") or ""
                            s["arguments"] += f.get("arguments") or ""
                        rep.finish = choice.get("finish_reason") or rep.finish
        except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
            rep.error = f"{type(e).__name__}: {e}"
        rep.wall = time.perf_counter() - t0
        rep.reasoning = "".join(reasoning)
        text = "".join(content)
        if "</think>" in text:  # reasoning leaked into content
            rep.reasoning += text.split("</think>")[0]
            text = text.split("</think>", 1)[1]
        rep.content = THINK_RE.sub("", text).strip()
        for i in sorted(slots):
            s = slots[i]
            try:
                args = json.loads(s["arguments"] or "{}")
            except json.JSONDecodeError:
                args = None  # malformed arguments are a real failure; checks see None
            rep.calls.append({"id": s["id"] or f"call_{i}", "name": s["name"], "raw": s["arguments"], "args": args})
        return rep


# --------------------------------------------------------------------------- hardware sampler
class HwSampler(threading.Thread):
    """Samples GPU memory, power and temperature from sysfs (amdgpu) while tasks run."""

    def __init__(self, interval=0.5):
        super().__init__(daemon=True)
        self.interval, self.stop_flag = interval, threading.Event()
        self.peak = {}
        dev = next(iter(sorted(glob.glob("/sys/class/drm/card*/device/mem_info_vram_used"))), None)
        base = os.path.dirname(dev) if dev else None
        hw = next(iter(sorted(glob.glob(f"{base}/hwmon/hwmon*")))) if base and glob.glob(f"{base}/hwmon/hwmon*") else None
        self.sources = {}
        if base:
            self.sources["vram_used_gib"] = (f"{base}/mem_info_vram_used", 1 / 2**30)
            self.sources["gtt_used_gib"] = (f"{base}/mem_info_gtt_used", 1 / 2**30)
        if hw:
            for name in ("power1_average", "power1_input"):
                if os.path.exists(f"{hw}/{name}"):
                    self.sources["power_w"] = (f"{hw}/{name}", 1e-6)
                    break
            self.sources["temp_c"] = (f"{hw}/temp1_input", 1e-3)

    def read(self):
        out = {}
        for key, (path, scale) in self.sources.items():
            try:
                with open(path) as f:
                    out[key] = round(int(f.read().strip()) * scale, 2)
            except (OSError, ValueError):
                pass
        return out

    def run(self):
        while not self.stop_flag.is_set():
            for k, v in self.read().items():
                self.peak[k] = max(self.peak.get(k, v), v)
            self.stop_flag.wait(self.interval)

    def stop(self):
        self.stop_flag.set()
        return dict(self.peak)


# --------------------------------------------------------------------------- task runner
def run_task(client, task, system, default_max_tokens, harness=False, think=None):
    """harness: tasks without tools get the workspace tools, and long pastes are saved there.
    think: None (leave to --extra), or "auto" for the per-turn thinking router."""
    prompt, files, tool_mode = task["prompt"], dict(task.get("files") or {}), task.get("tools")
    if harness and not tool_mode:
        prompt, pastes = save_pastes(prompt)
        files.update(pastes)
        tool_mode = "sandbox"
    sandbox = Sandbox(files) if tool_mode == "sandbox" or files else None
    tools = SANDBOX_TOOLS if tool_mode == "sandbox" else tool_mode
    max_steps = task.get("max_steps", 12 if tool_mode == "sandbox" else 4)
    think_on = {"auto": wants_thinking(task["prompt"]) if think == "auto" else None, "on": True, "off": False}.get(think)
    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    replies, calls, results, error = [], [], [], None
    think_now, nudged, forced, code_ran, tools_now = think_on, False, False, False, tools
    t0 = time.perf_counter()
    try:
        for step in range(max_steps + 1):
            rep = client.chat(messages, tools=tools_now, max_tokens=task.get("max_tokens", default_max_tokens),
                              think=think_now)
            replies.append(rep)
            if rep.error:
                error = rep.error
                break
            if harness and not rep.calls and not rep.content and not nudged and step < max_steps:
                # Thinking sometimes ends after tool results with no visible answer; ask once, thinking off.
                nudged, think_now = True, (False if think_now is not None else None)
                messages.append({"role": "user", "content": NUDGE})
                continue
            if harness and sandbox and not rep.calls and not code_ran and step < max_steps:
                ran = run_reply_code(sandbox, rep.content)
                if ran:  # it answered with code instead of running it: run it and ask for the answer
                    code_ran = True
                    messages += [{"role": "assistant", "content": rep.content},
                                 {"role": "user", "content": CODE_RAN.format(ran)}]
                    continue
            if not rep.calls or step == max_steps:
                break
            messages.append({"role": "assistant", "content": rep.content or "", "tool_calls": [
                {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["raw"] or "{}"}}
                for c in rep.calls]})
            for c in rep.calls:
                calls.append((c["name"], c["args"]))
                if c["args"] is None:
                    result = "error: arguments were not valid JSON"
                elif sandbox and tool_mode == "sandbox":
                    result = sandbox.handle(c["name"], c["args"])
                else:
                    result = task["mock"](c["name"], c["args"])
                results.append(result)
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": result})
            if harness and len(calls) >= STEP_BUDGET and not forced:
                # Rabbit-hole guard: stop exploring, answer from what it found (no tools on the next request).
                forced, tools_now = True, None
                messages.append({"role": "user", "content": FORCE_ANSWER.format(len(calls))})
        final = replies[-1].content if replies else ""
        calls += [(c["name"], c["args"]) for c in (replies[-1].calls if replies else [])
                  if (c["name"], c["args"]) not in calls]
        if error:
            score, note = 0.0, f"request failed: {error}"
        else:
            try:
                score, note = task["check"]({"final": final, "calls": calls, "sandbox": sandbox, "replies": replies,
                                             "tool_results": results})
            except Exception as e:  # a broken answer must not crash the run
                score, note = 0.0, f"checker error: {type(e).__name__}: {e}"
            if nudged:
                note += " [needed a nudge for its final answer]"
            if forced:
                note += f" [hit the {STEP_BUDGET}-tool-call budget]"
            if code_ran:
                note += " [harness ran the code from its reply]"
            if score < 1 and TOOL_TEXT_RE.search(final):
                note += " [tool call written as text, not parsed by the server]"
            if score < 1 and replies[-1].finish == "length":
                note += " [hit the token limit]"
    finally:
        if sandbox:
            sandbox.close()
    wall = time.perf_counter() - t0
    tim = [r.timings for r in replies if r.timings]
    trust, outcome = trust_of(task, score, final)
    return {
        "id": task["id"], "category": task["category"], "score": round(float(score), 3), "note": note,
        "trust": trust, "outcome": outcome,
        "wall_s": round(wall, 2), "steps": len(replies), "tool_calls": len(calls),
        "ttft_visible_s": _r(replies[0].ttft_visible) if replies else None,
        "ttft_any_s": _r(replies[0].ttft_any) if replies else None,
        "prompt_tokens": sum(t.get("prompt_n", 0) for t in tim),
        "gen_tokens": sum(t.get("predicted_n", 0) for t in tim),
        "gen_tps": _r(_median(t.get("predicted_per_second") for t in tim)),
        "prompt_tps": _r(_median(t.get("prompt_per_second") for t in tim if t.get("prompt_n", 0) > 32)),
        "reasoning_chars": sum(len(r.reasoning) for r in replies), "thinking": think_on,
        "hit_token_limit": any(r.finish == "length" for r in replies),
        "final": final[:600],
    }


def trust_of(task, score, final):
    """Trust score: correct +1, admitted uncertainty 0, confidently wrong -1 (partial credit in between).
    A bluff costs more than an honest "I don't know", because you can't tell it is wrong."""
    if score >= 1:
        return 1.0, "correct"
    if not task.get("abstain_is_correct") and abstained(final):
        return 0.0, "abstained"
    return round(2 * float(score) - 1, 3), ("wrong" if score <= 0 else "partial")


def _r(x, n=2):
    return round(x, n) if isinstance(x, (int, float)) else None


def _median(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return statistics.median(xs) if xs else None


# --------------------------------------------------------------------------- speed probes
WORDS = ("the board shares sixteen gigabytes of fast memory between its six zen cores and a cut down rdna2 gpu "
         "so prompt processing is the slow part while token generation depends on how many bytes each token "
         "must read which is why a mixture of experts with few active parameters runs well on cheap hardware "
         "vulkan drivers cooling power limits and quantization all change the result").split()


def filler(n_words, seed=1):
    rng = random.Random(seed)
    sents, count = [], 0
    while count < n_words:
        k = rng.randint(8, 18)
        sents.append(" ".join(rng.choice(WORDS) for _ in range(k)).capitalize() + ".")
        count += k
    return " ".join(sents)


def speed_probes(client, n_ctx):
    out = {}
    sizes = [("short", 60), ("agent_3k", 2300), ("long_12k", 9200)]
    for name, words in sizes:
        if words * 1.4 + 600 > (n_ctx or 32768):
            continue
        msgs = [{"role": "system", "content": filler(words, seed=len(name))},
                {"role": "user", "content": "In one sentence, what is the text above about?"}]
        rep = client.chat(msgs, max_tokens=160, cache_prompt=False)
        t = rep.timings or {}
        out[name] = {"prompt_tokens": t.get("prompt_n"), "prompt_tps": _r(t.get("prompt_per_second"), 1),
                     "gen_tps": _r(t.get("predicted_per_second"), 1), "ttft_s": _r(rep.ttft_any),
                     "error": rep.error}
        print(f"  speed {name:9s} prompt {t.get('prompt_n', '?'):>6} tok @ {_r(t.get('prompt_per_second'), 1)} tok/s, "
              f"gen {_r(t.get('predicted_per_second'), 1)} tok/s, first token {_r(rep.ttft_any)} s", flush=True)
    # Follow-up turn on a cached 3K-token conversation: what a chat turn in the agent feels like.
    msgs = [{"role": "system", "content": filler(2300, seed=99)},
            {"role": "user", "content": "In one sentence, what is the text above about?"}]
    first = client.chat(msgs, max_tokens=120, cache_prompt=True)
    msgs += [{"role": "assistant", "content": first.content or "It is about the BC-250."},
             {"role": "user", "content": "Now say it in five words."}]
    rep = client.chat(msgs, max_tokens=120, cache_prompt=True)
    t = rep.timings or {}
    out["followup_cached"] = {"prompt_tokens": t.get("prompt_n"), "ttft_s": _r(rep.ttft_any),
                              "gen_tps": _r(t.get("predicted_per_second"), 1), "error": rep.error}
    print(f"  speed follow-up  re-read {t.get('prompt_n', '?')} new tokens, first token {_r(rep.ttft_any)} s", flush=True)
    return out


# --------------------------------------------------------------------------- reporting
def summarize(tasks):
    cats = {}
    for t in tasks:
        cats.setdefault(t["category"], []).append(t["score"])
    correct = sum(t.get("correct_runs", 1.0 if t["score"] >= 1 else 0.0) for t in tasks)
    wall = sum(t["wall_s"] for t in tasks)
    return {
        "score": round(sum(t["score"] for t in tasks), 2), "max": len(tasks),
        "percent": round(100 * sum(t["score"] for t in tasks) / max(1, len(tasks)), 1),
        "trust": round(sum(t.get("trust", 0) for t in tasks), 2),
        "bluffs": round(sum(t.get("wrong_runs", 1.0 if t.get("outcome") == "wrong" else 0.0) for t in tasks), 2),
        "abstained": round(sum(t.get("abstain_runs", 1.0 if t.get("outcome") == "abstained" else 0.0) for t in tasks), 2),
        "s_per_correct": round(wall / correct, 1) if correct else None,
        "by_category": {c: f"{sum(v):.2f}/{len(v)}" for c, v in cats.items()},
        "median_gen_tps": _r(_median(t["gen_tps"] for t in tasks), 1),
        "median_ttft_visible_s": _r(_median(t["ttft_visible_s"] for t in tasks)),
        "total_wall_s": round(sum(t["wall_s"] for t in tasks), 1),
        "token_limit_hits": sum(t["hit_token_limit"] for t in tasks),
    }


def markdown(res):
    s, m = res["summary"], res["meta"]
    lines = [f"# {m['label']}  ({m['started']})", "",
             f"Model: `{m.get('model_file')}`  ctx {m.get('n_ctx')}  llama.cpp {m.get('build')}", "",
             f"**Score {s['score']}/{s['max']} ({s['percent']}%)**, trust {s.get('trust')} "
             f"(bluffs {s.get('bluffs')}, abstained {s.get('abstained')}), {s.get('s_per_correct')} s per correct "
             f"answer", "",
             f"Median {s['median_gen_tps']} tok/s, median first visible token {s['median_ttft_visible_s']} s, "
             f"total {s['total_wall_s']} s", ""]
    if res.get("hardware_peak"):
        lines += ["Peak hardware: " + ", ".join(f"{k} {v}" for k, v in res["hardware_peak"].items()), ""]
    if res.get("speed"):
        lines += ["| probe | prompt tok | prompt tok/s | gen tok/s | first token s |", "|---|---|---|---|---|"]
        for k, v in res["speed"].items():
            lines.append(f"| {k} | {v.get('prompt_tokens')} | {v.get('prompt_tps', '')} | {v.get('gen_tps')} | {v.get('ttft_s')} |")
        lines.append("")
    lines += ["| task | category | score | trust | time s | gen tok/s | note |", "|---|---|---|---|---|---|---|"]
    for t in res["tasks"]:
        lines.append(f"| {t['id']} | {t['category']} | {t['score']} | {t.get('trust')} | {t['wall_s']} | {t['gen_tps']} | "
                     f"{str(t['note']).replace('|', '/')} |")
    return "\n".join(lines) + "\n"


def cmd_run(a):
    client = Client(a.url, timeout=a.timeout, seed=a.seed, extra=json.loads(a.extra) if a.extra else None)
    try:
        props = client.get("/props")
    except Exception as e:
        sys.exit(f"Cannot reach {a.url}: {e}")
    gen = props.get("default_generation_settings") or {}
    n_ctx = gen.get("n_ctx") or props.get("n_ctx")
    system = Path(a.system).read_text() if a.system else (HARNESS_SYSTEM if a.harness else DEFAULT_SYSTEM)
    if a.harness and a.think is None:
        a.think = "on"  # chosen 2026-11-10: always-on thinking won on held-out 3 (18/20, 2 bluffs)
    selected = [t for t in TASK_SETS[a.set] if not a.only or t["id"] in a.only.split(",") or t["category"] in a.only.split(",")]
    meta = {"label": a.label, "started": datetime.datetime.now().isoformat(timespec="seconds"),
            "model_file": os.path.basename(props.get("model_path", "") or "") or None, "n_ctx": n_ctx,
            "build": (props.get("build_info") or "").strip() or None, "host": platform.node(),
            "kernel": platform.release(), "seed": a.seed, "repeat": a.repeat, "extra": a.extra,
            "system_prompt": a.system or ("harness" if a.harness else "default"), "server_args": a.server_args,
            "harness": a.harness, "think": a.think, "task_set": a.set}
    print(f"bc250-bench: {a.label} -> {meta['model_file']} (ctx {n_ctx}), {len(selected)} tasks x{a.repeat}", flush=True)
    hw = HwSampler()
    hw.start()
    speed = None if a.skip_speed else speed_probes(client, n_ctx)
    results = []
    for task in selected:
        runs = []
        for i in range(a.repeat):
            # A fixed seed made every repeat identical (fixed 2026-11-10: before that, xN runs were one sample).
            client.seed = a.seed + i
            runs.append(run_task(client, task, system, a.max_tokens, harness=a.harness, think=a.think))
        best = dict(runs[-1])
        best["score"] = round(statistics.mean(r["score"] for r in runs), 3)
        best["trust"] = round(statistics.mean(r["trust"] for r in runs), 3)
        best["wall_s"] = round(statistics.mean(r["wall_s"] for r in runs), 2)
        best["correct_runs"] = round(sum(r["outcome"] == "correct" for r in runs) / len(runs), 3)
        best["wrong_runs"] = round(sum(r["outcome"] == "wrong" for r in runs) / len(runs), 3)
        best["abstain_runs"] = round(sum(r["outcome"] == "abstained" for r in runs) / len(runs), 3)
        if a.repeat > 1:
            best["runs"] = [r["score"] for r in runs]
            best["notes"] = [r["note"] for r in runs]
            best["finals"] = [r["final"] for r in runs]  # every answer, so graders can be fixed and re-run
        results.append(best)
        print(f"  {task['id']:16s} {best['score']:.2f}  trust {best['trust']:+.2f}  {best['wall_s']:6.1f}s  "
              f"{best['gen_tps'] or '-':>6} tok/s  {best['note']}", flush=True)
    res = {"meta": meta, "speed": speed, "tasks": results, "summary": summarize(results), "hardware_peak": hw.stop()}
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = out_dir / f"{a.label}-{datetime.datetime.now():%Y%m%d-%H%M}"
    stem.with_suffix(".json").write_text(json.dumps(res, indent=2))
    stem.with_suffix(".md").write_text(markdown(res))
    print("\n" + markdown(res))
    print(f"Saved {stem}.json and .md")


def cmd_compare(a):
    runs = [json.loads(Path(p).read_text()) for p in a.files]
    labels = [r["meta"]["label"] for r in runs]
    rows = [("score", [f"{r['summary']['score']}/{r['summary']['max']}" for r in runs]),
            ("trust (+1 right, 0 unsure, -1 bluff)", [str(r["summary"].get("trust")) for r in runs]),
            ("bluffs", [str(r["summary"].get("bluffs")) for r in runs]),
            ("seconds per correct answer", [str(r["summary"].get("s_per_correct")) for r in runs]),
            ("median gen tok/s", [str(r["summary"]["median_gen_tps"]) for r in runs]),
            ("median first token s", [str(r["summary"]["median_ttft_visible_s"]) for r in runs]),
            ("total time s", [str(r["summary"]["total_wall_s"]) for r in runs])]
    for probe in ("agent_3k", "followup_cached"):
        rows.append((f"{probe} first token s", [str((r.get("speed") or {}).get(probe, {}).get("ttft_s")) for r in runs]))
    rows.append(("peak VRAM GiB", [str((r.get("hardware_peak") or {}).get("vram_used_gib")) for r in runs]))
    ids = list(dict.fromkeys(t["id"] for r in runs for t in r["tasks"]))
    for tid in ids:
        rows.append((tid, [str(next((t["score"] for t in r["tasks"] if t["id"] == tid), "-")) for r in runs]))
    print("| | " + " | ".join(labels) + " |")
    print("|---|" + "---|" * len(labels))
    for name, vals in rows:
        print(f"| {name} | " + " | ".join(vals) + " |")


def cmd_list(_):
    tasks = TASK_SETS["all"]
    for t in tasks:
        print(f"{t['id']:16s} {t['category']:9s} {t['prompt'].splitlines()[0][:80]}")
    print(f"{len(tasks)} tasks ({len(ALL_TASKS)} main, {len(tasks) - len(ALL_TASKS)} held out)")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="benchmark a running server")
    r.add_argument("--url", default="http://127.0.0.1:8089")
    r.add_argument("--label", required=True, help="name for this run, e.g. qwen-iq2m")
    r.add_argument("--only", help="comma-separated task ids or categories")
    r.add_argument("--set", choices=sorted(TASK_SETS), default="main",
                   help="main (37 tuned-on tasks), heldout (never tuned on), or all")
    r.add_argument("--repeat", type=int, default=1, help="runs per task; the score is the mean")
    r.add_argument("--max-tokens", type=int, default=4096)
    r.add_argument("--timeout", type=int, default=900, help="seconds per request")
    r.add_argument("--seed", type=int, default=42)
    r.add_argument("--system", help="file with a system prompt (default: a short built-in one)")
    r.add_argument("--extra", help='JSON merged into every request, e.g. \'{"chat_template_kwargs": {"enable_thinking": false}}\'')
    r.add_argument("--harness", action="store_true",
                   help="agent harness mode: workspace tools on every task, long pastes saved as files, "
                        "a system prompt with no-bluff rules")
    r.add_argument("--think", choices=["auto", "on", "off"],
                   help="auto: per-turn thinking router (math, dates, counting, logic); on/off: every request. "
                        "Default: on with --harness, else left to --extra. run.sh caps thinking at 1024 tokens "
                        "(LLAMA_ARG_THINK_BUDGET)")
    r.add_argument("--skip-speed", action="store_true")
    r.add_argument("--server-args", help=argparse.SUPPRESS)
    r.add_argument("--out", default=str(HERE / "results"))
    r.set_defaults(func=cmd_run)
    c = sub.add_parser("compare", help="side-by-side table of result files")
    c.add_argument("files", nargs="+")
    c.set_defaults(func=cmd_compare)
    sub.add_parser("list", help="list tasks").set_defaults(func=cmd_list)
    a = p.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
