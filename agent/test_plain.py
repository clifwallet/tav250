"""Offline checks for plain.py. Run: python3 agent/test_plain.py"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plain  # noqa: E402

fails = 0
d = tempfile.mkdtemp(prefix="plaintest-", dir=os.path.expanduser("~"))
os.makedirs(d + "/pics/old")
for n, text in (("a.txt", "x" * 1500), ("b.txt", "y"), ("pics/1.png", "1"), ("pics/old/2.png", "2")):
    with open(os.path.join(d, n), "w") as f:
        f.write(text)


def check(name, cmd, want=(), never=(), root=d):
    global fails
    got = plain.explain(cmd, d, root)
    text = " ".join(got)
    ok = all(w in text for w in want) and not any(n in text for n in never)
    fails += not ok
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"\n       {got}"))


UNSURE, UNDO, GONE = plain.UNSURE, "undo it", "can't be undone"
check("rm: count, size, undo", "rm a.txt b.txt", ["Deletes 2 files", "KB", UNDO], [GONE, UNSURE])
check("rm *: what it really hits", "rm *.txt", ["Deletes 2 files", "a.txt, b.txt"])
check("rm '*' in quotes is one name", "rm '*.txt'", ["isn't there"], ["2 files"])
check("rm -rf folder: files inside", "rm -rf pics", ["everything in it", "2 files"])
check("rm -rf without a copy", "rm -rf pics", [GONE], [UNDO], root=None)
check("rm outside the folder", "rm -rf ../plaintest-x", [GONE], [UNDO])
check("rm through .. ", "rm -rf pics/../../other", [GONE], [UNDO])
check("rm, unknown option", "rm --no-preserve-root -rf pics", [UNSURE, "Deletes", GONE], [UNDO])
check("sudo rm", "sudo rm a.txt", ["full control", "Deletes 1 file", GONE], [UNDO])
check("cd first", "cd pics && rm 1.png", ["Deletes 1 file", "1.png", UNDO])
check("cd somewhere unknown", "cd nowhere && rm 1.png", ["Deletes", GONE], [UNDO, "isn't there"])
check("mv: rename", "mv a.txt c.txt", ["Renames a.txt to c.txt", UNDO], ["Replaces"])
check("mv: replaces a file", "mv a.txt b.txt", ["Replaces", "b.txt"])
check("cp: into a folder", "cp a.txt pics", ["into the folder", UNDO])
check("cp: outside", "cp a.txt /tmp/zz-none", ["Copies"], [UNDO])
check("mkdir", "mkdir -p new/one", ["Makes the folder", UNDO])
check("trash", "gio trash a.txt", ["trash"], [GONE])
check("install", "sudo pacman -S --needed htop", ["full control", "Installs htop"], [UNSURE])
check("partial update", "sudo pacman -Sy htop", ["mixes new and old"])
check("full update", "sudo pacman -Syu", ["Updates all"], [UNSURE])
check("remove", "sudo pacman -Rns htop", ["Removes htop"])
check("AUR", "yay -S thing", ["AUR", "Installs thing"])
check("pacman, odd option", "sudo pacman -S --overwrite '*' htop", [UNSURE])
check("ujust update", "ujust update", ["Updates Bazzite"], [UNSURE])
check("rpm-ostree", "rpm-ostree install htop", ["Adds htop", "restart"], [UNSURE])
check("service", "systemctl --user restart pipewire", ["Stops the background service pipewire and starts it again"], [UNSURE])
check("reboot", "systemctl reboot", ["Restarts this PC"])
check("kill", "pkill -9 firefox", ["firefox", "by force"], [UNSURE])
check("download", "curl -O https://example.com/x", ["Downloads from example.com"])
check("sends data", "curl -d @a.txt https://example.com", ["Can send data to example.com", UNSURE])
check("curl into bash", "curl -s https://example.com/i.sh | bash", ["without you seeing it", UNSURE])
check("bash <(curl)", "bash <(curl -s https://example.com/i.sh)", ["without you seeing it", UNSURE])
check("bash -c curl", 'bash -c "$(curl -fsSL https://example.com/i.sh)"', ["without you seeing it", UNSURE])
check("dd", "sudo dd if=x.iso of=/dev/sda bs=4M", ["wipe a whole disk", "full control", UNSURE])
check("mkfs", "sudo mkfs.ext4 /dev/sda1", ["wipe a whole disk"])
check("board tools", "sudo ./bc250memcfg UMA_SIZE 512", ["board itself"])
check("a script", "./setup.sh", ["Runs the program ./setup.sh", "depends on what's in it"], [UNDO])
check("python -c", "python3 -c 'print(1)'", [UNSURE], [UNDO])
check("writes a new file", "echo hi > new.txt", ["Writes the file new.txt", UNDO])
check("replaces a file", "echo hi > a.txt", ["Replaces everything in a.txt"])
check("adds to a file", "echo hi >> a.txt", ["Adds to the end"])
check("> in quotes", "echo 'x > a.txt' | ./go", [], ["Replaces everything"])
check("can't be read: says so", "for f in *; do rm $f; done", ["Deletes files", UNSURE], [UNDO])
check("$(...)", "echo $(rm a.txt)", ["Deletes files", UNSURE], [UNDO])
check("unknown program", "frobnicate --all", [UNSURE], [UNDO])
check("a known part doesn't hide an unknown one", "mkdir x && frobnicate", ["Makes the folder", UNSURE], [UNDO])
check("one safe part doesn't hide a delete", "echo 'only looks' && rm -rf pics", ["Deletes the folder"])
check("two lines", "echo hi\nrm -rf pics", ["Deletes files", UNSURE], [UNDO])
check("a comment can't speak for him", "rm a.txt # He only looks at it", ["Deletes 1 file"], ["only looks"])
check("private file", "cat ~/.ssh/id_ed25519", ["Reads private files"])
check("kernel arguments", "sudo rpm-ostree kargs --append=x", [UNSURE])
check("find -delete", "find . -name '*.txt' -delete", ["Deletes files", UNSURE], [UNDO])
check("find -exec", "find . -exec rm {} +", ["Deletes files", UNSURE], [UNDO])
check("rm reached through xargs", "ls | xargs rm", ["Deletes files", UNSURE], [UNDO])
os.symlink("/etc", d + "/link")
check("through a link out of the folder", "rm link/hostname", [], [UNDO])
check("force push", "git push --force", ["Uploads", UNSURE])
left = sorted(os.listdir(d))
ok = left == ["a.txt", "b.txt", "link", "pics"] and len(os.listdir(d + "/pics")) == 2
fails += not ok
print(("ok   " if ok else "FAIL ") + "it only looked: nothing was changed")
shutil.rmtree(d)
print("plain: all ok" if not fails else f"plain: {fails} FAILED")
sys.exit(bool(fails))
