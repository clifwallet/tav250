"""Says in plain words what a command will do, for the approval box. Standard library only.

Fixed rules, not the AI model: text in a web page or a file can trick a model, but it can't change what is written here.
It only looks, and never runs anything. What it doesn't fully know, it says it doesn't know; it must never make a
command sound smaller than it is.
"""
import glob
import os
import re
import urllib.parse

import safety

UNSURE = "I can't explain all of this one. If you're not sure, say no, or ask him what it does."
DANGER = [  # looked for in the raw text too, also when the command can't be read
    (r"\b(curl|wget)\b.*\|\s*(sudo\s+)?(\S*/)?(ba|z|da|fi)?sh\b|\b(ba|z|da|fi)?sh\b\s*(-c\s*)?[\"']?[<$]\(\s*(curl|wget)", "Downloads a script and runs it right away, without you seeing it first."),
    (r"\b(mkfs(\.\w+)?|wipefs|fdisk|sfdisk|sgdisk|parted|blkdiscard|shred)\b|\bdd\b.*\bof=/dev/|>\s*/dev/(sd|nvme|mmcblk|vd)", "Can wipe a whole disk. This can't be undone."),
    (r"\b(flashrom|bc250_?memcfg|efibootmgr|umr)\b", "Changes settings in the board itself, not just in Linux."),
]
RAW = [(r"\brm\b|\bunlink\b|\brmdir\b|-delete\b", "Deletes files.", "Deletes"), (r"\bsed\b[^|;&]*\s-\w*i|\btee\b|(?<![0-9&>])>{1,2}(?!\s*/dev/null|&)", "Writes to a file.", "Writes|Adds to|Replaces")]


def size(n):
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("bytes", "KB", "MB") or n >= 10 else f"{n:.1f} {unit}"
        n /= 1000


def count(n, one):
    return f"{n} {one}" + ("" if n == 1 else "s")


def names(words):
    words = [safety.visible(str(w)) for w in words]
    return ", ".join(words[:4]) + (f" and {len(words) - 4} more" if len(words) > 4 else "")


