"""The lock on the model server's door: a password that only this user's own programs can read, so other people logged in to the
same PC and websites can't use the model. It's made once and kept in ~/.config/tav250/server-key.
`door.py make` makes it if needed and prints where it is; `door.py mine PORT` fails if another user's program is on that port."""
import os
import secrets
import sys
import urllib.parse
import urllib.request

FILE = os.environ.get("TAV250_KEY_FILE") or os.path.expanduser("~/.config/tav250/server-key")
HERE_ONLY = ("127.0.0.1", "localhost", "::1")


def make():
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    if not key():
        new = f"{FILE}.{os.getpid()}"
        fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32) + "\n")
        try:
            if os.path.lexists(FILE) and not key():  # an empty or broken one
                os.unlink(FILE)
            os.link(new, FILE)  # two starts at once: the first one's password counts
        except FileExistsError:
            pass
        finally:
            os.unlink(new)
    os.chmod(FILE, 0o600)
    return FILE


def key():
    try:
        with open(FILE) as f:
            return f.read().strip()
    except OSError:
        return ""


def stranger(port):
    """Is a program of another user (not root) listening on this port? It could pose as the model and read along."""
    for name in ("tcp", "tcp6"):
        try:
            with open("/proc/net/" + name) as f:
                rows = [ln.split() for ln in f][1:]
        except OSError:
            continue
        if any(r[3] == "0A" and int(r[1].rsplit(":", 1)[1], 16) == port and int(r[7]) not in (0, os.getuid()) for r in rows):
            return True
    return False


def call(url, data=None, timeout=5):
    """Open an address of the model server. The password only goes to a server on this PC."""
    at, headers = urllib.parse.urlsplit(url), {}
    if at.hostname in HERE_ONLY:
        if stranger(at.port or 80):
            raise ConnectionError(f"another user's program is on port {at.port}, where the model server should be")
        if key():
            headers["Authorization"] = "Bearer " + key()
    if data is not None:
        headers["Content-Type"] = "application/json"
    return urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=timeout)


if __name__ == "__main__":
    if sys.argv[1:] == ["make"]:
        print(make())
    elif sys.argv[1:2] == ["mine"] and len(sys.argv) == 3:
        sys.exit(1 if stranger(int(sys.argv[2])) else 0)
    else:
        sys.exit(__doc__)
