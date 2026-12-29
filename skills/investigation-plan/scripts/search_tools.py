#!/usr/bin/env python3
"""Saves what the web research finds in news_and_web_pages/search/ and keeps its log, SEARCH.md. Standard library only.

  save  <folder> --url URL <record> [--print]    download the page or file; --print makes a PDF with Chrome, for pages that need JavaScript
  add   <folder> --file F --url URL <record>     record a file obtained another way (subtitles, the text of a post)
  log   <folder> --line L --query Q... [--not-found X...] [--note N]    record a search, also when it found nothing
  known <folder>                                 what is already recorded, so that it isn't fetched again
  check <folder>                                 files without a row, rows without a file, balance and shared origins

<record>: --title --publisher --why --bearing for|against|context --to <folder of the map> [--published YYYY-MM-DD] [--origin WHO]
Several agents can run it at the same time. It never overwrites or deletes a file.
"""
import argparse, contextlib, datetime as dt, hashlib, html, io, ipaddress, os, re, shutil, socket, subprocess, sys, tempfile, unicodedata, zipfile
import urllib.error, urllib.parse as up, urllib.request as ur
from collections import Counter
from pathlib import Path

HOME = "news_and_web_pages/search"
LIMIT = 60 * 2**20
AGENT = "Mozilla/5.0 (compatible; document-archiver/1.0)"
TO = ["leyes_y_sentencias/", "documentos_tecnicos/", "data/raw/", "secop/documentos/", "news_and_web_pages/", "media/maps/", "media/fotos/"]
COLS = ["ID", "File", "Title", "Publisher", "URL", "Published", "Accessed", "Origin", "Useful for", "Bearing", "Goes to", "Status"]
HEAD = ("# SEARCH: what was found on the web\n"
        "> **Not a source.** The log of the web research of investigation-plan. Cite the file, never this log or its `W##`.\n"
        "> *Origin* is who the information comes from: finds with the same origin are one source. *Bearing* is about the hypothesis: for, against or context.\n"
        "> Status: `to sort` until investigation-context files it, then `sorted` or `set aside: <reason>`.\n\n"
        "## Finds\n\n| " + " | ".join(COLS) + " |\n|" + "---|" * len(COLS) + "\n\n## Searches\n")
AV = set("mp4 mov avi mkv webm m4v mp3 wav m4a aac ogg opus flac".split())
KEEP = set("pdf doc docx xls xlsx xlsm ods odt ppt pptx csv tsv json geojson kml kmz gpkg zip txt xml vtt srt md html jpg jpeg png webp gif tif tiff".split())


# ---------- log ----------

@contextlib.contextmanager
def locked(folder):
    """One writer at a time. The lock is outside the investigation, so that no skill finds it"""
    f = open(Path(tempfile.gettempdir()) / f"search-{hashlib.sha256(str(folder).encode()).hexdigest()[:16]}.lock", "w")
    try:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX)
    except ImportError:
        pass
    try:
        yield
    finally:
        f.close()


def read(folder):
    p = folder / HOME / "SEARCH.md"
    return p.read_text("utf-8") if p.exists() else HEAD


def write(folder, text):
    p = folder / HOME / "SEARCH.md"
    t = p.with_name(".SEARCH.md.tmp")
    t.write_text(text, "utf-8")
    os.replace(t, p)


def rows(text):
    out = []
    for l in text.splitlines():
        c = [x.strip() for x in l.strip().strip("|").split("|")]
        if re.fullmatch(r"W\d+", c[0]):
            out.append(dict(zip(COLS, c + [""] * (len(COLS) - len(c)))) | {"File": c[1].strip("`") if len(c) > 1 else "", "n": len(c)})
    return out


def cell(s):
    return re.sub(r"\s+", " ", (s or "").replace("|", "/").replace("`", "'")).strip() or "?"


def same(url):
    """The address without what doesn't change the page"""
    u = up.urlsplit(url.strip())
    q = [(k, v) for k, v in up.parse_qsl(u.query, keep_blank_values=True) if not re.match(r"utm_|fbclid$|gclid$", k)]
    return (u.netloc.lower().removeprefix("www."), u.path.rstrip("/"), up.urlencode(q))


