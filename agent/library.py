#!/usr/bin/env python3
"""Tav's Linux library: official docs kept on this PC, searchable in milliseconds and without internet.
  library.py build            download the docs and build the index (about 25 MB down); run again to refresh
  library.py search WORDS...  try a search
Sources: CachyOS wiki, Bazzite docs, the community BC-250 docs, and the Arch Wiki (English) from Arch's arch-wiki-docs
package. The docs are downloaded, not shipped with this project; each keeps its own license."""
import contextlib
import html.parser
import io
import os
import re
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import urllib.request

HOME = os.environ.get("TAV250_LIBRARY") or os.path.expanduser("~/.local/share/tav250/library")
DB = os.path.join(HOME, "library.db")
REPOS = {  # source: (tarball, folder in it, web address of a page)
    "cachyos": ("https://codeload.github.com/CachyOS/wiki/tar.gz/HEAD", "src/content/docs/", "https://wiki.cachyos.org/"),
    "bazzite": ("https://codeload.github.com/ublue-os/docs.bazzite.gg/tar.gz/HEAD", "src/content/docs/", "https://docs.bazzite.gg/"),
    "bc250": ("https://codeload.github.com/elektricM/amd-bc250-docs/tar.gz/HEAD", "docs/", "https://elektricm.github.io/amd-bc250-docs/"),
}
ARCH_MIRROR = "https://geo.mirror.pkgbuild.com/extra/os/x86_64/"
NAMES = {"cachyos": "CachyOS wiki", "bazzite": "Bazzite docs", "bc250": "BC-250 community docs", "arch": "Arch Wiki"}
LANG = re.compile(r"^[a-z]{2}([-_][A-Za-z]{2,4})?/")
MACHINE = re.compile(r"(Acer|Apple|ASUS|Clevo|Dell|Framework Laptop|Fujitsu|Gigabyte|HP|Huawei|Laptop/|Lenovo|LG|Microsoft Surface|MSI|Razer|"
                     r"Samsung|Sony|System76|Toshiba|TUXEDO|Xiaomi)\b")
CHUNK = 2600
STOP = set("a an and any are as at be been but by can do does for from get had has have how i if in into is it its me my "
           "no not of on or our should so some that the their them then there these they this to use used using want was "
           "we what when where which who why will with without would you your command linux file run way best".split())


def get(url, limit=80_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": "tav250/0.1 (local agent)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"{url} is bigger than expected")
    return data


# ------------------------------------------------------------------ pages to sections
def md_sections(text, path):
    """(title, [(heading, body)]) from a Markdown/MDX page. Code blocks keep their # comment lines."""
    title = os.path.splitext(os.path.basename(path))[0].replace("_", " ").replace("-", " ")
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if m:
        t = re.search(r"^title:\s*(.+)$", m[1], re.M)
        title = t[1].strip().strip("\"'") if t else title
        text = text[m.end():]
    text = re.sub(r"<[A-Z]\w+\s[^<>`]*?/>", "", text)  # picture galleries and the like
    out, head, body, fence = [], title, [], None
    for ln in text.splitlines():
        s = ln.strip()
        f = re.match(r"(`{3,}|~{3,})", s)
        if f:
            fence = None if fence and s.startswith(fence) else fence or f[1]
        elif not fence:
            h = re.match(r"(#{1,5})\s+(.+)", ln)
            if h:
                out.append((head, "\n".join(body)))
                head, body = re.sub(r"\s*\{.*?\}\s*$", "", h[2]).strip(), []
                if len(h[1]) == 1:
                    title = head
                continue
            if re.match(r"(import|export) ", ln):
                continue
            ln = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", re.sub(r"!\[[^\]]*\]\([^)]*\)", "", ln))
            tab = re.match(r"\s*<\w+[^>]*\b(?:label|title)=[\"']([^\"']+)", ln)
            ln = f"[{tab[1]}]" if tab else re.sub(r"</?[A-Za-z][^>]*>", "", ln)
        body.append(ln)
    out.append((head, "\n".join(body)))
    return title, out


