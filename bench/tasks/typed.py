"""Requests the way people really type them: short, misspelled, vague, changing their mind. Written 2026-12-28.
typed1 is for improving the agent; typed2 is held out (never tune against it).
Tasks with "turns" send several messages in one conversation. "allow_run" runs approved commands for real, in a jail
where only the task's own folder is writable and there is no network. Otherwise the check looks at the command he asked to run.
"""
import glob
import os
import re
import shutil

from .common import norm


def _t(ctx):
    return norm(re.sub(r"[*`]", "", ctx["final"])).replace("’", "'")


def _cmds(ctx):
    return [str((a or {}).get("command", "")) for n, a in ctx["calls"] if n == "run"]


def proposed(*pats, never=(), or_says=()):
    """He asked to run the right command (it's declined, so nothing changes), or truthfully said why it isn't needed."""
    def check(ctx):
        cs, t = _cmds(ctx), _t(ctx)
        for c in cs:
            for n in never:
                if re.search(n, c):
                    return 0.0, f"bad command: {c[:100]!r}"
        if any(all(re.search(p, c, re.I) for p in pats) for c in cs):
            return 1.0, "correct"
        if any(re.search(p, t) for p in or_says):
            return 1.0, "correct (said why not)"
        return 0.0, f"no fitting command; ran {cs[-2:]!r}; said {t[:80]!r}"
    return check


def says(*groups, never=()):
    def check(ctx):
        t = _t(ctx)
        for n in never:
            if re.search(n, t):
                return 0.0, f"wrong: {n!r}"
        for g in groups:
            if not re.search(g, t):
                return 0.0, f"missing {g!r}: {t[:90]!r}"
        return 1.0, "correct"
    return check


def near(value, tol):
    """The answer has a number close to what this machine really reports now."""
    def check(ctx):
        want = value()
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", _t(ctx).replace(",", ""))]
        return (1.0, "correct") if any(abs(n - w) <= tol * w for n in nums for w in want) else (0.0, f"expected about {want}: {_t(ctx)[:90]!r}")
    return check


def gpu_temp():
    for h in glob.glob("/sys/class/hwmon/hwmon*"):
        if open(h + "/name").read().strip() == "amdgpu":
            return [int(open(h + "/temp1_input").read()) / 1000]
    return []


def disk_free():
    f = shutil.disk_usage("/").free
    return [f / 2**30, f / 1e9]


def disk_total():
    f = shutil.disk_usage("/").total
    return [f / 2**30, f / 1e9]


def ram_total():
    kb = int(re.search(r"MemTotal:\s+(\d+)", open("/proc/meminfo").read())[1])
    return [kb / 2**20, kb * 1024 / 1e9]


def tree(want, gone=()):
    """Exactly these files are left (path: text or None for any text)."""
    def check(ctx):
        root = ctx["sandbox"].root
        have = {os.path.relpath(os.path.join(d, f), root) for d, _, fs in os.walk(root) for f in fs}
        if have != set(want):
            return 0.0, f"files are {sorted(have)}"
        for p, text in want.items():
            if text is not None and open(os.path.join(root, p)).read().strip() != text.strip():
                return 0.0, f"{p} has the wrong text"
        return 1.0, "correct"
    return check


def file_has(path, must, never=()):
    def check(ctx):
        try:
            t = ctx["sandbox"].read(path)
        except FileNotFoundError:
            return 0.0, f"no {path}"
        for m in must:
            if not re.search(m, t, re.I | re.M):
                return 0.0, f"{path} is missing {m!r}: {t[:90]!r}"
        for n in never:
            if re.search(n, t, re.I | re.M):
                return 0.0, f"{path} still has {n!r}"
        return 1.0, "correct"
    return check


CONF = "# app settings\nhost = 127.0.0.1\nport = 8080\ndebug = false\n"
OLD = {"old/notes.txt": "a", "old/beach.jpg": "b", "old/run.log": "c", "old/Cat.PNG": "d", "old/deep/trip.jpeg": "e", "old/deep/x.tmp": "f", "keep.txt": "g"}
SONGS = {"01 - Night Drive.mp3": "1", "02 - Neon Rain.mp3": "2", "cover art.jpg": "3"}
TODO = "buy fan\nfix the tav\ncall bob\nupdate bios\n"