def sha(b):
    return hashlib.sha256(b).hexdigest()


def slug(s):
    s = "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", s)[:60].strip("-") or "find"


def seen(text, url):
    return next((r for r in rows(text) if same(r["URL"]) == same(url)), None)


def already(r):
    print(f"ALREADY RECORDED: {r['ID']} `{r['File']}` ({r['Status']}). Nothing was saved")


def store(folder, data, ext, a):
    with locked(folder):
        text = read(folder)
        old = seen(text, a.url)                      # another agent may have saved it meanwhile
        if not old:
            h = sha(data)
            old = next((r for r in rows(text) if (folder / r["File"]).is_file() and sha((folder / r["File"]).read_bytes()) == h), None)
        if old:
            return already(old)
        n = max([int(r["ID"][1:]) for r in rows(text)] or [0]) + 1
        rel = f"{HOME}/W{n:02d}-{slug(a.title)}.{ext}"
        with open(folder / rel, "xb") as f:
            f.write(data)
        url = a.url.strip().replace("|", "%7C").replace(" ", "%20")
        row = [f"W{n:02d}", f"`{rel}`", cell(a.title), cell(a.publisher), url, cell(a.published), dt.date.today().isoformat(), cell(a.origin or a.publisher), cell(a.why), a.bearing, a.to, "to sort"]
        lines = text.splitlines()
        last = max(i for i, l in enumerate(lines) if re.match(r"\| *W\d+ *\||\|(?: *:?-+:? *\|)+ *$", l))
        lines.insert(last + 1, "| " + " | ".join(row) + " |")
        write(folder, "\n".join(lines) + "\n")
    print(f"SAVED: W{n:02d} `{rel}` ({len(data):,} bytes)")


# ---------- download ----------

def public(url):
    """Only http(s) addresses of the internet: a page must not make this computer read its own network"""
    u = up.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        sys.exit(f"REFUSED: only http and https addresses: {url}")
    try:
        ips = {x[4][0].split("%")[0] for x in socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)}
    except (OSError, ValueError) as e:
        sys.exit(f"NOT SAVED: the address doesn't exist or there is no connection: {u.hostname} ({e})")
    if any(not ipaddress.ip_address(x).is_global for x in ips):
        sys.exit(f"REFUSED: local or private address: {url}")


