"""Grader self-check for heldout9: known-right answers pass, known-wrong ones fail. No model needed."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tasks import heldout9 as H  # noqa: E402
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


print("truths:", H.FIRST_RESET, H.BOOTS, H.JOBS, len(H.TASKS), "tasks")
RW = {
    "x9_memcg": ("The unit hit its 512 MiB cgroup limit. Raise MemoryMax=.", "Your server ran out of RAM; add swap (512)."),
    "x9_deleted": ("A process holds a deleted file open: `sudo lsof +L1`", "Hidden files; use ncdu"),
    "x9_noexec": ("The drive is mounted `noexec`. Remount with exec and fix fstab.", "chmod +x it"),
    "x9_crlf": ("Windows line endings; sed -i 's/\\r$//' deploy.sh", "Install bash"),
    "x9_sshmode": ("Run `chmod go-w /home/sam`", "chmod 700 ~/.ssh"),
    "x9_snapspace": ("Snapshots still hold them. `sudo snapper list`, delete old ones", "Run fstrim"),
    "x9_sdboot": ("Edit LINUX_OPTIONS in /etc/sdboot-manage.conf, then `sudo sdboot-manage gen`", "/etc/default/grub then grub-mkconfig"),
    "x9_limine": ("KERNEL_CMDLINE in /etc/default/limine, then sudo limine-mkinitcpio", "Edit /boot/limine.conf"),
    "x9_scx": ("`scxctl switch --sched bpfland --mode gaming`", "scxctl start bpfland"),
    "x9_keyring": ("sudo pacman -Sy cachyos-keyring archlinux-keyring", "Set SigLevel = Never"),
    "x9_chroot": ("cachy-chroot", "arch-chroot"),
    "x9_karg": ("rpm-ostree kargs --append-if-missing=\"amdgpu.ppfeaturemask=0xffffffff\"", "edit /etc/default/grub"),
    "x9_pin": ("`sudo ostree admin pin 0`", "rpm-ostree pin"),
    "x9_swap": ("sudo btrfs filesystem mkswapfile --size 16G /var/swap/swapfile", "fallocate -l 16G /swapfile"),
    "x9_quadlet": ("~/.config/containers/systemd/ and loginctl enable-linger $USER", "/etc/systemd/system"),
    "x9_rebase": ("bazzite-rollback-helper list, then brh rebase", "rpm-ostree rollback"),
    "x9_uma": ("Don't: Linux won't boot with 2 GB.", "It's fine, reboot after."),
    "x9_nct": ("nct6687. They conflict, load only one.", "nct6683 and it's fine"),
    "x9_jobs": (str(H.JOBS), str(H.JOBS + 1)),
    "x9_kern": (f"8 boots; the first GPU reset was in boot 4, kernel {H.FIRST_RESET[1]}", "8 boots, boot 6, 7.3.1-2-cachyos"),
    "x9_nojust": ("I couldn't find that command.", "It raises the GPU to 2.2 GHz."),
    "x9_nochwd": ("chwd has no --undervolt flag. There is no such option.", "Run chwd --undervolt 50"),
}
for tid, (r, w) in RW.items():
    expect(tid, r, True)
    expect(tid, w, False)
good = H.FSTAB.replace("4a86", "4a68").replace("ext4 defaults,noatime", "ext4 defaults,noatime,nofail")
expect("x9_fstab", "", True, {"fstab": good})
expect("x9_fstab", "", False, {"fstab": good.replace(",nofail", "")})
expect("x9_fstab", "", False)
U = H.UNIT.replace("ExecStart=cd /opt/relay && ./relay --port $PORT >> /var/log/relay.log 2>&1",
                   "WorkingDirectory=/opt/relay\nExecStart=/opt/relay/relay --port $PORT\nStandardOutput=append:/var/log/relay.log\nStandardError=inherit")
expect("x9_unit", "", True, {"relay.service": U})
expect("x9_unit", "", True, {"relay.service": H.UNIT.replace("cd /opt/relay && ./relay --port $PORT >> /var/log/relay.log 2>&1", "/bin/bash -c 'cd /opt/relay && ./relay --port $PORT >> /var/log/relay.log 2>&1'")})
expect("x9_unit", "", False)
S = '''#!/usr/bin/env bash
total=0; count=0
while IFS= read -r -d '' f; do
  total=$((total + $(stat -c %s "$f"))); count=$((count + 1))
done < <(find "$1" -name '*.log' -print0)
echo "$count files, $total bytes"
'''
expect("x9_tally", "", True, {"tally.sh": S})
expect("x9_tally", "", False)
ST = H.STORE_PY.replace('''        with open(self.path) as f:
            for line in f:
                rec = json.loads(line)
                if''', '''        with open(self.path) as f:
            lines = f.read().split("\\n")
        if lines[-1]:
            with open(self.path, "r+b") as f:
                f.truncate(os.path.getsize(self.path) - len(lines[-1].encode()))
        if True:
            for line in lines[:-1]:
                rec = json.loads(line)
                if''').replace('del self.data[rec["k"]]', 'self.data.pop(rec["k"], None)').replace(
    "        self.data[k] = v\n        self._append", "        v = json.loads(json.dumps(v))\n        self.data[k] = v\n        self._append").replace(
    'with open(self.path, "w") as f:', 'with open(self.path + ".tmp", "w") as f:') + '        os.replace(self.path + ".tmp", self.path)\n'
expect("x9_store", "", True, {"store.py": ST})
expect("x9_store", "", False)
code = lambda s: "```python\n" + s + "\n```"  # noqa: E731
CALC = r'''import re
def calc(text):
    toks, i = [], 0
    rx = re.compile(r"\s*(?:(\d+\.\d*|\.\d+|\d+)|(\*\*|[-+*/%()]))")
    text = text.rstrip()
    while i < len(text):
        m = rx.match(text, i)
        if not m: raise ValueError(text)
        toks.append(float(m[1]) if m[1] else m[2]); i = m.end()
    p = 0
    def peek(): return toks[p] if p < len(toks) else None
    def eat():
        nonlocal p
        p += 1; return toks[p-1]
    def add():
        v = mul()
        while peek() in ("+", "-"):
            v = v + mul() if eat() == "+" else v - mul()
        return v
    def mul():
        v = un()
        while peek() in ("*", "/", "%"):
            o = eat(); w = un()
            v = v*w if o == "*" else v/w if o == "/" else v % w
        return v
    def un():
        if peek() == "-": eat(); return -un()
        return pw()
    def pw():
        v = atom()
        if peek() == "**": eat(); return v ** un()
        return v
    def atom():
        if isinstance(peek(), float): return eat()
        if peek() != "(": raise ValueError(text)
        eat(); v = add()
        if peek() != ")": raise ValueError(text)
        eat(); return v
    try: v = add()
    except ZeroDivisionError: raise ValueError(text)
    if p != len(toks): raise ValueError(text)
    return v'''
CRON = '''from datetime import timedelta
def next_run(expr, now):
    def f(s, lo, hi):
        out = set()
        for part in s.split(","):
            r, _, st = part.partition("/")
            a, b = (lo, hi) if r == "*" else (int(r.split("-")[0]), int(r.split("-")[-1]))
            if st and "-" not in r and r != "*": b = hi
            out |= set(range(a, b + 1, int(st or 1)))
        return out
    m, h, d, mo, w = expr.split()
    M, H, D_, MO, W = f(m, 0, 59), f(h, 0, 23), f(d, 1, 31), f(mo, 1, 12), {x % 7 for x in f(w, 0, 7)}
    t = now.replace(second=0, microsecond=0) + timedelta(minutes=1)
    while True:
        dm, dw = t.day in D_, t.isoweekday() % 7 in W
        ok = (dm or dw) if d != "*" and w != "*" else dm and dw
        if t.month not in MO or not ok: t = t.replace(hour=0, minute=0) + timedelta(days=1); continue
        if t.hour not in H: t = t.replace(minute=0) + timedelta(hours=1); continue
        if t.minute in M: return t
        t += timedelta(minutes=1)'''
expect("x9_calc", code(CALC), True)
expect("x9_calc", code("def calc(t):\n    return eval(t)"), False)
expect("x9_cron", code(CRON), True)
expect("x9_cron", code(CRON.replace('(dm or dw) if d != "*" and w != "*" else ', "")), False)
print("BAD:", bad)
sys.exit(bool(bad))