class Wiki(html.parser.HTMLParser):
    """Arch Wiki page to (heading, body) sections."""
    SKIP = {"script", "style", "nav", "footer"}
    BLOCK = {"p", "li", "tr", "div", "pre", "dt", "dd", "br"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.sections, self.buf, self.head = "", [], [], ""
        self.skip, self.in_h, self.h, self.in_title, self.on = 0, 0, [], False, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.in_title = True
        if a.get("id") == "mw-content-text" or "mw-parser-output" in (a.get("class") or ""):
            self.on = True
        if tag in self.SKIP:
            self.skip += 1
        if tag in ("h1", "h2", "h3", "h4"):
            self.flush()
            self.in_h, self.h = 1, []
        if tag in self.BLOCK:
            self.buf.append("\n" + ("- " if tag == "li" else ""))
        if tag == "code" or tag == "tt":
            self.buf.append("`")
        if tag == "td":
            self.buf.append(" | ")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag in ("h1", "h2", "h3", "h4"):
            self.in_h, self.head = 0, "".join(self.h).strip()
        if tag == "code" or tag == "tt":
            self.buf.append("`")

    def handle_data(self, d):
        if self.in_title:
            self.title += d
        elif self.in_h:
            self.h.append(d)
        elif self.on and not self.skip:
            self.buf.append(d)

    def flush(self):
        self.sections.append((self.head, "".join(self.buf)))
        self.buf = []


def chunks(body):
    body = re.sub(r"[ \t]+\n", "\n", re.sub(r"\n{3,}", "\n\n", body)).strip()
    while len(body) > CHUNK:
        cut = max(body.rfind("\n\n", 600, CHUNK), body.rfind("\n", CHUNK - 500, CHUNK))
        cut = cut if cut > 0 else CHUNK
        yield body[:cut].strip()
        body = body[cut:].strip()
    if len(re.sub(r"\W", "", body)) >= 25:
        yield body


def pages_md(source, blob):
    _, folder, web = REPOS[source]
    with tarfile.open(fileobj=io.BytesIO(blob)) as tar:  # read in memory, nothing is unpacked to disk
        for m in tar:
            rel = m.name.partition("/")[2]
            if not (m.isfile() and rel.startswith(folder) and rel.endswith((".md", ".mdx")) and m.size < 2_000_000):
                continue
            rel = rel[len(folder):]
            if LANG.match(rel) or re.search(r"(^|/)(policy|donation|changelogs|tags|404)", rel):
                continue
            title, secs = md_sections(tar.extractfile(m).read().decode("utf-8", "replace"), rel)
            slug = re.sub(r"(^|/)index$", "", os.path.splitext(rel)[0])
            yield title, web + (slug.lower() if source == "cachyos" else slug) + "/", secs


def arch_package():
    """The arch-wiki-docs package: through pacman's mirror list if there is one, else Arch's main mirror."""
    with contextlib.suppress(OSError, subprocess.SubprocessError, ValueError):
        url = subprocess.run(["pacman", "-Sp", "arch-wiki-docs"], capture_output=True, text=True, timeout=20).stdout.split()[-1:]
        if url and url[0].startswith("http"):
            return get(url[0])
        if url and url[0].startswith("file://"):
            with open(url[0][7:], "rb") as f:
                return f.read()
    names = re.findall(r'href="(arch-wiki-docs-\d[\w.-]*?-any\.pkg\.tar\.zst)"', get(ARCH_MIRROR).decode("utf-8", "replace"))
    return get(ARCH_MIRROR + sorted(names)[-1])


def pages_arch(blob):
    raw = subprocess.run(["zstd", "-dc"], input=blob, capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(raw)) as tar:
        for m in tar:
            if not (m.isfile() and "/html/en/" in m.name and m.name.endswith(".html")):
                continue
            name = m.name.split("/html/en/")[1][:-5]
            if re.match(r"(Talk|User|ArchWiki|Help|Template|Category|File|DeveloperWiki)[:_]", name):
                continue
            w = Wiki()
            w.feed(tar.extractfile(m).read().decode("utf-8", "replace"))
            w.flush()
            title = w.title.replace(" - ArchWiki", "").strip() or name.replace("_", " ")
            secs = [(h or title, b) for h, b in w.sections if h not in ("See also", "Contents", "Navigation menu")]
            yield title, "https://wiki.archlinux.org/title/" + name, secs


def build(say=print):
    os.makedirs(HOME, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=HOME, suffix=".tmp")
    os.close(fd)
    try:
        con = sqlite3.connect(tmp)
        con.execute("create virtual table doc using fts5(title, heading, body, source unindexed, url unindexed, "
                    "tokenize=\"porter unicode61 tokenchars '_'\")")
        got = 0
        for source in (*REPOS, "arch"):
            try:
                it = pages_arch(arch_package()) if source == "arch" else pages_md(source, get(REPOS[source][0]))
                n = 0
                for title, url, secs in it:
                    for head, body in secs:
                        for c in chunks(body):
                            con.execute("insert into doc values (?,?,?,?,?)", (title, head, c, source, url))
                            n += 1
                say(f"{NAMES[source]}: {n} sections")
                got += n > 0
            except Exception as e:
                say(f"{NAMES[source]}: skipped ({type(e).__name__}: {e})")
        if not got:
            raise RuntimeError("no docs could be downloaded, so the old library (if any) was kept")
        con.execute("insert into doc(doc) values ('optimize')")
        con.commit()
        con.close()
        os.replace(tmp, DB)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
    say(f"Library ready: {DB} ({os.path.getsize(DB) / 2**20:.0f} MiB)")


# ------------------------------------------------------------------ search
def ready():
    return os.path.exists(DB)


def search(query, source=None, n=5):
    """Best sections as dicts. Every distinct word counts; sections that match more of them rank first."""
    words = []
    for w in re.findall(r"[A-Za-z0-9_]+", query.lower()):
        if len(w) > 1 and w not in STOP and w not in words:
            words.append(w)
    named = [s for s in NAMES if s in words or (s == "bc250" and "bc" in words)]
    if source not in NAMES:
        source = None
    if source:
        words = [w for w in words if w not in NAMES] or words
    if not words:
        return []
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        sql = "select title, heading, body, source, url, bm25(doc, 6.0, 5.0, 1.0) from doc where doc match ?"
        args = [" OR ".join(f'"{w}"' for w in words[:14])]
        if source:
            sql += " and source = ?"
            args.append(source)
        rows = con.execute(sql + " order by 6 limit 80", args).fetchall()
    finally:
        con.close()
    stem = lambda w: re.sub(r"(ing|ed|es|s|e)$", "", w) if len(w) > 4 else w  # noqa: E731

    def rank(r):
        text = " ".join(r[:3]).lower()
        hit = sum(stem(w) in text for w in words) / len(words)
        name = [stem(w) for w in re.findall(r"[a-z0-9_]+", r[0].lower())]
        about = sum(any(stem(w) == t for w in words) for t in name) / max(1, len(name))  # is the page itself on the subject?
        machine = 0.6 if MACHINE.match(r[0]) and about < 0.5 else 1.0  # one laptop's page rarely answers a general question
        return r[5] * (0.4 + hit) * (1 + 0.6 * about) * machine * (1.5 if r[3] in named else 1.0)  # negative: lower is better
    out, per = [], {}
    for r in sorted(rows, key=rank):
        if per.get(r[4], 0) < 2:  # at most two sections of one page
            per[r[4]] = per.get(r[4], 0) + 1
            out.append(dict(zip(("title", "heading", "body", "source", "url"), r)))
        if len(out) == n:
            break
    return out


def show(hits):
    return "\n\n".join(f"[{i}] {NAMES[h['source']]}: {h['title']}" + (f" > {h['heading']}" if h["heading"] != h["title"] else "") +
                       f"\n{h['url']}\n{h['body']}" for i, h in enumerate(hits, 1))


if __name__ == "__main__":
    if sys.argv[1:2] == ["build"]:
        build()
    elif sys.argv[1:2] == ["search"] and len(sys.argv) > 2:
        print(show(search(" ".join(sys.argv[2:]))) or "nothing found")
    else:
        print(__doc__)
        sys.exit(2)