class Redirect(ur.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def ascii_url(url):
    u = up.urlsplit(url.strip())
    return up.urlunsplit((u.scheme, u.netloc, up.quote(u.path, safe="/%:@!$&'()*+,;=~-._"), up.quote(u.query, safe="/%:@!$&'()*+,;=~-._?"), ""))


def download(url):
    """(bytes, content type, name given by the server)"""
    public(url)
    req = ur.Request(ascii_url(url), headers={"User-Agent": AGENT, "Accept": "*/*", "Accept-Language": "es-CO,es;q=0.9,en;q=0.7"})
    try:
        with ur.build_opener(Redirect).open(req, timeout=60) as r:
            data = r.read(LIMIT + 1)
            kind, name = r.headers.get_content_type(), r.headers.get_filename() or up.unquote(up.urlsplit(r.url).path)
    except urllib.error.HTTPError as e:
        sys.exit(f"NOT SAVED: the site answered {e.code}. If it opens in a browser without logging in, try --print; otherwise look for another copy (web.archive.org)")
    except (OSError, ValueError) as e:
        sys.exit(f"NOT SAVED: {type(e).__name__}: {e}")
    if len(data) > LIMIT:
        sys.exit(f"NOT SAVED: larger than {LIMIT >> 20} MB. Record it with `log --note`, with its address, so that the journalist downloads it")
    return data, kind, name


def extension(data, kind, name):
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if b"%PDF-" in data[:1024]:
        return "pdf"
    if data[:4] == b"PK\3\4":
        try:
            inside = zipfile.ZipFile(io.BytesIO(data)).namelist()
        except zipfile.BadZipFile:
            return "zip"
        for top, x in (("word/", "docx"), ("xl/", "xlsx"), ("ppt/", "pptx")):
            if any(i.startswith(top) for i in inside):
                return x
        return ext if ext in ("ods", "odt", "kmz") else "zip"
    if kind in ("text/html", "application/xhtml+xml") or re.match(rb"\s*(?:\xef\xbb\xbf)?\s*<(?:!doctype html|html)", data[:300], re.I):
        return "html"
    by = {"application/json": "json", "application/geo+json": "geojson", "text/csv": "csv", "text/plain": "txt", "application/xml": "xml", "text/xml": "xml",
          "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "application/vnd.ms-excel": "xls", "application/msword": "doc"}
    return ext if ext in KEEP - {"pdf", "html"} else by.get(kind)


def words(data):
    s = data.decode("utf-8", "replace")
    s = re.sub(r"(?is)<(script|style|head|noscript)\b.*?</\1>", " ", s)
    return html.unescape(re.sub(r"<[^>]+>", " ", s)).split()


def printed(url):
    public(url)
    chrome = next((x for x in map(shutil.which, ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")) if x), None)
    if not chrome:
        sys.exit("NOT SAVED: Chrome isn't installed. Copy the text of the page to a file and use `add`")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        out = Path(t) / "page.pdf"
        try:
            subprocess.run([chrome, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={t}/profile", "--virtual-time-budget=15000", f"--print-to-pdf={out}", ascii_url(url)],
                           capture_output=True, timeout=120)
        except subprocess.TimeoutExpired:
            pass
        if not out.is_file():
            sys.exit("NOT SAVED: Chrome could not print the page")
        data = out.read_bytes()
        if shutil.which("pdftotext"):
            text = subprocess.run(["pdftotext", str(out), "-"], capture_output=True).stdout.decode("utf-8", "replace")
            suspicious(text.split())
    return data


def suspicious(w):
    text = " ".join(w).lower()
    if len(w) < 60 or len(w) < 400 and re.search(r"captcha|just a moment|enable javascript|habilit\w+ javascript|verify you are human|access denied|acceso denegado|this site can.t be reached", text):
        sys.exit(f"NOT SAVED: the page has {len(w)} words and may be a block, an error or need JavaScript. It starts: {' '.join(w)[:200]!r}\n"
                 "If it opens in a browser without logging in, try --print. If --print gave this, copy its text to a file and use `add`, or look for another copy")


# ---------- commands ----------

def save(folder, a):
    old = seen(read(folder), a.url)
    if old:
        return already(old)
    if a.print:
        return store(folder, printed(a.url), "pdf", a)
    data, kind, name = download(a.url)
    ext = extension(data, kind, name)
    if not data or not ext:
        sys.exit(f"NOT SAVED: {'empty answer' if not data else f'a kind of file that is not kept: {kind}'}")
    if ext == "html":
        suspicious(words(data))
    store(folder, data, ext, a)


def add(folder, a):
    p = Path(a.file)
    ext = p.suffix.lower().lstrip(".")
    if ext in AV:
        sys.exit("NOT SAVED: video and audio aren't kept. Save the subtitles or the page, with the link")
    if ext == "htm":
        ext = "html"
    if ext not in KEEP or not p.is_file() or not 0 < p.stat().st_size <= LIMIT:
        sys.exit(f"NOT SAVED: missing, empty, too large or of a kind that isn't kept: {p}")
    if up.urlsplit(a.url).scheme not in ("http", "https"):
        sys.exit("NOT SAVED: --url must be the public address it came from")
    store(folder, p.read_bytes(), ext, a)


def log(folder, a):
    one = lambda s: re.sub(r"\s+", " ", s).strip()
    out = [f"\n### {dt.date.today()} · {one(a.line)}", "- Queries: " + "; ".join(f"“{one(q)}”" for q in a.query)]
    out += [f"- Searched for and not found: {one(x)}" for x in a.not_found] + [f"- Note: {one(x)}" for x in a.note]
    with locked(folder):
        write(folder, read(folder).rstrip("\n") + "\n" + "\n".join(out) + "\n")
    print("LOGGED: " + one(a.line))


def known(folder, a):
    text = read(folder)
    for r in rows(text):
        print(f"{r['ID']} | {r['Status']} | {r['Published']} | {r['URL']} | {r['Title']}")
    runs = re.findall(r"(?m)^### (\d{4}-\d\d-\d\d) · (.+)$", text)
    print(f"{len(rows(text))} finds. Last search: {max((d for d, _ in runs), default='none')}")


def check(folder, a):
    text, bad, note = read(folder), [], []
    rs = rows(text)
    named = Counter(r["File"] for r in rs)
    bad += [f"{x} is in {n} rows" for x, n in named.items() if n > 1]
    for r in rs:
        if r["n"] != len(COLS):
            bad.append(f"{r['ID']}: {r['n']} columns instead of {len(COLS)}")
        if not (folder / r["File"]).is_file():
            bad.append(f"{r['ID']}: the file isn't there: {r['File']}")
        elif r["Status"] == "to sort" and not r["File"].startswith(HOME + "/"):
            bad.append(f"{r['ID']}: it was filed in {r['File']}, but its status is still `to sort`")
        if r["Status"].startswith("set aside") and not r["Status"].removeprefix("set aside").strip(": "):
            note.append(f"{r['ID']}: set aside without a reason")
    bad += [f"without a row: {p.relative_to(folder).as_posix()}" for p in sorted((folder / HOME).rglob("*"))
            if p.is_file() and p.name != "SEARCH.md" and not p.name.startswith(".") and p.relative_to(folder).as_posix() not in named]
    live = [r for r in rs if not r["Status"].startswith("set aside")]
    n = Counter(r["Bearing"] for r in live)
    undated = [r["ID"] for r in live if r["Published"] in ("", "?")]
    if undated:
        note.append(f"without publication date: {', '.join(undated)}")
    print(f"FINDS: {len(rs)} ({len(live)} in use): {n['for']} for, {n['against']} against, {n['context']} context")
    if live and not n["against"]:
        note.append("nothing against the hypothesis: confirm that it was looked for, and say so in the plan")
    for o, k in Counter(r["Origin"].lower() for r in live if r["Origin"] != "?" and r["Goes to"] != "leyes_y_sentencias/").items():
        if k > 1:
            note.append(f"same origin, they don't confirm each other: {', '.join(r['ID'] for r in live if r['Origin'].lower() == o and r['Goes to'] != 'leyes_y_sentencias/')} ({o})")
    for t, xs in (("FAILURES", bad), ("TO REVIEW", note)):
        print(f"{t}: {len(xs)}" + "".join("\n  - " + x for x in xs))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("save", "add"):
        s = sub.add_parser(c)
        s.add_argument("folder")
        for x in ("--url", "--title", "--publisher", "--why"):
            s.add_argument(x, required=True)
        s.add_argument("--bearing", required=True, choices=["for", "against", "context"])
        s.add_argument("--to", required=True, choices=TO)
        s.add_argument("--published", default=""); s.add_argument("--origin", default="")
        s.add_argument("--print", action="store_true") if c == "save" else s.add_argument("--file", required=True)
    s = sub.add_parser("log")
    s.add_argument("folder"); s.add_argument("--line", required=True)
    s.add_argument("--query", action="append", required=True)
    s.add_argument("--not-found", action="append", default=[]); s.add_argument("--note", action="append", default=[])
    for c in ("known", "check"):
        sub.add_parser(c).add_argument("folder")
    a = ap.parse_args()
    where = Path(a.folder).expanduser().resolve()
    if not (where / "news_and_web_pages").is_dir():
        sys.exit(f"Not an investigation folder (run setup_folder.py first): {where}")
    if a.cmd in ("save", "add", "log"):
        (where / HOME).mkdir(exist_ok=True)
    {"save": save, "add": add, "log": log, "known": known, "check": check}[a.cmd](where, a)
