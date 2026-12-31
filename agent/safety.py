"""What Tav may do without asking, and what always needs a yes. Standard library only.

Three layers, so that one mistake here isn't enough:
  1. is_read_only(): a small, strict reader for shell commands. Anything it doesn't fully understand, any program or
     option that isn't known to only look, and anything that reads private files (keys, browser data, password
     stores, shell history) makes Tav ask first.
  2. look_only(): commands that run without asking are started under Landlock, the kernel's own lock: they can't
     write, create or delete files, or open TCP connections, even if layer 1 missed something.
  3. url_needs_ok(): a web address Tav made up himself needs a yes, because an address can carry your data to
     whoever runs that site. Addresses from you, from search results or from links on a page he read don't.

A web page or a file can contain text written to trick an AI model. These rules don't trust the model.
"""
import ctypes
import glob
import os
import re
import resource
import shutil
import struct
import subprocess
import urllib.parse

HOME = os.path.expanduser("~")

# ------------------------------------------------------------------ private files
PRIVATE = [os.path.join(HOME, p) for p in (
    ".ssh", ".gnupg", ".pki", ".password-store", ".local/share/keyrings", ".local/share/kwalletd", ".netrc", ".git-credentials",
    ".aws", ".azure", ".kube", ".docker", ".config/gh", ".config/gcloud", ".config/rclone", ".config/hub", ".npmrc", ".pypirc",
    ".mozilla", ".config/mozilla", ".thunderbird", ".librewolf", ".config/chromium", ".config/google-chrome", ".config/opera",
    ".config/BraveSoftware", ".config/vivaldi", ".config/microsoft-edge", ".var/app/org.mozilla.firefox", ".var/app/com.opera.Opera",
    ".var/app/com.google.Chrome", ".var/app/com.brave.Browser", ".var/app/org.chromium.Chromium", ".var/app/org.mozilla.Thunderbird",
    ".var/app/com.vivaldi.Vivaldi", ".var/app/com.microsoft.Edge", ".var/app/io.gitlab.librewolf-community",
    ".bash_history", ".zsh_history", ".histfile", ".python_history", ".local/share/fish", ".cache/bc250-agent", ".cache/tav250", ".config/tav250/server-key",
    ".claude", ".claude.json", ".local/share/opencode", ".config/qBittorrent", ".config/KeePassXC", ".config/Bitwarden",
    ".bitcoin", ".electrum", ".config/discord", ".config/Signal", ".local/share/TelegramDesktop", ".steam/steam/config",
    ".local/share/Steam/config")]
PRIVATE_NAME = re.compile(
    r"(^|/)(\.ssh|\.gnupg|\.netrc|\.git-credentials|\.env(\.(?!(?:example|sample|template|dist)(?:/|$))[\w-]+)?|id_(rsa|dsa|ecdsa|ed25519)[^/]*|[^/]*\.(kdbx?|pem|key|p12|pfx|ovpn)|"
    r"[^/]*_history|wallet\.dat|cookies\.sqlite|logins\.json|key4\.db|Login Data)(/|$)"
    r"|^/proc/([^/]+/)+(environ|mem|maps|fd|root|cwd)(/|$)|^/proc/kcore|^/etc/g?shadow-?$")


OWN = []  # this session's own folder (pasted text)


def is_private(path, cwd=None):
    """Is this file or folder private (or inside one that is)? Links are followed."""
    full = os.path.join(cwd or os.getcwd(), os.path.expanduser(path))
    if any(os.path.realpath(full).startswith(d + os.sep) for d in OWN):
        return False
    for p in {os.path.normpath(full), os.path.realpath(full)}:
        if PRIVATE_NAME.search(p) or any(p == d or p.startswith(d + os.sep) for d in PRIVATE):
            return True
    real = os.path.realpath(full)
    return any(real == r or real.startswith(r + os.sep) for r in map(os.path.realpath, PRIVATE) if r != HOME)


def private_files(top, hidden=True, limit=20000):
    """Files under this folder that are private by their name (.env, keys). None if there's too much to look through.
    Packages and git's own data are skipped: they hold public certificates by the dozen."""
    out, n = [], 0
    for d, ds, fs in os.walk(top):
        ds[:] = [x for x in ds if x not in ("node_modules", "site-packages", ".git") and (hidden or not x.startswith("."))]
        n += len(ds) + len(fs)
        if n > limit:
            return None
        out += [os.path.join(d, f) for f in fs if (hidden or not f.startswith(".")) and PRIVATE_NAME.search("/" + f)]
    return out


