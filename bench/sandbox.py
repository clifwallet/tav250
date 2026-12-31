"""Throwaway workspace for agent tasks and code tests.

Model-written code runs under bubblewrap when it is installed: the system is read-only, the
home directory and /tmp are empty, only the workspace is writable, and there is no network.
Without bubblewrap it falls back to unshare -rn (no network only) and says so. Either way
there is a CPU-time, memory and file-size limit and a timeout. Paths given to the file tools
are confined to the workspace.
"""
import os
import shutil
import subprocess
import sys
import tempfile

try:
    import resource
except ImportError:  # not Linux
    resource = None


def _netless_prefix():
    if sys.platform.startswith("linux") and shutil.which("unshare"):
        try:
            subprocess.run(["unshare", "-rn", "true"], check=True, capture_output=True, timeout=5)
            return ["unshare", "-rn"]
        except Exception:
            pass
    return []


NETLESS = _netless_prefix()


def _bwrap_ok():
    if not (sys.platform.startswith("linux") and shutil.which("bwrap")):
        return False
    try:
        subprocess.run(["bwrap", "--ro-bind", "/", "/", "--unshare-net", "true"], check=True,
                       capture_output=True, timeout=5)
        return True
    except Exception:
        return False


BWRAP = _bwrap_ok()
if not BWRAP:
    print("sandbox: bubblewrap not available; model code can read and write your files (network is still off)",
          file=sys.stderr)


def _jail(root):
    """bwrap prefix: read-only system, empty home and /tmp, writable workspace, no network."""
    home = os.path.expanduser("~")
    return ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
            "--tmpfs", "/tmp", "--tmpfs", home, "--tmpfs", "/run",
            "--bind", root, root, "--chdir", root,
            "--unshare-net", "--unshare-pid", "--unshare-ipc", "--new-session", "--die-with-parent",
            "--setenv", "HOME", root]


def _limits():  # 2 GiB could push the model out of memory
    resource.setrlimit(resource.RLIMIT_AS, (768 << 20, 768 << 20))
    resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
    resource.setrlimit(resource.RLIMIT_FSIZE, (50 << 20, 50 << 20))


def _trunc(text, limit=6000):
    return text if len(text) <= limit else text[:limit] + f"\n... [{len(text) - limit} more characters cut]"


class Sandbox:
    def __init__(self, files=None):
        self.root = os.path.realpath(tempfile.mkdtemp(prefix="bc250bench-"))
        for path, content in (files or {}).items():
            self.write(path, content)

    def resolve(self, path):
        full = os.path.realpath(os.path.join(self.root, path or "."))
        if full != self.root and not full.startswith(self.root + os.sep):
            raise ValueError("path is outside the workspace")
        return full

    def read(self, path):
        with open(self.resolve(path), encoding="utf-8") as f:
            return f.read()

    def write(self, path, content):
        full = self.resolve(path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(content)

    def listdir(self, path="."):
        full = self.resolve(path)
        out = []
        for name in sorted(os.listdir(full)):
            if name.startswith("_bench") or name == "__pycache__":
                continue
            out.append(name + ("/" if os.path.isdir(os.path.join(full, name)) else ""))
        return out

    def python(self, code=None, script=None, timeout=30):
        """Run code (or an existing script) in the workspace. Returns (exit_code, stdout, stderr)."""
        if code is not None:
            script = "_bench_run.py"
            self.write(script, code)
        cmd = (_jail(self.root) if BWRAP else NETLESS) + [sys.executable, "-E", "-s", script]
        try:
            r = subprocess.run(cmd, cwd=self.root, capture_output=True, text=True, timeout=timeout,
                               preexec_fn=_limits if resource else None)
            return r.returncode, r.stdout, r.stderr
        except subprocess.TimeoutExpired:
            return 124, "", f"timed out after {timeout}s"

    def handle(self, name, args):
        """Execute one agent tool call and return the text the model sees."""
        try:
            if name == "list_files":
                return "\n".join(self.listdir(args.get("path") or ".")) or "(empty directory)"
            if name == "read_file":
                return _trunc(self.read(args["path"]), 20000)
            if name == "write_file":
                self.write(args["path"], args["content"])
                return f"wrote {len(args['content'])} characters to {args['path']}"
            if name == "run_python":
                rc, out, err = self.python(args["code"])
                return _trunc(f"exit code {rc}\n--- stdout ---\n{out}\n--- stderr ---\n{err}")
            return f"error: unknown tool {name!r}"
        except KeyError as e:
            return f"error: missing argument {e}"
        except Exception as e:  # report to the model, like a real harness would
            return f"error: {e}"

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)
