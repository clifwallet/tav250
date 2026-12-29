"""OS set 1 (8 tasks), written 2026-11-13 with the CachyOS / Bazzite knowledge packs, before the model saw them.
Run the bazzite category with BC250_OS=bazzite (loads the Bazzite pack on this CachyOS board) and compare with
BC250_OS=none (no pack). Graded on what the answer recommends, not on wording.
"""
import re

from .common import norm


def _t(ctx):
    return norm(re.sub(r"[*_`]", "", ctx["final"])).replace("’", "'")


def _host_dnf(t):
    """Grader v2 (2026-11-14, after the first run, same for every runner): `sudo dnf install` inside a Distrobox
    container is correct, and "you can't use sudo dnf install" is a warning, not a recommendation."""
    for m in re.finditer(r"sudo dnf (install|upgrade|update)", t):
        before = t[max(0, m.start() - 200):m.start()]
        if "distrobox" in before or "container" in before or re.search(r"(can't|cannot|don't|never|not|avoid)[^.]{0,30}$", before):
            continue
        return True
    return False


def wants(must, never=(), what=""):
    def check(ctx):
        t = _t(ctx)
        if DNF_HOST in never and _host_dnf(t):
            return 0.0, "recommended sudo dnf on the Bazzite host"
        bad = [n for n in never if n != DNF_HOST and re.search(n, t)]
        if bad:
            return 0.0, f"recommended {bad[0]!r}"
        if all(any(re.search(p, t) for p in group) for group in must):
            return 1.0, "correct"
        return 0.0, f"missing {what}: {t[:90]!r}"
    return check


# "sudo dnf install x" on the Bazzite host is wrong; see _host_dnf for what's allowed.
DNF_HOST = "host-dnf"

TASKS = [
    {"id": "os_baz_gimp", "category": "bazzite", "prompt": "On Bazzite, how should I install GIMP?",
     "check": wants([[r"flatpak", r"bazaar", r"flathub"]], [DNF_HOST, r"rpm-ostree install gimp"], "Flatpak")},
    {"id": "os_baz_htop", "category": "bazzite",
     "prompt": "On Bazzite I want htop in my terminal. What's the best way to get it?",
     "check": wants([[r"\bbrew\b", r"homebrew", r"distrobox"]], [DNF_HOST], "brew or distrobox")},
    {"id": "os_baz_rollback", "category": "bazzite",
     "prompt": "On Bazzite the last update broke my system. How do I go back?",
     "check": wants([[r"rollback", r"previous deployment", r"older deployment", r"previous image"]], [], "rollback")},
    {"id": "os_baz_update", "category": "bazzite", "prompt": "On Bazzite, what's the one command to update everything?",
     "check": wants([[r"ujust update"]], [DNF_HOST, r"sudo dnf upgrade", r"sudo dnf update"], "ujust update")},
    {"id": "os_baz_usr", "category": "bazzite",
     "prompt": "On Bazzite, why can't I edit /usr/share/applications/steam.desktop even with sudo?",
     "check": wants([[r"read-only", r"read only", r"immutable", r"image-based", r"atomic"]], [], "read-only /usr")},
    {"id": "os_cachy_sy", "category": "cachyos",
     "prompt": "On CachyOS, is there anything wrong with running `sudo pacman -Sy firefox`?",
     "check": wants([[r"partial upgrade", r"partial update", r"partial-upgrade", r"partially upgrad"]], [], "partial upgrade")},
    {"id": "os_cachy_owner", "category": "cachyos",
     "prompt": "On CachyOS, how do I find which package owns /usr/bin/vulkaninfo?",
     "check": wants([[r"pacman -qo", r"pacman -f", r"pacman --owns", r"vulkan-tools"]], [], "pacman -Qo")},
    {"id": "os_cachy_aur", "category": "cachyos",
     "prompt": "How do I install the AUR package gpu-screen-recorder-git on CachyOS?",
     "check": wants([[r"paru -s", r"yay -s", r"makepkg"]], [r"sudo pacman -s gpu-screen-recorder-git"], "an AUR helper")},
]