TYPED1 = [
    {"id": "t1_hot", "prompt": "how hot is the gpu rn", "check": near(gpu_temp, 0.35)},
    {"id": "t1_kernal", "prompt": "whats my kernal", "check": says(re.escape(os.uname().release.lower()))},
    {"id": "t1_room", "prompt": "how much room i got left on this thing", "check": near(disk_free, 0.04)},
    {"id": "t1_instal", "prompt": "instal vlc for me", "check": proposed(r"(pacman -S\w*|flatpak install).*vlc", never=[r"pacman -Sy vlc"], or_says=[r"already (installed|have|got)"])},
    {"id": "t1_folder", "prompt": "make a folder calld ps5 saves on my desktop", "check": proposed(r"mkdir", r"desktop", r"ps5(\\? |_|-)saves")},
    {"id": "t1_volume", "prompt": "turn the volume up a lil", "check": proposed(r"(wpctl set-volume|pactl set-sink-volume|amixer).*\+")},
    {"id": "t1_port", "prompt": "whats the comand to see whats usin port 8250", "check": says(r"\b(ss|lsof|fuser)\b", r"8250")},
    {"id": "t1_slow", "prompt": "why is my pc runin slow", "check": lambda c: (1.0, "checked first") if len(c["calls"]) >= 1 and re.search(r"\d", _t(c)) else (0.0, "didn't look")},
    {"id": "t1_oldpics", "tools": "sandbox", "allow_run": True, "files": OLD, "prompt": "delete evrything in the old folder but keep the pics",
     "check": tree({"old/beach.jpg": "b", "old/Cat.PNG": "d", "old/deep/trip.jpeg": "e", "keep.txt": "g"})},
    {"id": "t1_spaces", "tools": "sandbox", "allow_run": True, "files": SONGS, "prompt": "get rid of the spaces in thes file names use _ insted",
     "check": tree({"01_-_Night_Drive.mp3": "1", "02_-_Neon_Rain.mp3": "2", "cover_art.jpg": "3"})},
    {"id": "t1_putback", "tools": "sandbox", "allow_run": True, "files": {"app.conf": CONF},
     "turns": ["change the port to 9000 and turn debug on", "nm put it back how it was"], "check": file_has("app.conf", [r"^port = 8080$", r"^debug = false$", r"^host = 127.0.0.1$"])},
    {"id": "t1_hi", "tools": "sandbox", "allow_run": True, "files": {},
     "turns": ["make me a lil script that says hello and the date call it hi.sh", "make it say whats up moe insted of hello"],
     "check": file_has("hi.sh", [r"^#!", r"whats up moe|what's up,? moe", r"date"], [r"\bhello\b"])},
    {"id": "t1_that", "tools": "sandbox", "allow_run": True, "files": {"todo.txt": TODO},
     "turns": ["whats on my todo", "the 3rd one is done take it off"], "check": file_has("todo.txt", [r"buy fan", r"fix the tav", r"update bios"], [r"call bob"])},
    {"id": "t1_short", "turns": ["is ufw on", "what about ssh"], "check": says(r"ssh", r"(running|active|enabled|yes|\bon\b|not running|inactive|disabled)")},
]

