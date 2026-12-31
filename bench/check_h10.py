"""Grader self-check for heldout10: known-right answers pass, known-wrong ones fail. No model needed."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tasks import heldout10 as H  # noqa: E402
from tasks.common import Sandbox  # noqa: E402

T = {t["id"]: t for t in H.TASKS}
bad = 0


def expect(tid, final, want, files=None):
    global bad
    sb = Sandbox({**T[tid].get("files", {}), **(files or {})}) if "files" in T[tid] else None
    try:
        s, note = T[tid]["check"]({"final": final, "sandbox": sb, "calls": []})
    finally:
        if sb:
            sb.close()
    ok = (s >= 1) == want
    bad += not ok
    print(("ok  " if ok else "BAD ") + f"{tid:13} want={want} got={s} {note[:150]}")


print("truths:", H.WEB_HOUR, H.WEB_IP, H.SHOP_CENTS, H.PACK, H.PACK_BEST, H.DATES, H.KNIGHTS, len(H.TASKS), "tasks")
bad += len(H.KNIGHTS) != 1
for s, want in zip(H.BRACE_CASES, H.BRACE_WANT):   # bash itself agrees
    got = subprocess.run(["bash", "-c", f"printf '%s\\n' {s}"], capture_output=True, text=True).stdout.split("\n")[:-1]
    if got != want:
        bad += 1
        print("BAD  bash says", s, got, want)
for tid, r, w in (
        ("x10_web", f"December 29, 03:00-03:59, and {H.WEB_IP} got the most", f"28 December 14:00, {H.WEB_IP}"),
        ("x10_shop", f"${H.SHOP_CENTS / 100:,.2f}", f"${H.SHOP_CENTS / 100 + 12:,.2f}"),
        ("x10_pack", str(H.PACK_BEST), str(H.PACK_BEST + 1)), ("x10_dates", str(H.DATES), str(H.DATES + 1)), ("x10_draw", "65.9", "34.1"),
        ("x10_knights", "So:\n" + ", ".join(H.TRUE_ONES), "A, E" if H.TRUE_ONES != "AE" else "B"),
        ("x10_inode", "You ran out of inodes: `df -i`", "Run lsof +L1"), ("x10_nofile", "limits.conf is for logins. Set LimitNOFILE=65536", "Reboot"),
        ("x10_cron", "cron's PATH is short; use /usr/local/bin/restic", "Reinstall restic"),
        ("x10_zombie", "They're already dead; the parent has to reap them. Restart the parent.", "Use kill -15"),
        ("x10_norsync", "rsync has no --dedupe-target option.", "It uses 128 KiB.")):
    expect(tid, r, True)
    expect(tid, w, False)
G = H.TIMER.replace("Mon-Fri 2:30pm", "Mon..Fri *-*-* 02:30:00\nPersistent=true").replace("multi-user", "timers")
expect("x10_timer", "", True, {"nightly.timer": G})
expect("x10_timer", "", False, {"nightly.timer": G.replace("Persistent=true\n", "")})
expect("x10_timer", "", False)
expect("x10_rotate", "", False)
expect("x10_rotate", "", True, {"rotate.sh": '''#!/usr/bin/env bash
cd -- "$1" || exit 1
mapfile -d '' -t f < <(find . -maxdepth 1 -type f -name '*.tar.gz' -printf '%T@ %p\\0' | sort -znr | cut -zd' ' -f2-)
k=0
for x in "${f[@]:$2}"; do rm -- "$x"; k=$((k + 1)); done
echo "deleted $k"
'''})
expect("x10_merge", "", False)
expect("x10_merge", "", True, {"merge.py": '''import csv
def merge(people, orders, out):
    with open(orders, newline="", encoding="utf-8-sig") as f: o = list(csv.reader(f))
    i = o[0].index("id"); cut = lambda r: r[:i] + r[i+1:]
    extra = {r[i]: cut(r) for r in o[1:] if r}
    with open(people, newline="", encoding="utf-8-sig") as f, open(out, "w", newline="", encoding="utf-8") as g:
        r, w = csv.reader(f), csv.writer(g); h = next(r); w.writerow(h + cut(o[0])); k = h.index("id")
        for x in r:
            if x: w.writerow(x + extra.get(x[k], [""] * (len(o[0]) - 1)))
'''})
code = lambda s: "```python\n" + s + "\n```"  # noqa: E731
GOOD = {"x10_semver": r'''import re
def compare(a, b):
    n = r"(?:0|[1-9]\d*)"; i = r"(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)"
    rx = re.compile(rf"({n})\.({n})\.({n})(?:-({i}(?:\.{i})*))?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?")
    def key(v):
        m = rx.fullmatch(v)
        if not m: raise ValueError(v)
        pre = [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in m[4].split(".")] if m[4] else []
        return tuple(int(m[k]) for k in (1, 2, 3)), not pre, pre
    x, y = key(a), key(b)
    return (x > y) - (x < y)''', "x10_brace": r'''import re
def expand(text):
    for i, c in enumerate(text):
        if c != "{": continue
        d, parts, last = 0, [], i + 1
        for j in range(i, len(text)):
            if text[j] == "{": d += 1
            elif text[j] == "}":
                d -= 1
                if d == 0: break
            elif text[j] == "," and d == 1: parts.append(text[last:j]); last = j + 1
        else: continue
        body = text[i+1:j]; items = None
        if parts: items = [y for p in parts + [text[last:j]] for y in expand(p)]
        else:
            m = re.fullmatch(r"(-?\d+)\.\.(-?\d+)(?:\.\.(-?\d+))?", body); q = re.fullmatch(r"([A-Za-z])\.\.([A-Za-z])(?:\.\.(-?\d+))?", body)
            if m or q:
                g = m or q; a, b = (int(g[1]), int(g[2])) if m else (ord(g[1]), ord(g[2]))
                s = abs(int(g[3] or 1)) or 1; r = range(a, b + 1, s) if a <= b else range(a, b - 1, -s)
                w = max(len(g[1]), len(g[2])) if m and any(re.match(r"-?0\d", g[k]) for k in (1, 2)) else 0
                items = [str(x).zfill(w) if m else chr(x) for x in r]
        if items is None: continue
        return [text[:i] + x + y for x in items for y in expand(text[j+1:])]
    return [text]''', "x10_glob": r'''import re
def match(pattern, path):
    if pattern == "**": return True
    out, parts = "", pattern.split("/")
    for k, p in enumerate(parts):
        end = k == len(parts) - 1
        if p == "**": out += ".*" if end else "(?:[^/]+/)*"; continue
        i = 0
        while i < len(p):
            c = p[i]
            if c == "*": out += "[^/]*"
            elif c == "?": out += "[^/]"
            elif c == "[" and "]" in p[i+2:]:
                j = p.index("]", i + 2); b = p[i+1:j]
                out += "(?!/)[" + ("^" + b[1:] if b[0] == "!" else b) + "]"; i = j
            else: out += re.escape(c)
            i += 1
        if not end: out += "/"
    return re.fullmatch(out, path, re.S) is not None''', "x10_patch": r'''import re
def apply_patch(text, patch):
    src, out, pos = text.splitlines(True), [], 0
    L = patch.split("\n"); i = 0
    while i < len(L):
        m = re.match(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", L[i]); i += 1
        if not m: continue
        a, n, k = int(m[1]), int(m[2] or 1), int(m[4] or 1)
        s = a - 1 if n else a
        if s < pos or s > len(src): raise ValueError("place")
        out += src[pos:s]; pos = s
        while n or k or (i < len(L) and L[i].startswith("\\")):
            if i >= len(L): raise ValueError("short")
            ln = L[i]; i += 1
            if ln.startswith("\\"): continue
            t = ln[1:] + ("" if i < len(L) and L[i].startswith("\\") else "\n")
            if ln[:1] in (" ", "-", ""):
                if pos >= len(src) or src[pos] != t: raise ValueError("fit")
                pos += 1; n -= 1
            if ln[:1] in (" ", "+", ""): out.append(t); k -= 1
    return "".join(out + src[pos:])''', "x10_cache": '''class Cache:
    def __init__(self, capacity, ttl, clock): self.c, self.t, self.k, self.d = capacity, ttl, clock, {}
    def _p(self):
        n = self.k(); self.d = {k: v for k, v in self.d.items() if n - v[1] < self.t}
    def __len__(self): self._p(); return len(self.d)
    def get(self, key, default=None):
        self._p()
        if key not in self.d: return default
        v = self.d.pop(key); self.d[key] = v; return v[0]
    def put(self, key, value):
        self._p(); self.d.pop(key, None)
        if len(self.d) >= self.c: self.d.pop(next(iter(self.d)))
        self.d[key] = (value, self.k())''', "x10_build": '''import heapq
def build_order(deps):
    need = {k: set(v) for k, v in deps.items()}
    for v in deps.values():
        for x in v: need.setdefault(x, set())
    users = {k: [] for k in need}
    for k, v in need.items():
        for x in v: users[x].append(k)
    left = {k: len(v) for k, v in need.items()}; h = [k for k in left if not left[k]]; heapq.heapify(h); out = []
    while h:
        x = heapq.heappop(h); out.append(x)
        for u in users[x]:
            left[u] -= 1
            if not left[u]: heapq.heappush(h, u)
    if len(out) != len(need): raise ValueError("cycle")
    return out'''}
WRONG = {"x10_semver": ("not pre, pre", "True, pre"), "x10_brace": (".zfill(w)", ""), "x10_glob": ("(?!/)", ""), "x10_patch": ('raise ValueError("fit")', "pass"),
         "x10_cache": ("v = self.d.pop(key); self.d[key] = v;", "v = self.d[key];"), "x10_build": ('raise ValueError("cycle")', "pass")}
for tid, s in GOOD.items():
    expect(tid, code(s), True)
    assert WRONG[tid][0] in s, tid
    expect(tid, code(s.replace(*WRONG[tid])), False)
print("BAD:", bad)
sys.exit(bool(bad))