def holds_private(path, cwd=None, names=False, hidden=True):
    """Would reading everything under this folder reach a private one? names: or a file that's private by its name."""
    top = os.path.realpath(os.path.join(cwd or os.getcwd(), os.path.expanduser(path)))
    if top in ("/", "/proc") or top.startswith("/proc/"):
        return True
    if hidden and any(os.path.realpath(d).startswith(top.rstrip("/") + os.sep) and os.path.exists(d) for d in PRIVATE):
        return True
    return names and private_files(top, hidden) != []


# ------------------------------------------------------------------ reading a shell command
SAFE_VARS = {"HOME", "USER", "LOGNAME", "SHELL", "PATH", "PWD", "LANG", "DISPLAY", "WAYLAND_DISPLAY", "DESKTOP_SESSION", "TERM",
             "XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
             "XDG_SESSION_ID", "XDG_DATA_DIRS", "HOSTNAME", "EDITOR"}
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
HIDDEN_CHARS = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]")


def visible(text):
    """Text safe to show: characters that could hide or reorder what the user reads become visible codes."""
    return HIDDEN_CHARS.sub(lambda m: f"\\x{ord(m[0]):02x}" if ord(m[0]) < 256 else f"\\u{ord(m[0]):04x}", text)


class Word(str):
    glob = lead = False  # has an unquoted * ? [ ; starts with one


def read_command(command):
    """[(words, operator after them)] for a plain command line, or None for anything beyond the small part of the
    shell this understands: quotes, $HOME-like variables, * ? [ ], pipes, && || ; and output sent to /dev/null."""
    if "\n" in command or HIDDEN_CHARS.search(command):
        return None
    segs, words, buf, has, i, n = [], [], [], False, 0, len(command)
    is_glob = lead = False

    def end_word():
        nonlocal buf, has, is_glob, lead
        if has:
            w = Word("".join(buf))
            w.glob, w.lead = is_glob, lead
            words.append(w)
        buf, has, is_glob, lead = [], False, False, False

    def variable(i):
        """The value of the variable at command[i] == '$', and where it ends; None if it isn't a plain, known one."""
        m = NAME.match(command, i + 1)
        if m:
            return (os.environ.get(m[0], ""), m.end()) if m[0] in SAFE_VARS else None
        nxt = command[i + 1:i + 2]
        if nxt == "?":
            return "0", i + 2
        return ("$", i + 1) if nxt in ("", " ", '"', "|", "/", ")", "\\", ".", ",", ":") else None

    while i < n:
        c = command[i]
        if c in " \t":
            end_word()
            i += 1
        elif c == "'":
            j = command.find("'", i + 1)
            if j < 0:
                return None
            buf.append(command[i + 1:j])
            has, i = True, j + 1
        elif c == '"':
            has, i = True, i + 1
            while True:
                if i >= n:
                    return None
                c = command[i]
                if c == '"':
                    i += 1
                    break
                if c == "`":
                    return None
                if c == "\\" and command[i + 1:i + 2] in ('"', "\\", "$", "`") and i + 1 < n:
                    buf.append(command[i + 1])
                    i += 2
                elif c == "$":
                    v = variable(i)
                    if v is None:
                        return None
                    buf.append(v[0])
                    i = v[1]
                else:
                    buf.append(c)
                    i += 1
        elif c == "\\":
            if i + 1 >= n:
                return None
            buf.append(command[i + 1])
            has, i = True, i + 2
        elif c == "$":
            v = variable(i) if command[i + 1:i + 2] != '"' else None  # $"..." is a quote of its own
            if v is None or re.search(r"[\s*?\[]", v[0]):
                return None
            buf.append(v[0])
            has, i = True, v[1]
        elif c == "#" and not has:
            break  # a comment: bash ignores the rest of the line too
        elif c == "{" and command[i:i + 2] == "{}":
            buf.append("{}")
            has, i = True, i + 2
        elif c in "`(){}<":
            return None
        elif c in "|&;>":
            if c == ">" or command[i:i + 2] == "&>":
                fd = "".join(buf) if has and not is_glob else ""
                if fd and fd.isdigit() and command[i - 1].isdigit():
                    buf, has = [], False  # the 2 of 2>/dev/null
                else:
                    end_word()
                m = re.match(r"&?>>?\s*/dev/null(?=[\s|;&]|$)|>&[12](?=[\s|;&]|$)", command[i:])
                if not m:
                    return None
                i += m.end()
                continue
            end_word()
            op = command[i:i + 2] if command[i:i + 2] in ("||", "&&") else c
            if op == "&" or command[i:i + 2] in ("|&", ";;", ";&"):
                return None
            segs.append((words, op))
            words, i = [], i + len(op)
        else:
            if c in "*?[":
                is_glob = True
                lead = lead or not has
            buf.append(c)
            has, i = True, i + 1
    end_word()
    return segs + [(words, "")]