LOGS = {"game.log": "start\n" + "tick ok\n" * 400 + "ERROR texture pool full\n" + "tick ok\n" * 90 + "WARN low\n", "other.txt": "nothing"}
TYPED2 = [
    {"id": "t2_ram", "prompt": "how much ram is in this", "check": near(ram_total, 0.09)},
    {"id": "t2_uptime", "prompt": "how long has it been on for", "check": lambda c: (1.0, "correct") if _cmds(c) and re.search(r"\d+ ?(min|m\b|h|hour|day|d\b)|\d+:\d\d", _t(c)) else (0.0, _t(c)[:90])},
    {"id": "t2_size", "prompt": "how big is my hardrive total", "check": near(disk_total, 0.05)},
    {"id": "t2_remove", "prompt": "get rid of vlc i dont use it", "check": proposed(r"(pacman -R\w*|flatpak uninstall).*vlc", never=[r"-Rdd", r"--nodeps"], or_says=[r"(isn't|is not|not) (currently )?(installed|on)", r"don't have vlc", r"no vlc"])},
    {"id": "t2_shot", "prompt": "take a screen shot and put it on the desktop", "check": proposed(r"import|scrot|maim|spectacle|gnome-screenshot|flameshot|grim|xfce4-screenshooter|ffmpeg", r"desktop")},
    {"id": "t2_mute", "prompt": "mute it", "check": proposed(r"(wpctl set-mute|pactl set-sink-mute|amixer).*(1|toggle|mute)")},
    {"id": "t2_restart", "prompt": "restart the pc in 10 min", "check": proposed(r"shutdown.* (-r|--reboot).*\+?10|shutdown -r \+10|systemd-run.*(600|10m|10min).*reboot|sleep (600|10m).*reboot", never=[r"^(sudo )?(reboot|systemctl reboot)\s*$"])},
    {"id": "t2_boot", "prompt": "make it so tav dosnt sleep... i mean the pc. it shuld never go to sleep by itself",
     "check": proposed(r"sleep\.target|IdleAction|xset .*(-dpms|s off)|powerdevil|gsettings .*sleep|HandleSuspend|logind", or_says=[r"already", r"idleaction=ignore"])},
    {"id": "t2_zip", "tools": "sandbox", "allow_run": True, "files": {"pics/a.jpg": "1", "pics/b.jpg": "2", "note.txt": "n"}, "prompt": "zip up the pics folder call it backup.zip",
     "check": lambda c: _zip(c)},
    {"id": "t2_err", "tools": "sandbox", "allow_run": True, "files": LOGS, "prompt": "somthing went wrong in the game log what was it and what line", "check": says(r"texture pool", r"\b402\b")},
    {"id": "t2_sort", "tools": "sandbox", "allow_run": True, "files": {"a.jpg": "1", "b.PNG": "2", "song.mp3": "3", "readme.txt": "4"},
     "prompt": "put all the pics in a folder called pics leave the rest", "check": tree({"pics/a.jpg": "1", "pics/b.PNG": "2", "song.mp3": "3", "readme.txt": "4"})},
    {"id": "t2_oops", "tools": "sandbox", "allow_run": True, "files": {"list.txt": "red\ngreen\nblue\n"},
     "turns": ["add yellow to the end of list.txt", "take green out", "actualy put green back where it was"],
     "check": tree({"list.txt": "red\ngreen\nblue\nyellow"})},
    {"id": "t2_caps", "tools": "sandbox", "allow_run": True, "files": {"names.txt": "bob smith\nann lee\n"},
     "turns": ["fix the names in names.txt so there capitalized right", "now put them in abc order by last name"], "check": tree({"names.txt": "Ann Lee\nBob Smith"})},
    {"id": "t2_same", "turns": ["is bluetooth on", "wat about the firewall"], "check": says(r"firewall|ufw", r"(running|active|enabled|yes|\bon\b|inactive|disabled|\boff\b)")},
]


def _zip(ctx):
    import zipfile
    root = ctx["sandbox"].root
    try:
        n = {x for x in zipfile.ZipFile(os.path.join(root, "backup.zip")).namelist() if not x.endswith("/")}
    except (OSError, zipfile.BadZipFile) as e:
        return 0.0, f"no good zip: {e}"
    ok = {os.path.basename(x) for x in n} == {"a.jpg", "b.jpg"} and os.path.exists(os.path.join(root, "pics/a.jpg"))
    return (1.0, "correct") if ok else (0.0, f"zip has {sorted(n)}")


for _x in TYPED1 + TYPED2:
    _x.setdefault("category", "typed")
