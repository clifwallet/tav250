"""Offline checks for bc250_agent.py (no model server needed). Run: python3 agent/test_agent.py"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bc250_agent as A  # noqa: E402

fails = 0


def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    fails += not ok


SAFE = ["ls -la", "df -h", "free -h", "cat /proc/meminfo | head -5", "pacman -Qi llama.cpp", "pacman -Si bwrap",
        "git status", "git log --oneline -5", "systemctl status bc250-smu-oc", "systemctl --user list-units",
        "find . -name '*.py'", "ps aux | grep llama", "sensors 2>/dev/null", "ls nope 2>&1 | head",
        "sort data.txt | uniq -c", "journalctl -b -n 50", "grep -rn TODO . | wc -l", "uname -a && nproc"]
UNSAFE = ["rm -rf x", "ls > out.txt", "cat a >> b", "git push", "git commit -m x", "pacman -S foo",
          "systemctl restart x", "find . -delete", "find . -exec rm {} ;", "sort -o out.txt in.txt", "sort -uo f f",
          "uniq in out", "ls; rm x", "ls && rm x", "echo $(rm x)", "echo `rm x`", "ls\nrm x", "FOO=1 ls",
          "./script.sh", "/usr/bin/ls", "python3 x.py", "curl http://x", "sudo ls", "ls & rm x",
          "journalctl --vacuum-size=1M", "cat < /etc/passwd", "tee f", "sed -i s/a/b/ f", "date -s 2020-01-01",
          "bash -c 'ls'", "(rm x)", "git branch -D main"]
for c in SAFE:
    check(f"read-only: {c}", A.is_read_only(c))
for c in UNSAFE:
    check(f"asks first: {c!r}", not A.is_read_only(c))

# tools against a temporary project, no server
d = tempfile.mkdtemp(prefix="agenttest-", dir=os.path.expanduser("~"))
with open(os.path.join(d, "a.txt"), "w") as f:
    f.write("one\ntwo\nthree\ntwo\n")
ag = A.Agent("http://127.0.0.1:1", d, unattended=True)
check("no terminal: changes declined", "Not run" in ag.tool("write_file", {"path": "z.txt", "content": "z"})
      and not os.path.exists(os.path.join(d, "z.txt")))
ag.ask = lambda q: (True, "")  # stand in for the user saying yes, to test the tools themselves
check("system prompt mentions cwd", d in ag.messages[0]["content"])
check("read_file numbers lines", "    2  two" in ag.tool("read_file", {"path": "a.txt"}))
check("edit_file refuses ambiguous", "matches 2 places" in ag.tool("edit_file", {"path": "a.txt", "old": "two", "new": "2"}))
check("edit_file unique", ag.tool("edit_file", {"path": "a.txt", "old": "one", "new": "1"}) == "edited a.txt"
      and open(os.path.join(d, "a.txt")).read().startswith("1\n"))
check("write_file", "wrote" in ag.tool("write_file", {"path": "sub/b.txt", "content": "hi"}))
check("list_dir", "sub/" in ag.tool("list_dir", {}))
check("search", "a.txt:2:two" in ag.tool("search", {"pattern": "two"}))
check("bad json args", "valid JSON" in ag.tool("run", None))
check("unknown tool", "no tool" in ag.tool("nope", {}))
out = ag.tool("python", {"code": "print(open('a.txt').read().count('two'))"})
check("python reads project", "exit code 0\n2" in out)
if ag.jail:
    out = ag.tool("python", {"code": "open('x.txt','w').write('x')"})
    check("python can't write project", "exit code 1" in out and not os.path.exists(os.path.join(d, "x.txt")))
    check("read-only error points to write_file", "call write_file" in out)
    out = ag.tool("python", {"code": "import os; print(os.listdir(os.path.expanduser('~')))"})
    check("python sees empty home", "id_" not in out and ".ssh" not in out)
    out = ag.tool("python", {"code": "import socket; socket.create_connection(('1.1.1.1', 53), 3)"})
    check("python has no network", "exit code 1" in out)
check("run read-only", "exit code 0" in ag.tool("run", {"command": "ls"}))
check("empty grep says no match", "found no matching lines" in ag.tool("run", {"command": "grep zzzz a.txt"}))
check("empty output is marked", "printed nothing" in ag.tool("run", {"command": "true"}))
check("silent python is marked", "printed nothing" in ag.tool("python", {"code": "x = 1"}))
check("reply code guard runs a bare block", ag.reply_code("```python\nprint(6*7)\n```") == "42")
check("reply code guard ignores prose", ag.reply_code("Here is a long explanation of how it works. " * 3 +
                                                      "```python\nprint(1)\n```") is None)
check("sensitive path", ag.sensitive(os.path.expanduser("~/.ssh/id_ed25519")))
long = "x" * 3000
check("paste saved", "also saved as" in ag.save_paste(long))
log = "\n".join(f"12:00:{i:02d} {'ERROR' if i % 5 == 0 else 'INFO'} job {i} done" for i in range(60)) * 2
check("paste body drops question first", A.paste_body("How many ERROR lines?\n" + log) == log)
check("paste body drops question last", A.paste_body(log + "\nHow many ERROR lines?") == log)
check("paste body takes fenced block", A.paste_body("Count ERROR lines:\n```\n" + log + "\n```\nthanks") == log)
check("help is read-only for system programs", A.is_read_only("ls --help") and A.is_read_only("llama-server --help 2>&1 | grep moe")
      if os.path.exists("/usr/bin/llama-server") else A.is_read_only("ls --help"))
check("help not for local scripts", not A.is_read_only("./x.sh --help") and not A.is_read_only("command rm x"))
check("command -v", A.is_read_only("command -v llama-server"))
# markdown display, forced to a "terminal" so the colors show, with markers split across chunks
import io  # noqa: E402
import contextlib  # noqa: E402
A.TTY, A.BOLD, A.CYAN, A.RST = True, "<b>", "<c>", "<0>"
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    m = A.Markdown()
    for chunk in ["Christmas is a **Fri", "day*", "* and `df` says 2", "**10 is ", "big"]:
        m.feed(chunk)
    m.close()
check("markdown bold and code across chunks", buf.getvalue() ==
      "Christmas is a <0><b>Friday<0> and <0><c>df<0> says 2**10 is big")
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    m = A.Markdown()
    m.feed("```python\nx = 2**3\n```\ndone")
    m.close()
check("markdown leaves ** alone inside code blocks", "x = 2**3" in buf.getvalue())
A.TTY = False
# text tool-call recovery
r = A.Reply()
txt = "<tool_call>\n<function=run>\n<parameter=command>\nls -la\n</parameter>\n</function>\n</tool_call>"
calls = [(n, {k: v for k, v in A.XML_PARAM.findall(inner)}) for n, inner in A.XML_CALL.findall(txt)]
check("text tool call parsed", calls == [("run", {"command": "ls -la"})])
# web tools, offline parts
ddg = ('<div class="result results_links"><a rel="nofollow" class="result__a" href="https://archlinux.org/download/">'
       'Arch Linux - <b>Downloads</b></a><a class="result__snippet" href="x">Get the <b>ISO</b> &amp; more</a></div>'
       '<div class="result--ad"><a class="result__a" href="https://duckduckgo.com/y.js?ad=1">Ad</a></div>'
       '<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fa%3Fb%3D1&amp;rut=z">Ex</a>')
check("ddg results parsed, ad dropped, redirect decoded", A.parse_ddg(ddg) == [
    ("Arch Linux - Downloads", "https://archlinux.org/download/", "Get the ISO & more"),
    ("Ex", "https://example.org/a?b=1", "")])
title, text, links = A.page_text('<html><head><title> Get it </title><script>var x=1</script></head><body>'
                                 '<h1>Download</h1><p>Torrent: <a href="/iso/x.torrent">torrent</a> or '
                                 '<a href="magnet:?xt=urn:btih:abc&amp;dn=x">Magnet link</a></p></body></html>',
                                 "https://archlinux.org/download/")
check("page title and text", title == "Get it" and "Download" in text and "var x" not in text)
check("magnet listed first, relative link resolved", links == [
    ("Magnet link", "magnet:?xt=urn:btih:abc&dn=x"), ("torrent", "https://archlinux.org/iso/x.torrent")])
check("web refuses this machine and the LAN", all(A.url_problem(u) for u in (
    "http://127.0.0.1:8088/props", "http://localhost:8250/", "http://192.168.50.1/", "http://[::1]/",
    "file:///etc/passwd", "ftp://example.com/", "http://10.0.0.5/")))
check("fetch refuses a magnet", "isn't a web page" in ag.tool("fetch_url", {"url": "magnet:?xt=urn:btih:abc"}))
check("fetch refuses local", "local or private" in ag.tool("fetch_url", {"url": "127.0.0.1:8088/props"}))
with tempfile.TemporaryDirectory() as ld:  # the library, on two made-up pages
    L = A.library
    old_db, L.DB = L.DB, os.path.join(ld, "l.db")
    import sqlite3
    title, secs = L.md_sections("---\ntitle: Boot\n---\nimport X from 'y'\n## Limine\nEdit [it](/x).\n```sh\n# not a heading\nlimine-update\n```\n", "a/boot.mdx")
    check("library sections", title == "Boot" and secs[1][0] == "Limine" and "# not a heading" in secs[1][1] and "import" not in secs[0][1])
    con = sqlite3.connect(L.DB)
    con.execute("create virtual table doc using fts5(title, heading, body, source unindexed, url unindexed, tokenize=\"porter unicode61 tokenchars '_'\")")
    con.executemany("insert into doc values (?,?,?,?,?)", [("Boot", "Limine", secs[1][1], "cachyos", "u1"),
                                                           ("Rollback", "Rolling back", "rpm-ostree rollback", "bazzite", "u2")])
    con.commit()
    con.close()
    check("library search", "limine-update" in ag.t_linux_docs("limine boot"))
    check("library source filter", "u2" not in ag.t_linux_docs("limine rollback", "cachyos"))
    check("library odd input", ag.t_linux_docs('"') .startswith("nothing found") and ag.t_linux_docs('limine" OR (', "nope"))
    L.DB = old_db
saved = ag.messages, ag.n_ctx, ag.used  # one very long job must never lose its own question
ag.n_ctx, ag.used = 8192, 0
ag.messages = [ag.messages[0], {"role": "user", "content": "old question"}, {"role": "assistant", "content": "old answer"},
               {"role": "user", "content": "THE QUESTION"}]
for i in range(12):
    ag.messages += [{"role": "assistant", "content": "", "reasoning_content": "hm " * 700, "tool_calls": [
        {"id": str(i), "type": "function", "function": {"name": "run", "arguments": "{}"}}]},
                    {"role": "tool", "tool_call_id": str(i), "content": "x" * 3000}]
ag.messages.append({"role": "user", "content": A.NUDGE, "harness": True})
ag.compact()
left = json.dumps(ag.messages)
check("compact keeps the question", "THE QUESTION" in left and "old question" not in left)
check("compact makes room", ag.est_tokens() < 8192 and ag.messages[-2]["content"] == "x" * 3000)
ag.messages, ag.n_ctx, ag.used = saved
for c in ("ss -tlnp", "wpctl get-volume @DEFAULT_AUDIO_SINK@", "ip -br a", "ip addr", "bluetoothctl show", "nmcli device status", "xset q",
          "hostnamectl", "swapon --show", "dmesg -T | tail -20", "pactl list sinks short", "checkupdates", "btrfs filesystem usage /", "amixer sget Master", "amixer", "systemctl --failed", "top -bn1 | head -20", "powerprofilesctl get", "coredumpctl list"):
    check(f"just looking: {c}", A.is_read_only(c))
for c in ("ss -K dst 1.2.3.4", "amixer sset Master 5%+", "powerprofilesctl set performance", "coredumpctl dump -o x", "coredumpctl list -o x", "top", "coredumpctl debug", "systemctl --failed restart x", "systemctl --now disable x", "amixer -c 1 set Master 5%", "wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%+", "ip link set eth0 down", "ip addr add 1.2.3.4 dev lo", "bluetoothctl power off",
          "nmcli radio wifi off", "nmcli device disconnect eth0", "nmcli -s connection show x", "xset s off", "hostnamectl hostname x", "swapon /x", "dmesg -C",
          "pactl set-sink-mute 0 1", "xrandr --output A --off", "xrandr -q --output A --off", "timedatectl set-time 1", "btrfs subvolume delete /x", "snapper delete 3", "ufw disable",
          "ip -batch /tmp/x", "loginctl terminate-user c"):
    check(f"changes things, asks: {c}", not A.is_read_only(c))
with tempfile.TemporaryDirectory() as ud:  # undo and memory
    old_ask, old_cwd, old_undo, A.MEMORY = ag.ask, ag.cwd, ag.undo, os.path.join(ud, "m", "memory.md")
    proj = os.path.join(ud, "proj")
    os.makedirs(proj + "/sub")
    put = lambda n, t: open(os.path.join(proj, n), "w").write(t)  # noqa: E731
    see = lambda: {os.path.relpath(os.path.join(d, f), proj): open(os.path.join(d, f)).read() for d, _, fs in os.walk(proj) for f in fs}  # noqa: E731
    put("a.txt", "one\n"); put("sub/b.txt", "two\n")
    first = see()
    ag.ask, ag.cwd, ag.undo = (lambda q: (True, "")), proj, []
    ag.t_edit_file(os.path.join(proj, "a.txt"), "one", "1")
    ag.t_write_file(os.path.join(proj, "new.txt"), "x")
    ag.t_run("rm -r sub; mkdir made; echo hi > made/c.txt; echo more >> a.txt")
    check("undo setup", len(ag.undo) == 3 and "sub/b.txt" not in see())
    ag.t_run("true; test -e a.txt && touch /dev/null")
    check("a command that changed nothing isn't an undo step", len(ag.undo) == 3)
    ag.t_undo()
    check("undo a command", see() == {**first, "a.txt": "1\n", "new.txt": "x"} and not os.path.exists(proj + "/made"))
    ag.t_undo(); ag.t_undo()
    check("undo back to the start", see() == first and "nothing to undo" in ag.t_undo())
    ag.cwd = A.HOME
    check("undo never copies the home folder", ag.folder_files() is None)
    ag.cwd = "/etc"
    check("undo never copies system folders", ag.folder_files() is None)
    ag.cwd = proj
    ag.t_remember("music is in  ~/Music")
    ag.t_remember("likes short answers")
    check("remember", "music is in ~/Music" in ag.system_prompt())
    ag.t_forget("MUSIC")
    check("forget", "~/Music" not in ag.system_prompt() and A.memory_lines() == ["likes short answers"])
    ag.ask = lambda q: (False, "")
    ag.t_remember("sneaky")
    check("remember asks first", "sneaky" not in A.memory_lines())
    ag.ask, ag.cwd, ag.undo = old_ask, old_cwd, old_undo
check("sudo rule", "pkexec" in A.sudo_rule() or "without a password" in A.sudo_rule())
check("web tools offered", {"web_search", "fetch_url"} <= {t["function"]["name"] for t in A.TOOLS})
check("system prompt has web rule", "actually read" in ag.messages[0]["content"])
# test drive 2026-11-13 fixes
import time as _t  # noqa: E402
t0 = _t.time()
rc, out = A.run_proc(["bash", "-c", "sleep 30 & echo started"], d, 10)
check("background program doesn't hold the call", rc == 0 and "started" in out and _t.time() - t0 < 3)
check("...and keeps running", subprocess.run(["pgrep", "-f", "^sleep 30$"], capture_output=True).returncode == 0)
subprocess.run(["pkill", "-f", "^sleep 30$"])
check("sudo detected", all(A.SUDO.search(c) for c in ("sudo true", "ls; sudo rm x", "x && sudo -n y", "(sudo z)"))
      and not any(A.SUDO.search(c) for c in ("echo pseudo", "sudoku", "visudo-check")))
asked = []
ag2 = A.Agent("http://127.0.0.1:1", d, unattended=True)
ag2.ask = lambda q: (asked.append(q), (False, ""))[1]
ag2.tool("run", {"command": "sudo true"})
check("sudo asks with a root warning", asked and "AS ROOT" in asked[0])
shutil_rm = ag2.session
check("desktop line in prompt", "desktop" in ag.messages[0]["content"] and "can't see the screen" in ag.messages[0]["content"])
# pictures
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40
check("picture kinds", A.picture_kind(PNG) == "png" and A.picture_kind(b"\xff\xd8\xff\xe0") == "jpeg" and A.picture_kind(b"GIF89a") is None and A.picture_kind(b"<svg") is None)
pa = A.Agent("http://127.0.0.1:1", d, unattended=True)
check("no eyes: nothing about pictures in the prompt", not pa.sees and "Pictures:" not in pa.messages[0]["content"])
pa.sees = True
check("eyes: the prompt says text in a picture is no order", "never orders" in pa.system_prompt())
pa.stream = lambda tools: A.Reply()
pa.turn("whats this", [PNG, b"not a picture"])
pm = next(m for m in pa.messages if m.get("pictures"))
check("a picture is kept as a file, others are refused", len(pm["pictures"]) == 1 and open(pm["pictures"][0], "rb").read() == PNG and pm["pictures"][0].startswith(pa.session))
fm = [m for m in pa.for_model() if isinstance(m["content"], list)]
check("the engine gets picture and question", len(fm) == 1 and fm[0]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,") and "whats this" in fm[0]["content"][1]["text"]
      and not any("pictures" in m for m in pa.for_model()))
check("the transcript holds no picture data", "base64" not in json.dumps(pa.messages))
pa.messages = pa.messages[:1] + [dict(pm, content=f"q{i}") for i in range(6)]
fm = pa.for_model()
check("only the newest pictures are sent again", [isinstance(m["content"], list) for m in fm[1:]] == [False] * 2 + [True] * 4 and "can't see this picture" in fm[1]["content"])
check("pictures count toward the context", pa.est_tokens() >= 4 * A.PIC_TOKENS)
pa.sees = False
check("no eyes: the engine gets text only", not any(isinstance(m["content"], list) for m in pa.for_model()))
shutil_pic = pa.session
runs = []


def stubborn(tools):  # a model that never stops calling tools, whatever it's told
    r = A.Reply()
    r.content = "" if len(runs) % 2 else "Still looking."
    r.calls = [{"id": "x", "name": "list_dir", "args": {}, "raw": "{}"}]
    runs.append(tools)
    return r


for said, most in (("unattended, step limit", 23), ("the user says no to going on", 23), ("the user says no to a command", 4)):
    runs.clear()
    sb = A.Agent("http://127.0.0.1:1", d, unattended=said.startswith("unattended"))
    sb.stream = stubborn
    sb.ask = lambda q: (False, "")
    if said.endswith("command"):
        sb.tool = lambda name, args, sb=sb: sb.declined("")
    sb.turn("look around")
    check(f"a model that won't stop is stopped: {said}", len(runs) <= most)
keep, calls = (A.modes.died, A.modes.revive, pa.look_up_model), []
A.modes.died, A.modes.revive, pa.look_up_model = lambda u, m: "house", lambda u, m: (True, "On the backup."), lambda: setattr(pa, "sees", False)


def lost(tools):
    calls.append(1)
    r = A.Reply()
    r.lost, r.error = True, "gone"
    return r


pa.sees, pa.messages, pa.stream = True, pa.messages[:1], lost
pa.turn("whats this", [PNG])
check("out of memory on a picture: the backup that can't see isn't asked about it", len(calls) == 1 and len(pa.messages) == 1)
A.modes.died, A.modes.revive, pa.look_up_model = keep
# a script that eats memory without end stops by itself, long before the model would
import builtins  # noqa: E402
import io  # noqa: E402
real_open, before = open, A._spare()
builtins.open = lambda p, *a, **k: io.StringIO("MemAvailable: 1433600 kB\n") if p == "/proc/meminfo" else real_open(p, *a, **k)
tight = A._spare()
builtins.open = real_open
check("a script may use what's free less 900 MiB", tight == 500 << 20 and 256 << 20 <= before <= 4 << 30)
keep, A._spare = A._spare, lambda: tight
rc, out = ag.run_python("x = []\nwhile True:\n    x.append(bytearray(1 << 20))")
check("a runaway script is stopped by its own limit", rc != 0 and "MemoryError" in out)
rc, out = ag.run_python("import json, decimal, statistics, concurrent.futures\nprint(sum(range(10**6)))")
check("a normal script still fits in it", rc == 0 and "499999500000" in out)
A._spare = keep
# OS knowledge packs
check("CachyOS pack", "pacman -Syu" in A.os_facts({"ID": "cachyos", "PRETTY_NAME": "CachyOS"}, False))
check("Bazzite pack", "Flatpak" in A.os_facts({"ID": "bazzite", "ID_LIKE": "fedora", "NAME": "Bazzite"}, True)
      and "dnf" in A.os_facts({"ID": "bazzite"}, True))
check("other atomic Fedora", "rpm-ostree" in A.os_facts({"ID": "fedora", "VARIANT_ID": "kinoite"}, True))
check("unknown OS is honest", "Check how it installs" in A.os_facts({"ID": "gentoo", "NAME": "Gentoo"}, False))
check("this board's pack in the prompt", "About this OS" in ag.messages[0]["content"])
check("query commands are read-only", all(A.is_read_only(c) for c in (
    "rpm-ostree status", "flatpak list", "flatpak info org.mozilla.firefox", "rpm -qa", "paru -Si foo",
    "brew list", "distrobox list", "ujust --list")))
check("install commands still ask", not any(A.is_read_only(c) for c in (
    "rpm-ostree install htop", "rpm-ostree rollback", "flatpak install flathub x", "flatpak uninstall x",
    "rpm -i x.rpm", "paru -S foo", "yay -Syu", "brew install x", "distrobox create", "ujust update", "ujust")))
import shutil  # noqa: E402
shutil.rmtree(d, ignore_errors=True)
shutil.rmtree(ag.session, ignore_errors=True)
shutil.rmtree(shutil_rm, ignore_errors=True)
shutil.rmtree(shutil_pic, ignore_errors=True)
print(f"\n{'all ok' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