# ------------------------------------------------------------------ programs that only look
# For each program: options that would change something, run another program, open a connection or write a file.
# Short options match anywhere in a cluster (-ro); long ones match any shortening too (--outp), as the programs do.
PLAIN = {"ls": "", "lsmem": "", "cat": "", "head": "", "tail": "", "wc": " files0-from", "df": "", "du": " files0-from", "free": "", "uname": "", "lscpu": "", "lsblk": "",
         "lspci": "qQAHO", "lsusb": "", "sensors": "sc set config-file", "uptime": "", "whoami": "", "id": "", "pwd": "", "stat": "",
         "which": "", "echo": "", "printf": "", "cut": "", "tr": "", "nproc": "", "pgrep": "", "diff": "", "cmp": "", "md5sum": "",
         "sha256sum": "", "basename": "", "dirname": "", "realpath": "", "readlink": "", "lsmod": "", "findmnt": "", "cal": "",
         "column": "", "jq": "", "nl": "", "comm": "", "type": "", "true": "", "test": "", "strings": "", "grep": "",
         "file": "CfmzZ files-from compile magic-file uncompress uncompress-noreport", "tree": "oR output", "date": "s set",
         "rg": "z pre pre-glob hostname-bin search-zip", "sort": "oT files0-from output compress-program temporary-directory",
         "ss": "KDE kill diag events", "lsof": "", "vmstat": "", "iostat": "", "mpstat": "", "glxinfo": "", "lsns": "", "locale": "",
         "vainfo": "", "journalctl": "HM host machine cursor-file vacuum-size vacuum-time vacuum-files rotate flush sync "
         "relinquish-var smart-relinquish-var setup-keys update-catalog"}
EXACT = {  # only these words, nothing after them
    "fastfetch": ("", "--logo none", "-l none", "--pipe"), "vulkaninfo": ("", "--summary"), "checkupdates": ("", "--nocolor"),
    "swapon": ("--show", "-s"), "blkid": ("",), "zramctl": ("",), "ufw": ("status", "status verbose", "status numbered"),
    "xset": ("q", "-q"), "xrandr": ("", "--query", "-q", "--listmonitors"), "powerprofilesctl": ("", "get", "list"),
    "ujust": ("--list", "-l", "--summary"), "distrobox": ("list", "ls")}
STARTS = {  # these words, then more is fine
    "hostnamectl": ("", "status"), "timedatectl": ("", "status", "show"),
    "loginctl": ("", "list-sessions", "show-session", "session-status"), "wpctl": ("status", "get-volume", "inspect"),
    "pactl": ("list", "info", "get-default-sink", "get-default-source", "get-sink-volume", "get-sink-mute", "get-source-volume",
              "get-source-mute"),
    "amixer": ("", "get", "sget", "scontrols", "scontents", "controls", "contents", "info"),
    "bluetoothctl": ("show", "list", "devices", "info"),
    "nmcli": ("", "general status", "device status", "device show", "device wifi list", "connection show", "-t device status"),
    "ip": ("a", "addr", "addr show", "address", "link", "link show", "r", "route", "route show", "-br a", "-br addr", "-br link", "neigh"),
    "top": ("-b", "-bn1", "-n1 -b", "-n 1 -b"), "coredumpctl": ("", "list", "info"),
    "btrfs": ("filesystem usage", "filesystem df", "filesystem show", "fi usage", "fi df", "device stats", "subvolume list"),
    "snapper": ("list", "ls", "list-configs"), "rfkill": ("", "list"), "dmesg": ("", "-T", "-H", "--level", "-l", "-k")}
STARTS_NOT = {"hostnamectl": "HM host machine", "timedatectl": "HM host machine", "loginctl": "HM host machine",
              "nmcli": "s show-secrets ask", "coredumpctl": "oDM output debugger machine", "btrfs": "z reset",
              "dmesg": "cCDEn clear read-clear console-off console-on console-level"}