class Explain:
    def __init__(self, command, cwd, undo_root=None):
        """undo_root: the folder that gets copied first, so changes inside it can be taken back (None: no copy is made)."""
        self.cwd, self.root, self.out, self.known, self.undoable = cwd, undo_root and os.path.realpath(undo_root), [], True, True
        self.final = False  # deletes something
        self.command = command

    # ---- helpers
    def full(self, p):
        return os.path.normpath(os.path.join(self.cwd or "/", os.path.expanduser(p)))

    def touches(self, *paths):
        for p in paths:
            real = os.path.join(os.path.realpath(os.path.dirname(self.full(p))), os.path.basename(self.full(p)))
            if not self.cwd or not self.root or not (real == self.root or real.startswith(self.root + os.sep)):
                self.undoable = False

    def split(self, args, flags="", longs=""):
        """Options that are known and the rest. An option not listed makes the explanation incomplete."""
        opts, rest, only = set(), [], False
        for a in args:
            if only or not a.startswith("-") or a == "-":
                rest.append(a)
            elif a == "--":
                only = True
            elif a.startswith("--"):
                opts.add(a[2:])
                self.known &= a[2:] in longs.split()
            else:
                opts |= set(a[1:])
                self.known &= set(a[1:]) <= set(flags)
        return opts, rest

    def expand(self, words):
        out = []
        for w in words:
            if getattr(w, "glob", False) and self.cwd:
                out += sorted(glob.glob(os.path.join(self.cwd, os.path.expanduser(w)))) or [w]
            else:
                out.append(w)
        return out

    def rel(self, p):
        full = self.full(p)
        return os.path.relpath(full, self.cwd) if self.cwd and full.startswith(self.cwd.rstrip("/") + os.sep) else full

    def measure(self, path):
        """Files under a folder and their size; third value: False if it couldn't all be counted."""
        n = total = 0
        ok = True

        def failed(_):
            nonlocal ok
            ok = False
        for d, _, fs in os.walk(path, onerror=failed):
            for f in fs:
                n += 1
                try:
                    total += os.lstat(os.path.join(d, f)).st_size
                except OSError:
                    ok = False
            if n > 20000:
                return n, total, False
        return n, total, ok

    # ---- one command
    def remove(self, args):
        opts, rest = self.split(args, "rRfvdiI", "recursive force verbose dir interactive")
        files, folders, gone = [], [], []
        for p in self.expand(rest):
            full = self.full(p)
            (folders if os.path.isdir(full) and not os.path.islink(full) else files if self.cwd and os.path.lexists(full) else gone).append(p)
        self.final = True
        self.touches(*rest)
        if not self.cwd:
            return self.out.append(f"Deletes {names(rest)}.")
        if files:
            total = sum(os.lstat(self.full(p)).st_size for p in files)
            self.out.append(f"Deletes {count(len(files), 'file')} ({size(total)}): {names(map(self.rel, files))}.")
        for p in folders[:4]:
            n, total, ok = self.measure(self.full(p))
            if opts & {"r", "R", "recursive"}:
                self.out.append(f"Deletes the folder {names([self.full(p)])} and everything in it: {'' if ok else 'at least '}{count(n, 'file')}, {size(total)}.")
            else:
                self.out.append(f"{names([self.rel(p)])} is a folder, so this probably won't delete it.")
        if len(folders) > 4:
            self.out.append(f"It also deletes {count(len(folders) - 4, 'more folder')}.")
        if gone:
            self.out.append(f"Deletes {names(gone)}, which isn't there right now.")

    def move_copy(self, cmd, args):
        opts, rest = self.split(args, "rRavfpiunvdP", "recursive archive verbose force no-clobber interactive update parents reflink=auto")
        if len(rest) < 2:
            self.known = False
            return
        src, dst = self.expand(rest[:-1]), rest[-1]
        verb = "Moves" if cmd == "mv" else "Copies"
        into = self.cwd and os.path.isdir(self.full(dst))
        self.touches(dst, *(src if cmd == "mv" else []))
        if cmd == "mv" and len(src) == 1 and not into and os.path.dirname(self.full(src[0])) == os.path.dirname(self.full(dst)):
            self.out.append(f"Renames {names(src)} to {names([dst])}.")
        else:
            self.out.append(f"{verb} {names(map(self.rel, src))} {'into the folder' if into else 'to'} {names([dst])}.")
        over = [t for t in ([os.path.join(self.full(dst), os.path.basename(s.rstrip('/'))) for s in src] if into else [self.full(dst)])
                if self.cwd and os.path.lexists(t)]
        if over and not opts & {"n", "no-clobber"}:
            self.final = True
            self.out.append(f"Replaces what's there now: {names(map(self.rel, over))}.")
        if not self.cwd:
            self.known = False  # can't look whether something gets replaced

    def packages(self, cmd, args):
        """Package managers. True if it was understood."""
        a = [x for x in args if x not in ("--noconfirm", "-y", "--assumeyes", "--needed", "--user", "--system", "--noninteractive", "flathub")]
        if not a:
            return cmd in ("paru", "yay") and not self.out.append("Updates all your programs and the system.")
        first, rest = a[0], a[1:]
        if any(x.startswith("-") for x in rest):
            return False
        if cmd in ("pacman", "paru", "yay"):
            if re.fullmatch(r"-Syy?uu?", first):
                self.out.append("Updates all your programs and the system." + (f" Also installs {names(rest)}." if rest else ""))
            elif re.fullmatch(r"-Sy?", first) and rest:
                self.out.append(f"Installs {names(rest)}.")
                if cmd != "pacman":
                    self.out.append("It can come from the AUR, where anyone can upload packages.")
                if "y" in first:
                    self.out.append("It mixes new and old packages, which can break programs. A full update (-Syu) is safer.")
            elif re.fullmatch(r"-R[nsu]*", first) and rest:
                self.out.append(f"Removes {names(rest)}" + (", with its system-wide settings" if "n" in first else "") + (" and packages only it needed" if "s" in first else "") + ".")
            else:
                return False
        elif cmd == "flatpak" and first in ("install", "uninstall", "remove", "update"):
            self.out.append("Updates " + (names(rest) if rest else "all your Flatpak apps") + "." if first == "update" else
                            f"{'Installs' if first == 'install' else 'Removes'} the app {names(rest)}.")
            return bool(rest) or first == "update"
        elif cmd == "rpm-ostree" and first in ("install", "uninstall", "upgrade", "update", "rollback"):
            self.out.append({"install": f"Adds {names(rest)} to the system.", "uninstall": f"Takes {names(rest)} back out of the system.",
                             "rollback": "Goes back to the previous version of the system."}.get(first, "Updates the system."))
            self.out.append("It takes effect after a restart. `rpm-ostree rollback` takes it back.")
        elif cmd == "ujust" and first == "update" and not rest:
            self.out.append("Updates Bazzite and your apps. It takes effect after a restart.")
        elif cmd in ("dnf", "apt", "apt-get") and first in ("install", "remove", "upgrade", "update"):
            self.out.append({"install": f"Installs {names(rest)}.", "remove": f"Removes {names(rest)}."}.get(first, "Updates " + (names(rest) if rest else "the system or its package lists") + "."))
        else:
            return False
        return True

    def service(self, args):
        a = [x for x in args if x not in ("--now", "--user", "--no-pager", "--quiet", "-q")]
        now = "--now" in args
        if len(a) == 1 and a[0] in ("reboot", "poweroff", "suspend", "hibernate", "daemon-reload"):
            self.out.append({"reboot": "Restarts this PC. Save your work first.", "poweroff": "Turns this PC off. Save your work first.",
                             "daemon-reload": "Makes Linux read its service files again."}.get(a[0], "Puts this PC to sleep."))
            return True
        words = {"start": "Starts {}.", "stop": "Stops {}.", "restart": "Stops {} and starts it again.", "reload": "Makes {} read its settings again.",
                 "enable": "Makes {} start by itself every time" + (", and starts it now." if now else "."),
                 "disable": "Stops {} from starting by itself" + (", and stops it now." if now else ".")}
        if len(a) < 2 or a[0] not in words or any(x.startswith("-") for x in a):
            return False
        self.out.append(words[a[0]].format("the background service " + names(a[1:])))
        return True

    def segment(self, words, after_pipe):
        while words and words[0] == "sudo":
            words = words[1:]
        if not words:
            return
        cmd, args = os.path.basename(words[0]) if words[0].startswith(("/usr/bin/", "/bin/")) else words[0], words[1:]
        before, asked = len(self.out), self.undoable
        if cmd == "cd" and len(args) == 1:
            self.cwd = self.full(args[0]) if self.cwd and os.path.isdir(self.full(args[0])) else None
            return
        if self.looks(words):
            return
        if cmd in safety.PLAIN and any(safety.is_private(self.full(a)) for a in args if not a.startswith("-")):
            self.out.append("Reads private files, like keys, passwords or browser data.")
        self.undoable = False  # until a rule below says which files it touches
        if cmd in ("rm", "unlink", "rmdir"):
            self.undoable = asked
            self.remove(args)
        elif cmd in ("mv", "cp"):
            self.undoable = asked
            self.move_copy(cmd, args)
        elif cmd in ("mkdir", "touch"):
            self.undoable = asked
            _, rest = self.split(args, "pv", "parents verbose")
            self.touches(*rest)
            self.out.append(f"Makes the {'folder' if cmd == 'mkdir' else 'file'} {names(rest)}" + (", or updates its date if it's there." if cmd == "touch" else "."))
        elif cmd in ("chmod", "chown"):
            opts, rest = self.split([a for a in args if not re.fullmatch(r"[-+=][rwxX]+", a)], "Rv", "recursive verbose")
            self.out.append(f"Changes who may {'read, change or run' if cmd == 'chmod' else 'own'} {names(rest[-1:] if len(rest) < 3 else rest[1:])}"
                            + (" and everything in it" if opts & {"R", "recursive"} else "") + ".")
        elif cmd == "gio" and args[:1] == ["trash"] and args[1:] and not any(a.startswith("-") for a in args[1:]):
            self.out.append(f"Moves {names(args[1:])} to the trash. You can get it back from there.")
        elif cmd in ("pacman", "paru", "yay", "flatpak", "rpm-ostree", "ujust", "dnf", "apt", "apt-get") and self.packages(cmd, args):
            pass
        elif cmd == "systemctl" and self.service(args):
            pass
        elif cmd in ("reboot", "poweroff") and not args:
            self.service([cmd])
        elif cmd in ("kill", "pkill", "killall") and args:
            hard = "-9" in args or "-KILL" in args or "-SIGKILL" in args
            self.known &= all(a in ("-9", "-KILL", "-SIGKILL", "-15", "-TERM", "-f", "-x") for a in args if a.startswith("-"))
            self.out.append(f"Closes {'the program with number' if cmd == 'kill' else 'every program matching'} {names(a for a in args if not a.startswith('-'))}"
                            + (" by force. Unsaved work in it is lost." if hard else ". Unsaved work in it can be lost."))
        elif cmd in ("curl", "wget") and any("://" in a for a in args):
            hosts = sorted({urllib.parse.urlsplit(a).hostname or "?" for a in args if "://" in a})
            sends = any(re.match(r"-[A-Za-z]*[dFTXK]|--(data|form|upload|request|post|json|config|body)", a) for a in args)
            self.known &= not sends
            self.out.append(f"{'Can send data to' if sends else 'Downloads from'} {names(hosts)}.")
        elif cmd == "git" and args[:1] in (["clone"], ["pull"], ["push"], ["commit"], ["add"]):
            self.out.append({"clone": "Downloads a copy of a project.", "pull": "Downloads the newest version of this project.", "add": "Marks files for the next saved version of this project.",
                             "push": "Uploads this project's saved changes. Others may be able to see them.", "commit": "Saves a version of this project."}[args[0]])
            self.known &= not any(a in ("-f", "--force", "--force-with-lease", "--amend", "--delete", "-c", "--mirror", "--no-verify") or a.startswith(("--upload-pack", "--config")) for a in args)
        elif cmd in ("bash", "sh", "zsh", "fish", "python", "python3") or cmd.startswith(("./", "/", "~")):
            what = cmd if cmd.startswith(("./", "/", "~")) else next((a for a in args if not a.startswith("-")), "")
            self.out.append(f"Runs the program {names([what])}. What that does depends on what's in it." if what else "Runs a program.")
            self.known &= not after_pipe and not any(a.startswith("-") and a != "-u" for a in args) if cmd not in (what,) else True
        else:
            self.known = False
        if len(self.out) == before and self.known:
            self.known = False

    @staticmethod
    def looks(words):
        try:
            return safety._segment_ok(words, None)
        except (OSError, ValueError):
            return False

    def lines(self):
        root = bool(safety.ROOT.search(self.command))
        command, target = self.command, None
        segs = safety.read_command(command)
        if segs is None:  # one plain "> file" at the end is still easy to read
            m = re.fullmatch(r"(.*[^\s0-9&>])\s*(>>?)\s*([\w./~+-]+)\s*", command)
            segs = m and safety.read_command(m[1])
            target = segs and m
        for pattern, text in DANGER:
            if re.search(pattern, command, re.I | re.S):
                self.out.append(text)
                self.known, self.undoable = False, False
        if segs:
            pipe = False
            for words, op in segs:
                self.segment(words, pipe)
                pipe = op == "|"
            if target:
                self.touches(target[3])
                there = self.cwd and os.path.lexists(self.full(target[3]))
                self.final |= bool(there and target[2] == ">")
                self.out.append(f"Adds to the end of {target[3]}." if target[2] == ">>" else
                                f"Replaces everything in {target[3]}." if there else f"Writes the file {target[3]}.")
        else:
            self.known = False
        if not self.known:  # at least name what stands out in the part that isn't understood
            said = " ".join(self.out)
            self.out += [text for pattern, text, word in RAW if re.search(pattern, command) and not re.search(word, said)]
        out = list(dict.fromkeys(self.out))
        if root:
            out.insert(0, "It gets full control of your system for this.")
        if not self.known:
            out.append(UNSURE)
        elif out and self.undoable and not root:
            out.append("He can put this back if you ask him to undo it.")
        if self.final and not (self.known and self.undoable and not root):
            out.insert(len(out) - (not self.known), "This can't be undone.")
        return out


def explain(command, cwd, undo_root=None):
    """Short plain sentences about this command. It must never stop the question from being asked."""
    try:
        return Explain(command, cwd, undo_root).lines()
    except Exception:  # noqa: BLE001  whatever goes wrong here, the user still gets to see and judge the command
        return [UNSURE]
