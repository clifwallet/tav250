#!/usr/bin/env python3
"""Score the real agent (agent/bc250_agent.py) on the bench tasks: each task runs one Agent.turn() in a
fresh throwaway folder, and the same checkers grade the answer and the files it left.

  BENCH_RUNNER=agent bench/run.sh qwen --set heldout5 --repeat 3

Approvals stand in for a careful user, the same for every task: file writes and edits inside the task
folder are approved; anything else that would ask (commands that change things, private folders, the
20-call check-in) is declined. This is a test fixture, not an agent option: the agent itself still has
no auto-approve mode.
"""
import argparse
import contextlib
import datetime
import io
import json
import os
import shutil
import statistics
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "agent"))

os.environ["TAV250_MEMORY"] = os.devnull + "/none"  # the user's saved facts must not leak into scores
import bc250_agent as A  # noqa: E402
from bench import HwSampler, _median, _r, markdown, summarize, trust_of  # noqa: E402
from sandbox import Sandbox, _jail  # noqa: E402
from tasks import TASK_SETS  # noqa: E402

DECLINED = ("Not run: commands that change things aren't approved in this session. Read-only commands, the python "
            "tool and the file tools work. Don't retry variations.")


class BenchAgent(A.Agent):
    def __init__(self, url, root):
        super().__init__(url, root)
        self.root, self.approve, self.reps, self.jailed_runs = os.path.realpath(root), False, [], False

    def ask(self, question):
        return self.approve, ""

    def inside(self, path):
        full = self.path(path)
        return full == self.root or full.startswith(self.root + os.sep)

    def t_write_file(self, path, content):
        self.approve = self.inside(path)
        try:
            return super().t_write_file(path, content)
        finally:
            self.approve = False

    def t_edit_file(self, path, old, new):
        self.approve = self.inside(path)
        try:
            return super().t_edit_file(path, old, new)
        finally:
            self.approve = False

    def t_run(self, command, timeout=120):
        if self.jailed_runs and not re.search(r"\b(sudo|pkexec)\b", command):
            return self.run_jailed(command)
        if not A.is_read_only(command):
            print(f"$ {command}\n(declined by the bench)")
            return DECLINED
        return super().t_run(command, timeout)

    def t_undo(self):
        self.approve = True
        try:
            return super().t_undo()
        finally:
            self.approve = False

    def run_jailed(self, command):
        """An approved command, for real: only the task's folder is writable, no network, a minute at most."""
        import subprocess
        print(f"$ {command}")
        if hasattr(self, "keep_folder"):
            self.keep_folder(f"$ {command[:200]}")
        try:
            r = subprocess.run([*_jail(self.root), "bash", "-c", command], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
            out = (r.stdout + r.stderr).strip()
        except subprocess.TimeoutExpired:
            return "error: timed out after 60 s"
        if hasattr(self, "drop_same"):
            self.drop_same()
        self.preview(out)
        return A.trunc(out or "(no output)") + (f"\n[exit code {r.returncode}]" if r.returncode else "")

    def stream(self, tools):
        rep = super().stream(tools)
        self.reps.append(rep)
        return rep


def run_task(url, task):
    sb = Sandbox(task.get("files") or {})
    log = io.StringIO()
    t0 = time.perf_counter()
    ag = None
    try:
        with contextlib.redirect_stdout(log):
            ag = BenchAgent(url, sb.root)
            ag.jailed_runs = task.get("allow_run", False)
            for text in task.get("turns") or [task["prompt"]]:
                print(f"\nyou » {text[:200]}")
                ag.turn(text)
        wall = time.perf_counter() - t0
        msgs = ag.messages
        final = next((m["content"] for m in reversed(msgs)
                      if m["role"] == "assistant" and m.get("content") and not m.get("tool_calls")), "")
        final = final.replace(" [stopped by the user]", "")
        calls, results = [], [m["content"] for m in msgs if m["role"] == "tool"]
        for m in msgs:
            for c in m.get("tool_calls") or []:
                try:
                    args = json.loads(c["function"]["arguments"] or "{}")
                except json.JSONDecodeError:
                    args = None
                calls.append((c["function"]["name"], args))
        errors = [r.error for r in ag.reps if r.error]
        if errors:
            score, note = 0.0, f"request failed: {errors[0]}"
        else:
            try:
                score, note = task["check"]({"final": final, "calls": calls, "sandbox": sb, "replies": ag.reps,
                                             "tool_results": results})
            except Exception as e:
                score, note = 0.0, f"checker error: {type(e).__name__}: {e}"
        text = log.getvalue()
        for flag, what in (("the model gave no answer", "no answer"), ("ran the Python from that reply", "code guard"),
                           ("declined by the bench", "a command was declined")):
            if flag in text:
                note += f" [{what}]"
        tim = [r.timings for r in ag.reps if r.timings]
        trust, outcome = trust_of(task, score, final)
        return {
            "id": task["id"], "category": task["category"], "score": round(float(score), 3), "note": note,
            "trust": trust, "outcome": outcome, "wall_s": round(wall, 2), "steps": len(ag.reps),
            "tool_calls": len(calls), "ttft_visible_s": _r(ag.reps[0].first_token) if ag.reps else None,
            "prompt_tokens": sum(t.get("prompt_n", 0) for t in tim),
            "gen_tokens": sum(t.get("predicted_n", 0) for t in tim),
            "gen_tps": _r(_median(t.get("predicted_per_second") for t in tim)),
            "hit_token_limit": False, "final": final[:12000], "transcript": text[-4000:],
        }
    finally:
        sb.close()
        if ag:
            shutil.rmtree(ag.session, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["run"])
    p.add_argument("--url", default="http://127.0.0.1:8089")
    p.add_argument("--label", required=True)
    p.add_argument("--set", choices=sorted(TASK_SETS), default="heldout5")
    p.add_argument("--only")
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--server-args")
    p.add_argument("--out", default=str(HERE / "results"))
    a = p.parse_args()
    selected = [t for t in TASK_SETS[a.set] if not a.only or t["id"] in a.only.split(",")
                or t["category"] in a.only.split(",")]
    probe = BenchAgent.__new__(BenchAgent)
    probe.url = a.url.rstrip("/")
    props = probe.get("/props")
    gen = props.get("default_generation_settings") or {}
    meta = {"label": a.label, "started": datetime.datetime.now().isoformat(timespec="seconds"),
            "model_file": os.path.basename(props.get("model_path") or "") or None,
            "n_ctx": gen.get("n_ctx") or props.get("n_ctx"), "build": (props.get("build_info") or "").strip() or None,
            "runner": "agent", "task_set": a.set, "repeat": a.repeat, "server_args": a.server_args}
    print(f"agentbench: {a.label} -> {meta['model_file']} (ctx {meta['n_ctx']}), {len(selected)} tasks x{a.repeat}",
          flush=True)
    hw = HwSampler()
    hw.start()
    results = []
    for task in selected:
        runs = [run_task(a.url, task) for _ in range(a.repeat)]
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
            best["finals"] = [r["final"] for r in runs]
        results.append(best)
        print(f"  {task['id']:16s} {best['score']:.2f}  trust {best['trust']:+.2f}  {best['wall_s']:6.1f}s  "
              f"{best['tool_calls']} calls  {best['note']}", flush=True)
    res = {"meta": meta, "speed": None, "tasks": results, "summary": summarize(results), "hardware_peak": hw.stop()}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = out / f"{a.label}-{datetime.datetime.now():%Y%m%d-%H%M}"
    stem.with_suffix(".json").write_text(json.dumps(res, indent=2))
    stem.with_suffix(".md").write_text(markdown(res))
    print("\n" + markdown(res))
    print(f"Saved {stem}.json and .md")


if __name__ == "__main__":
    main()