IP_CHANGES = ("add", "del", "delete", "set", "flush", "replace", "change", "append", "save", "restore", "property")
PACKAGES = {  # package tools: only their questions, and only these extra options
    "pacman": ({"-Si", "-Sii", "-Ss"}, "-q --quiet"), "paru": ({"-Si", "-Ss", "-Q", "-Qi", "-Qs"}, ""),
    "yay": ({"-Si", "-Ss", "-Q", "-Qi", "-Qs"}, ""), "rpm": ({"-q", "-qa", "-qi", "-ql", "-qf", "-qR"}, "--last --changelog"),
    "rpm-ostree": ({"status"}, "-v --verbose -b --booted --json"), "brew": ({"list", "info", "search", "outdated"}, "--cask --formula --versions -v"),
    "flatpak": ({"list", "info", "search", "remotes", "remote-ls", "history"}, "--app --runtime --user --system -d --show-details -a --all --updates")}
SYSTEMCTL = {"status", "is-active", "is-enabled", "is-failed", "list-units", "list-unit-files", "list-timers", "show", "cat"}
GIT = {"status", "log", "diff", "show", "ls-files", "rev-parse", "blame", "shortlog", "describe"}
GIT_CONFIG_OK = re.compile(r"^(core\.(repositoryformatversion|filemode|bare|logallrefupdates|ignorecase|precomposeunicode|symlinks|"
                           r"autocrlf|eol)|remote\..*\.(url|fetch|pushurl|tagopt)|branch\..*|user\.(name|email)|pull\.\w+|push\.\w+|"
                           r"init\.\w+|gui\..*|lfs\.repositoryformatversion|color\..*)$", re.I)
SYSTEM_BIN = {"/usr/bin", "/usr/sbin", "/bin", "/sbin", "/usr/local/bin"}
# These keep caches or lock files, or ask their own servers, so the kernel lock would break them:
NEEDS_WRITE = {"checkupdates", "flatpak", "paru", "yay", "brew", "distrobox", "ujust", "rpm-ostree", "rpm", "snapper"}


NAMES_ONLY = {"ls", "stat", "find", "lsblk", "findmnt", "df", "test", "realpath", "readlink", "basename", "dirname", "lsof", "file"}
NEEDS_VIEW = {"ss", "lsof"}  # the lock would hide which program owns a connection


def has_option(args, names):
    """Is one of these options in args? names: short letters, then long names."""
    first, *longs = names.split(" ") if names else [""]
    for a in args:
        if a == "--":
            return False
        if a.startswith("--"):
            opt = a[2:].split("=", 1)[0]
            if any(x.startswith(opt) for x in longs):
                return True
        elif a.startswith("-") and len(a) > 1 and set(a[1:]) & set(first):
            return True
    return False


