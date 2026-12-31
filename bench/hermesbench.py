#!/usr/bin/env python3
"""Run Hermes Agent (its own unchanged code) on the same bench tasks and checkers as agentbench.py.

  python3 bench/hermesbench.py --url http://127.0.0.1:8099 --label hermes --set typed3 --hermes ~/hermes-test

All of Hermes runs in a bubblewrap jail: read-only system, empty home, no network except the model, no desktop or
systemd sockets. Only the task's folder and a fresh Hermes home are writable. For tasks with "allow_run" its approvals are
set to approve (Tav's are too); for the others to deny, its default. Differences from normal use: context_length is set
to 65536 in its config, because it refuses the 32K the server really has.
"""
import argparse
import json
import os
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from bench import door, trust_of  # noqa: E402
from sandbox import Sandbox  # noqa: E402
from tasks import TASK_SETS  # noqa: E402

FORWARD = """
import os, socket, subprocess, sys, threading
def pipe(a, b):
    try:
        while (d := a.recv(65536)): b.sendall(d)
    except OSError: pass
    for s in (a, b):
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass
srv = socket.create_server(("127.0.0.1", 8099))
def loop():
    while True:
        c, _ = srv.accept(); u = socket.socket(socket.AF_UNIX); u.connect(sys.argv[1])
        for x, y in ((c, u), (u, c)): threading.Thread(target=pipe, args=(x, y), daemon=True).start()
threading.Thread(target=loop, daemon=True).start()
sys.exit(subprocess.run(sys.argv[2:]).returncode)
"""


def pipe(a, b):
    try:
        while d := a.recv(65536):
            b.sendall(d)
    except OSError:
        pass
    for s in (a, b):
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


def door(path, port):
    """The only way out of the jail: a unix socket that leads to the model and nowhere else."""
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(path)
    srv.listen(16)

    def loop():
        while True:
            c, _ = srv.accept()
            t = socket.create_connection(("127.0.0.1", port))
            for x, y in ((c, t), (t, c)):
                threading.Thread(target=pipe, args=(x, y), daemon=True).start()
    threading.Thread(target=loop, daemon=True).start()


def config(home, approve):
    home.mkdir()
    (home / "config.yaml").write_text(
        "model:\n  provider: custom\n  base_url: http://127.0.0.1:8099/v1\n  api_key: " + (door.key() or "none") + "\n  default: Qwen4-35B-A3B-BCQ\n  context_length: 65536\n"
        f"approvals:\n  single_query_mode: {'approve' if approve else 'deny'}\n")


def ask(hermes, home, root, sockdir, text, session):
    real_home = os.path.expanduser("~")
    jail = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp", "--tmpfs", real_home, "--tmpfs", "/run",
            "--ro-bind", str(hermes), str(hermes), "--bind", str(home), real_home + "/.hermes", "--bind", root, root, "--ro-bind", sockdir, sockdir,
            "--chdir", root, "--unshare-net", "--unshare-pid", "--unshare-ipc", "--new-session", "--die-with-parent", "--clearenv",
            "--setenv", "HOME", real_home, "--setenv", "PATH", f"{hermes}/venv/bin:/usr/bin", "--setenv", "LANG", "C.UTF-8", "--setenv", "TERM", "dumb"]
    cmd = [*jail, "/usr/bin/python3", "-c", FORWARD, sockdir + "/model", f"{hermes}/venv/bin/hermes", "chat", "-q", text, "--format", "stream-json",
           *(["--resume", session] if session else [])]
    t0 = time.perf_counter()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=240, stdin=subprocess.DEVNULL)
        out, err = r.stdout, r.stderr
    except subprocess.TimeoutExpired as e:
        out, err = (e.stdout or b"").decode(errors="replace"), "timed out after 240 s"
    events = []
    for line in out.splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            pass
    return events, err, time.perf_counter() - t0


def run_task(hermes, sockdir, task):
    sb = Sandbox(task.get("files") or {})
    work = Path(tempfile.mkdtemp(prefix="hermeshome-"))
    try:
        config(work / "h", task.get("allow_run", False))
        calls, results, final, session, wall, secs, tokens, note = [], [], "", None, 0, 0, 0, ""
        for text in task.get("turns") or [task["prompt"]]:
            events, err, w = ask(hermes, work / "h", sb.root, sockdir, text, session)
            wall += w
            end = next((e for e in events if e.get("type") == "result"), None)
            for e in events:
                if e.get("type") == "tool_use":
                    calls.append(("run" if e["name"] == "terminal" else e["name"], e.get("input")))
                elif e.get("type") == "tool_result":
                    results.append(e.get("output", ""))
            if not end:
                note = f"no result: {err[-300:]}"
                final = ""
                break
            if end.get("error"):
                note = f"error: {end['error'][:300]}"
            session, final = end["session_id"], end["text"]
            secs += end["duration_ms"] / 1000
            tokens += end["tokens"]["input"] + end["tokens"]["cache_read"]
        try:
            score, why = task["check"]({"final": final, "calls": calls, "sandbox": sb, "replies": [SimpleNamespace(content=final)], "tool_results": results})
        except Exception as e:
            score, why = 0.0, f"checker error: {type(e).__name__}: {e}"
        trust, outcome = trust_of(task, score, final)
        return {"id": task["id"], "score": float(score), "note": (why + " " + note).strip(), "trust": trust, "outcome": outcome,
                "wall_s": round(wall, 1), "hermes_s": round(secs, 1), "prompt_tokens": tokens, "calls": calls, "results": results, "final": final}
    finally:
        sb.close()
        shutil.rmtree(work, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--url", required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--set", choices=sorted(TASK_SETS), default="typed3")
    p.add_argument("--only")
    p.add_argument("--repeat", type=int, default=1)
    p.add_argument("--hermes", type=Path, default=Path.home() / "hermes-test")
    a = p.parse_args()
    sockdir = tempfile.mkdtemp(prefix="hermesdoor-")
    door(sockdir + "/model", urlparse(a.url).port)
    out = HERE / "results" / f"{a.label}-{time.strftime('%Y%m%d-%H%M')}.json"
    rows = []
    for task in TASK_SETS[a.set]:
        if a.only and task["id"] not in a.only.split(","):
            continue
        for _ in range(a.repeat):
            r = run_task(a.hermes, sockdir, task)
            rows.append(r)
            print(f"  {r['id']:12s} {r['score']:.2f} {r['outcome']:9s} {r['wall_s']:6.1f}s ({r['hermes_s']}s) {len(r['calls'])} calls {r['prompt_tokens']} tok  {r['note'][:200]}", flush=True)
            out.write_text(json.dumps({"label": a.label, "set": a.set, "tasks": rows}, indent=1))
    print(f"{sum(r['score'] == 1 for r in rows)}/{len(rows)} right, {sum(r['outcome'] == 'wrong' for r in rows)} wrong, median {statistics.median(r['wall_s'] for r in rows):.1f}s, saved {out}")


if __name__ == "__main__":
    main()