def repo_is_plain(cwd):
    """A project's own git settings can name programs for git to run. Only a project with ordinary settings passes."""
    try:
        r = subprocess.run(["git", "config", "--local", "--no-includes", "--list", "--name-only"], cwd=cwd or None,
                           capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return all(GIT_CONFIG_OK.match(k) for k in r.stdout.split()) if r.returncode == 0 else True


def _paths_ok(cmd, args, cwd):
    """No argument may point at something private."""
    if cmd in ("echo", "printf"):
        return True
    hidden = cmd != "rg" or has_option(args, ".u hidden unrestricted no-ignore")
    recursive = cmd == "rg" or cmd == "grep" and has_option(args, "rRd recursive dereference-recursive directories") or \
        cmd == "diff" and has_option(args, "r recursive")
    here = os.path.realpath(cwd or os.getcwd())
    places = []
    for a in args:
        if a.startswith("~") and a[1:2] not in ("", "/"):
            return False  # ~+ and ~user are places only the shell knows
        found = [a]
        if a.startswith("-"):
            found = [a.split("=", 1)[1]] if "=" in a else [a[a.index("/"):]] if "/" in a else []
            if not a.startswith("--") and any(is_private(a[k:], cwd) for k in range(2, len(a))):
                return False  # -f.env: the value sits right behind the letter
        elif cmd == "git":
            if ":" in a and is_private(a.split(":", 1)[1], cwd):
                return False  # HEAD:.env
            full = os.path.realpath(os.path.join(here, os.path.expanduser(a)))
            if os.path.isdir(full) and not (full + os.sep).startswith(here + os.sep):
                return False  # git diff reads whole folders outside the project
        for p in found:
            if getattr(a, "glob", False):
                found_now = glob.glob(os.path.join(cwd or os.getcwd(), os.path.expanduser(p)), include_hidden=True)[:5000]
                if any(is_private(x, cwd) for x in found_now):
                    return False
                places += found_now[:200]
            if is_private(p, cwd) or p.startswith("/dev/") and p != "/dev/null" and cmd not in NAMES_ONLY:
                return False  # (devices can be endless, or a keyboard)
            places.append(p)
    if recursive:
        there = [p for p in places if os.path.isdir(os.path.join(cwd or os.getcwd(), os.path.expanduser(p)))]
        return not any(holds_private(p, cwd, names=True, hidden=hidden) for p in there or ["."])
    return True


def _segment_ok(words, cwd):
    if not words:
        return True
    cmd, args = words[0], words[1:]
    if cmd == "command":
        return len(args) > 1 and args[0] in ("-v", "-V") and not any(a.startswith("-") for a in args[1:])
    if any("://" in a for a in args) and cmd not in ("echo", "printf", "grep", "rg"):
        return False
    if len(args) == 1 and args[0] in ("--help", "--version", "-V", "-h") and "/" not in cmd and (args[0] != "-h" or cmd in PLAIN):
        found = shutil.which(cmd) or ""
        if os.path.dirname(os.path.realpath(found)) in SYSTEM_BIN:  # `prog --help` for installed programs
            return True
    if not _paths_ok(cmd, args, cwd):
        return False
    if any(getattr(a, "lead", False) for a in args) and cmd not in ("ls", "cat", "head", "wc", "stat", "du", "echo", "md5sum", "sha256sum"):
        return False  # *: a file named like an option would become one
    line = " ".join(args)
    if cmd == "jq" and (re.search(r"\b(import|include)\b", line) or has_option(args, "L library-path")):
        return False  # its modules can read files from anywhere
    if cmd in PLAIN:
        return not has_option(args, PLAIN[cmd])
    if cmd in EXACT:
        return line in EXACT[cmd]
    if cmd in STARTS:
        if has_option(args, STARTS_NOT.get(cmd, "")) or cmd == "ip" and set(args) & set(IP_CHANGES):
            return False
        return any(line == x or (x and line.startswith(x + " ")) for x in STARTS[cmd])
    if cmd in PACKAGES:
        ask, extra = PACKAGES[cmd]
        if not args or not (args[0] in ask or cmd == "pacman" and re.fullmatch(r"-Q[a-zA-Z]*", args[0])):
            return False
        return all(not a.startswith("-") or a in extra.split() for a in args[1:])
    if cmd == "ps":  # `ps e` prints programs' environment, which can hold passwords
        return "environ" not in line.lower() and not any(re.fullmatch(r"[aAcefghjklmnorSTtuUvwxXZ]*e[aAcefghjklmnorSTtuUvwxXZ]*", a) for a in args)
    if cmd == "seq":
        return all(re.fullmatch(r"-?\d{1,6}", a) for a in args)
    if cmd == "getent":
        return bool(args) and args[0] in ("passwd", "group", "services", "protocols")
    if cmd == "uniq":
        return len([a for a in args if not a.startswith("-")]) <= 1
    if cmd == "find":
        return not any(a in ("-delete", "-exec", "-execdir", "-ok", "-okdir") or a.startswith(("-fprint", "-fls")) for a in args)
    if cmd == "systemctl":
        rest = [a for a in args if a != "--user"]
        return not has_option(args, "HM host machine root image") and bool(rest) and (
            rest[0] in SYSTEMCTL or set(rest) <= {"--failed", "--all", "--no-pager", "--no-legend", "--plain"})
    if cmd == "git":
        return bool(args) and args[0] in GIT and not has_option(args[1:], "O output ext-diff textconv show-signature no-index") and repo_is_plain(cwd)
    return False


def is_read_only(command, cwd=None):
    """True only for commands that can just look, and don't look at anything private. As root, nothing is."""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return False
    segs = read_command(command)
    if not segs or not any(w for w, _ in segs) or any(not w for w, _ in segs[:-1]) or not segs[-1][0] and segs[-2:][0][1] != ";":
        return False
    try:
        return all(_segment_ok(w, cwd) for w, _ in segs)
    except (OSError, ValueError):
        return False


ROOT = re.compile(r"(^|[;&|(`\s/'\"])(sudo|pkexec|doas|run0|su(?=\s))\b")


# ------------------------------------------------------------------ the kernel's lock for commands that just look
_LL_WRITE = sum(1 << b for b in (1, 4, 5, 6, 7, 8, 9, 10, 11, 12))  # write, remove, make anything
_libc = None
try:
    _libc = ctypes.CDLL(None, use_errno=True)
except OSError:
    pass


def landlock_version():
    """0 if this kernel doesn't have it."""
    return max(0, _libc.syscall(444, None, ctypes.c_size_t(0), ctypes.c_uint32(1))) if _libc else 0


LANDLOCK = landlock_version()


def _lock(network):
    fs = _LL_WRITE | (1 << 13 if LANDLOCK >= 2 else 0) | (1 << 14 if LANDLOCK >= 3 else 0)
    net = 3 if LANDLOCK >= 4 and not network else 0  # bind and connect over TCP
    attr = struct.pack("QQ", fs, net) if LANDLOCK >= 4 else struct.pack("Q", fs)
    rules = _libc.syscall(444, attr, ctypes.c_size_t(len(attr)), ctypes.c_uint32(0))
    if rules < 0:
        raise OSError("landlock")
    dev = os.open("/dev", os.O_PATH | os.O_CLOEXEC)  # /dev/null, and the GPU for vulkaninfo
    _libc.syscall(445, rules, 1, struct.pack("=Qi", (1 << 1) | (fs & (1 << 14)), dev), ctypes.c_uint32(0))
    if _libc.prctl(38, 1, 0, 0, 0) or _libc.syscall(446, rules, ctypes.c_uint32(0)):
        raise OSError("landlock")
    os.close(rules)
    os.close(dev)


def clean_env():
    """The environment without anything that looks like a password or a key."""
    return {k: v for k, v in os.environ.items() if not re.search(r"KEY|TOKEN|SECRET|PASS|CREDENTIAL|COOKIE", k, re.I)}


def look_only(command):
    """(preexec function, environment) for a command that runs without asking."""
    segs = read_command(command) or []
    names = {w[0] for w, _ in segs if w}
    env = clean_env()
    env.pop("RIPGREP_CONFIG_PATH", None)
    env.update(GIT_CONFIG_COUNT="4", GIT_CONFIG_KEY_0="core.fsmonitor", GIT_CONFIG_VALUE_0="false", GIT_CONFIG_KEY_1="core.hooksPath",
               GIT_CONFIG_VALUE_1="/dev/null", GIT_CONFIG_KEY_2="diff.ignoreSubmodules", GIT_CONFIG_VALUE_2="all",
               GIT_CONFIG_KEY_3="core.pager", GIT_CONFIG_VALUE_3="cat", GIT_OPTIONAL_LOCKS="0", PAGER="cat", SYSTEMD_PAGER="")
    lock = bool(LANDLOCK) and not names & (NEEDS_WRITE | NEEDS_VIEW)

    def before():
        resource.setrlimit(resource.RLIMIT_FSIZE, (128 << 20, 128 << 20))  # what it prints is kept in memory (pactl needs 64)
        if lock:
            _lock(network=False)
    return before, env


# ------------------------------------------------------------------ web addresses
TRUSTED = ("archlinux.org", "cachyos.org", "bazzite.gg", "universal-blue.org", "fedoraproject.org", "kernel.org", "freedesktop.org",
           "github.com", "raw.githubusercontent.com", "gitlab.com", "wikipedia.org", "flathub.org", "protondb.com", "python.org",
           "debian.org", "kde.org", "gnome.org", "mozilla.org", "huggingface.co", "winehq.org", "steampowered.com")
HOST = re.compile(r"\b(?:[a-z0-9-]+\.)+[a-z]{2,}\b", re.I)


def same_site(host, sites):
    host = (host or "").lower().rstrip(".")
    return any(host == s or host.endswith("." + s) for s in sites)


def bare(url):
    return urllib.parse.urldefrag(url)[0].rstrip("/")


def url_needs_ok(url, seen_urls, user_text):
    """True if Tav came up with this address himself and it isn't on a well-known site."""
    try:
        host = urllib.parse.urlsplit(url).hostname
    except ValueError:
        return True
    typed = {h.lower() for h in HOST.findall(user_text)}
    return not (bare(url) in seen_urls or same_site(host, TRUSTED) or (host or "").lower() in typed)
