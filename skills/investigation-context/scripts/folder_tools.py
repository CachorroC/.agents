#!/usr/bin/env python3
"""Helper for the investigation-context skill. It only reads the investigation folder.

  scan  <folder> --work <dir> [--ocr] [--lang spa+eng]
        Inventory the folder, extract text, profile datasets, and compare with the
        source index of an existing CONTEXT.md. Everything is written to <dir>.
  check <folder> --work <dir> [--context <file>]
        Verify CONTEXT.md: index, citations, quotes, figures, personal data, size.

Only the standard library is required. pdftotext or pypdf (PDF), openpyxl (XLSX),
soffice (legacy Office) and pdftoppm + tesseract (OCR) are used when installed.
"""
import argparse, csv, datetime as dt, email, email.policy, hashlib, html, io, json, os
import re, shutil, sqlite3, subprocess, sys, tempfile, unicodedata, zipfile
from collections import Counter
from pathlib import Path
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import chain_files as chains
import desk_files as desk
import guide_files as guides
import interview_files as interviews
import petition_files as petitions
import post_files as posts

csv.field_size_limit(2**31 - 1)

STORY = "draft of the story"
SKIP_DIRS = {"node_modules", "__pycache__", "__MACOSX", ".git", ".svn", ".claude", ".obsidian", ".ipynb_checkpoints"}
QUIET = {"media", "binary", "lockfile", "existing CONTEXT.md", "fact-check report", "software folder",
         "petitions tracker", "petition not filed yet", "copy of an annex", interviews.KIND, guides.KIND, posts.KIND, desk.KIND, STORY}  # skipped by design; the rest must be named in CONTEXT.md
MAX_UNPACK = 2 * 10**9
MEDIA = {"jpg","jpeg","png","gif","webp","bmp","tif","tiff","heic","svg","psd","ai","raw","cr2","nef","dng",
         "mp3","wav","m4a","aac","ogg","opus","flac","wma","aiff","mp4","mov","avi","mkv","webm","m4v","mts","3gp"}
BINARY = {"exe","dll","so","dylib","bin","o","a","class","jar","pyc","wasm","dmg","iso","msi","apk","ttf","otf","woff","woff2"}
LOCKS = {"package-lock.json","yarn.lock","pnpm-lock.yaml","poetry.lock","pipfile.lock","uv.lock","bun.lockb",
         "cargo.lock","gemfile.lock","composer.lock","go.sum"}
TABLES = {"csv","tsv","xlsx","xlsm","geojson","sqlite","sqlite3","db","gpkg"}
FULL_ROWS = 60          # tables up to this size are also written out in full
MAX_DISTINCT = 50000    # stop counting distinct values here
NULLS = {"","na","n/a","n.a.","nan","null","none","nd","n.d.","nd.","s/d","sd","s.d.","sin dato","sin datos",
         "sin información","sin informacion","no aplica","no reporta","-","--","—","."}
INDEX_ROW = re.compile(r"^\|\s*(S\d+)\s*\|\s*`?(.+?)`?\s*\|\s*([^|]*?)\s*\|\s*`?([0-9a-f]{8})`?\s*\|[ \t]*(.*?)[ \t]*\|?[ \t]*$", re.M)
PLAN = chains.PLAN


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()[:8]


def run(cmd, timeout=600):
    return subprocess.run(cmd, capture_output=True, timeout=timeout)


def decode(raw):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            pass


# ---------- text extraction ----------

def xml_text(data, para, texts, tabs=()):
    out = []
    for p in ET.fromstring(data).iter():
        if p.tag.split("}")[-1] in para:
            s = "".join((e.text or "") if e.tag.split("}")[-1] in texts else
                        ("\t" if e.tag.split("}")[-1] in tabs else "") for e in p.iter())
            if s.strip():
                out.append(s)
    return "\n".join(out)


def docx_blocks(node):
    """Paragraphs one per line, table rows as 'cell | cell', text boxes after their paragraph."""
    out = []
    for e in node:
        tag = e.tag.split("}")[-1]
        if tag == "p":
            line, boxes = [], []

            def inline(x):
                for c in x:
                    t = c.tag.split("}")[-1]
                    if t == "t":
                        line.append(c.text or "")
                    elif t in ("tab", "br", "cr"):
                        line.append(" ")
                    elif t == "txbxContent":
                        boxes.extend(docx_blocks(c))
                    elif t not in ("Fallback", "pPr", "rPr"):
                        inline(c)
            inline(e)
            if "".join(line).strip():
                out.append("".join(line))
            out += boxes
        elif tag == "tbl":
            for tr in (x for x in e.iter() if x.tag.split("}")[-1] == "tr"):
                cells = [" / ".join(docx_blocks(tc)) for tc in tr if tc.tag.split("}")[-1] == "tc"]
                out.append("| " + " | ".join(cells) + " |")
        elif tag not in ("sectPr", "tcPr", "tblPr"):
            out += docx_blocks(e)
    return out


def read_docx(p):
    z = zipfile.ZipFile(p)
    names = z.namelist()
    parts = ["\n".join(docx_blocks(ET.fromstring(z.read("word/document.xml"))))]
    for label, n in (("FOOTNOTES", "word/footnotes.xml"), ("ENDNOTES", "word/endnotes.xml"), ("COMMENTS", "word/comments.xml")):
        if n in names:
            t = xml_text(z.read(n), {"p"}, {"t"})
            if t.strip():
                parts.append(f"[{label}]\n{t}")
    if b"<w:del " in z.read("word/document.xml"):
        parts.insert(0, "[NOTE: this file contains tracked deletions; the deleted text is omitted here]")
    return "\n\n".join(parts)


def read_pptx(p):
    z = zipfile.ZipFile(p)
    num = lambda n: int(re.findall(r"\d+", n)[-1])
    out = []
    for kind, pat in (("slide", r"ppt/slides/slide\d+\.xml"), ("notes", r"ppt/notesSlides/notesSlide\d+\.xml")):
        for n in sorted((x for x in z.namelist() if re.fullmatch(pat, x)), key=num):
            t = xml_text(z.read(n), {"p"}, {"t"})
            if t.strip():
                out.append(f"[{kind} {num(n)}]\n{t}")
    return "\n\n".join(out)


def read_odf(p):
    root = ET.fromstring(zipfile.ZipFile(p).read("content.xml"))
    return "\n".join(s for e in root.iter() if e.tag.split("}")[-1] in ("p", "h")
                     for s in ["".join(e.itertext())] if s.strip())


def strip_html(s):
    s = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", s)
    s = re.sub(r"(?i)<(br|/p|/div|/li|/tr|/h\d)[^>]*>", "\n", s)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", s))


def read_eml(p):
    m = email.message_from_bytes(Path(p).read_bytes(), policy=email.policy.default)
    head = "\n".join(f"{k}: {m[k]}" for k in ("Date", "From", "To", "Cc", "Subject") if m[k])
    body = m.get_body(("plain", "html"))
    text = body.get_content() if body else ""
    if body and body.get_content_type() == "text/html":
        text = strip_html(text)
    att = [a.get_filename() for a in m.iter_attachments() if a.get_filename()]
    return head + "\n\n" + text + (f"\n\n[ATTACHMENTS, listed as separate sources: {', '.join(att)}]" if att else "")


def read_ipynb(p):
    cells = json.loads(Path(p).read_text("utf-8")).get("cells", [])
    out = []
    for i, c in enumerate(cells, 1):
        out.append(f"[cell {i} {c.get('cell_type')}]\n" + "".join(c.get("source", [])))
        for o in c.get("outputs", []):
            t = o.get("text") or o.get("data", {}).get("text/plain") or []
            if t:
                out.append("[output]\n" + "".join(t)[:3000])
    return "\n\n".join(out)


def pdf_pages(p):
    if shutil.which("pdftotext"):
        r = run(["pdftotext", "-layout", "-enc", "UTF-8", str(p), "-"])
        if r.returncode:
            raise RuntimeError(r.stderr.decode(errors="replace").strip()[:200] or "pdftotext failed")
        pages = r.stdout.decode("utf-8", "replace").split("\f")
        return pages[:-1] if len(pages) > 1 and not pages[-1].strip() else pages
    try:
        from pypdf import PdfReader
    except ImportError:
        raise RuntimeError("no PDF reader installed (install poppler-utils or: pip install pypdf)")
    return [pg.extract_text() or "" for pg in PdfReader(str(p)).pages]


def ocr_page(p, n, lang):
    with tempfile.TemporaryDirectory() as t:
        run(["pdftoppm", "-r", "300", "-gray", "-f", str(n), "-l", str(n), "-png", str(p), f"{t}/p"])
        img = next(Path(t).glob("*.png"), None)
        return run(["tesseract", str(img), "-", "-l", lang]).stdout.decode("utf-8", "replace") if img else ""


def picture_pages(p):
    """Pages with a large picture that isn't the letterhead: a table pasted as an image has no text to extract"""
    if not shutil.which("pdfimages"):
        return []
    seen, big = {}, set()
    for x in run(["pdfimages", "-list", str(p)]).stdout.decode(errors="replace").splitlines()[2:]:
        c = x.split()
        try:
            page, w, h, obj, dx, dy = int(c[0]), int(c[3]), int(c[4]), c[10], float(c[12]), float(c[13])
        except (ValueError, IndexError):
            continue
        seen.setdefault(obj, set()).add(page)
        if c[2] == "image" and dx and dy and w / dx >= 3.5 and h / dy >= 1.2:      # inches on the page
            big.add((page, obj))
    return sorted({page for page, obj in big if len(seen[obj]) < 3})


def read_pdf(p, ocr, lang):
    pages, notes = pdf_pages(p), []
    thin = [i for i, t in enumerate(pages, 1) if len(re.sub(r"\s", "", t)) < 40]
    can = shutil.which("tesseract") and shutil.which("pdftoppm")
    done = []
    if thin and ocr and can:
        have = set(run(["tesseract", "--list-langs"]).stdout.decode().split())
        use = "+".join(x for x in lang.split("+") if x in have) or "eng"
        if use != lang:
            notes.append(f"OCR language used: {use}")
        for i in thin:
            t = ocr_page(p, i, use)
            if len(re.sub(r"\s", "", t)) >= 40:
                pages[i - 1] = "[OCR: check figures and names against the page image]\n" + t
                done.append(i)
        if done:
            notes.append(f"OCR pages: {ranges(done)}")
    left = [i for i in thin if i not in done]
    if left:
        notes.append(f"pages with almost no text: {ranges(left)}")
    pics = [i for i in picture_pages(p) if i not in thin]
    if pics:
        notes.append(f"large pictures beside the text, LOOK AT THEM, a table may be one: p. {ranges(pics)}")
    status = "needs-visual-read" if left and len(left) * 2 >= len(pages) else "ok"
    return "\n".join(f"[p. {i}]\n{t.rstrip()}" for i, t in enumerate(pages, 1)), status, notes, len(pages)


def ranges(xs):
    out, xs = [], sorted(xs)
    for x in xs:
        if out and out[-1][1] == x - 1:
            out[-1][1] = x
        else:
            out.append([x, x])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


# ---------- dataset profiling ----------

RE_DOT = re.compile(r"[-+]?(\d+|\d{1,3}(,\d{3})+)(\.\d+)?$")      # 1,234.56
RE_COM = re.compile(r"[-+]?(\d+|\d{1,3}(\.\d{3})+)(,\d+)?$")      # 1.234,56
RE_AMB = re.compile(r"[-+]?[1-9]\d{0,2}[.,]\d{3}$")               # 1.234 -> either
RE_DATE = re.compile(r"(\d{4}[-/]\d{1,2}([-/]\d{1,2})?|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})([ T]\d{1,2}:\d{2}.*)?$")


class Col:
    def __init__(self, name):
        self.name, self.n, self.null, self.tokens = name, 0, 0, Counter()
        self.vals, self.full = Counter(), True
        self.dot = self.com = self.amb = self.date = self.zero = 0
        self.agg = {"dot": [None, None, 0.0], "com": [None, None, 0.0]}
        self.odd, self.dates = Counter(), [None, None]

    def add(self, v):
        self.n += 1
        native = isinstance(v, (int, float)) and not isinstance(v, bool)
        s = v.isoformat(sep=" ") if isinstance(v, dt.datetime) else "" if v is None else str(v).strip()
        if s.endswith(" 00:00:00"):
            s = s[:-9]
        if s.lower() in NULLS:
            self.null += 1
            if s:
                self.tokens[s] += 1
            return
        if s in self.vals or len(self.vals) < MAX_DISTINCT:
            self.vals[s] += 1
        else:
            self.full = False
        if re.fullmatch(r"0\d+", s):
            self.zero += 1
        t = re.sub(r"^[$€]\s*|\s*%$", "", s)
        d = bool(native or RE_DOT.match(t))
        c = bool(native or RE_COM.match(t))
        if d:
            self.dot += 1
            self.upd("dot", float(v) if native else float(t.replace(",", "")))
        if c:
            self.com += 1
            self.upd("com", float(v) if native else float(t.replace(".", "").replace(",", ".")))
        if not native and RE_AMB.match(t):
            self.amb += 1
        if not d and not c:
            if RE_DATE.match(s):
                self.date += 1
                if s[:4].isdigit():
                    self.dates = [min(self.dates[0] or s, s), max(self.dates[1] or s, s)]
            elif s in self.odd or len(self.odd) < 500:
                self.odd[s] += 1

    def upd(self, k, x):
        a = self.agg[k]
        a[0] = x if a[0] is None else min(a[0], x)
        a[1] = x if a[1] is None else max(a[1], x)
        a[2] += x

    def describe(self):
        real = self.n - self.null
        if not real:
            return "empty", ""
        info = [f"{len(self.vals)}{'' if self.full else '+'} distinct"]
        key = "com" if self.com > self.dot else "dot"
        num = max(self.dot, self.com)
        if self.zero and self.zero * 2 >= real:
            kind = "code (leading zeros: keep as text)"
        elif num >= real * 0.5:
            lo, hi, tot = self.agg[key]
            kind = "number" + (" (decimal comma)" if key == "com" and self.com > self.dot else "")
            info.append(f"min {lo:g}, max {hi:g}, mean {tot / num:.4g}, sum {tot:.10g}")
            if self.zero:
                info.append(f"WARNING: {self.zero} values have leading zeros and may be codes")
            if self.amb and self.dot == self.com:
                info.append(f"WARNING: {self.amb} values like 1.234 can be decimals or thousands; confirm before using")
            if real > num:
                ex = [x for x, _ in self.odd.most_common(4)]
                info.append(f"WARNING: {real - num} non-numeric values excluded from the figures"
                            + (f", e.g. {', '.join(ex)}" if ex else " (other number format)"))
        elif self.date >= real * 0.7:
            kind = "date"
            info.append(f"{self.dates[0]} to {self.dates[1]}" if self.dates[0]
                        else "day/month order not checked, e.g. " + next(iter(self.vals)))
        else:
            kind = "text"
        if kind == "text" and num >= real * 0.1:
            info.append(f"NOTE: {num} of {real} values are numeric")
        if kind in ("text", "code (leading zeros: keep as text)") or len(self.vals) <= 12:
            top = self.vals.most_common(12 if len(self.vals) <= 12 else 5)
            if top[0][1] > 1 or len(self.vals) <= 12:
                info.append("values: " + "; ".join(f"{k[:60]} ({n})" for k, n in top))
            else:
                info.append("all unique, e.g. " + "; ".join(k[:60] for k, _ in top[:3]))
        if self.tokens:
            info.append("empty markers: " + ", ".join(f"'{k}' ({n})" for k, n in self.tokens.most_common(4)))
        return kind, "; ".join(info)


def cell(v):
    return "" if v is None else re.sub(r"\s+", " ", str(v)).replace("|", "\\|").strip()


def profile(title, rows):
    """rows: iterator of lists. Detects the header under any title rows."""
    head, pre, buf = None, [], []
    rows = iter(rows)
    for r in rows:
        buf.append(list(r))
        if len(buf) >= 25:
            break
    width = max((sum(1 for v in r if cell(v)) for r in buf), default=0)
    for i, r in enumerate(buf):
        filled = [v for v in r if cell(v)]
        if len(filled) >= max(1, width * 0.7) and sum(isinstance(v, str) and (not RE_DOT.match(v.strip()) or bool(re.fullmatch(r"(?:19|20)\d\d", v.strip()))) for v in filled) >= len(filled) * 0.6:
            head, pre, buf = r, buf[:i], buf[i + 1:]
            break
    out = [f"## {title}"]
    if not width:
        return "\n".join(out + ["(empty)"]), 0
    if head is None:
        head = [f"col{i + 1}" for i in range(max(map(len, buf)))]
        out.append("WARNING: no header row recognised; column names are placeholders")
    names = [cell(v) or f"(unnamed {i + 1})" for i, v in enumerate(head)]
    while names and names[-1].startswith("(unnamed"):
        names.pop()
    if pre:
        out.append("Rows above the header: " + " / ".join(" ".join(cell(v) for v in r if cell(v)) for r in pre if any(map(cell, r))))
    cols, seen, dup, n, keep, bad = [Col(x) for x in names], set(), 0, 0, [], 0

    def rest():
        yield from buf
        yield from rows
    for r in rest():
        r = list(r)
        if not any(cell(v) for v in r):
            continue
        n += 1
        if any(cell(v) for v in r[len(cols):]):
            bad += 1
        r = (r + [None] * len(cols))[:len(cols)]
        for c, v in zip(cols, r):
            c.add(v)
        h = hash(tuple(cell(v) for v in r))
        dup += h in seen
        if len(seen) < 2_000_000:
            seen.add(h)
        if len(keep) <= FULL_ROWS:
            keep.append(r)
    out.append(f"{n} data rows, {len(cols)} columns, {dup} exact duplicate rows"
               + (f", {bad} rows with more cells than the header (check delimiter/quotes)" if bad else ""))
    out += ["", "| Column | Type | Empty | Detail |", "|---|---|---|---|"]
    for c in cols:
        k, d = c.describe()
        out.append(f"| {cell(c.name)} | {k} | {c.null} ({c.null / max(c.n, 1):.0%}) | {cell(d) if '|' in d else d} |")
    show = keep if n <= FULL_ROWS else keep[:5]
    out += ["", "All rows:" if n <= FULL_ROWS else "First 5 rows:",
            "| " + " | ".join(names) + " |", "|" + "---|" * len(names)]
    out += ["| " + " | ".join(cell(v)[:200] + (" [CUT: see the file]" if len(cell(v)) > 200 else "") for v in r) + " |" for r in show]
    return "\n".join(out), n


def table_csv(p, ext):
    text, enc = decode(Path(p).read_bytes())
    lines = [x for x in text[:200000].splitlines()[:50] if x.strip()]
    score = lambda d: Counter(x.count(d) for x in lines if x.count(d)).most_common(1)
    best = "\t" if ext == "tsv" else max(",;\t|", key=lambda d: (score(d) or [(0, 0)])[0][1] * 100 + (score(d) or [(0, 0)])[0][0])
    s, n = profile(Path(p).name, csv.reader(io.StringIO(text, newline=""), delimiter=best))
    return f"Delimiter {best!r}, encoding {enc}\n\n{s}", n


def fills(p):
    """{sheet: line} with the cells that have a background colour, which often carries meaning (below the limit, corrected...)"""
    import openpyxl
    if Path(p).stat().st_size > 5_000_000:
        return {}
    out = {}
    for ws in openpyxl.load_workbook(p).worksheets:
        by = {}
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None and c.fill and c.fill.fill_type == "solid":
                    k = c.fill.fgColor
                    k = k.rgb if k.type == "rgb" else f"{k.type} {k.value}"
                    if k not in ("FFFFFFFF", "00FFFFFF"):
                        by.setdefault(k, []).append(c.coordinate)
        if by:
            out[ws.title] = "Cell colours (look for a legend; they may change what a value means): " + "; ".join(
                f"{k}: {len(v)} cells, {', '.join(v[:12])}{'...' if len(v) > 12 else ''}" for k, v in by.items())
    return out


def table_xlsx(p):
    try:
        import openpyxl
    except ImportError:
        raise RuntimeError("openpyxl is not installed (pip install openpyxl)")
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    out, total = [], 0
    try:
        colour = fills(p)
    except Exception:
        colour = {}
    for ws in wb.worksheets:
        if hasattr(ws, "reset_dimensions"):
            ws.reset_dimensions()
        s, n = profile(f"Sheet: {ws.title}" + ("" if ws.sheet_state == "visible" else " (HIDDEN SHEET)"),
                       ws.iter_rows(values_only=True))
        out.append(s + (f"\n{colour[ws.title]}" if ws.title in colour else ""))
        total += n
    return "\n\n".join(out), total


def table_sqlite(p):
    con = sqlite3.connect(f"{Path(p).resolve().as_uri()}?mode=ro", uri=True)
    con.text_factory = lambda b: b.decode("utf-8", "replace")
    out, total = [], 0
    for (t,) in con.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%' "
                            "and name not like 'gpkg_%' and name not like 'rtree_%' order by 1").fetchall():
        q = t.replace('"', '""')
        cur = con.execute(f'select * from "{q}"')
        names = [d[0] for d in cur.description]
        s, n = profile(f"Table: {t}", iter([names] + [[f"<binary {len(v)} bytes>" if isinstance(v, bytes) else v for v in r] for r in cur]))
        out.append(s)
        total += n
    return "\n\n".join(out), total


def records(rows):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    yield keys
    for r in rows:
        yield [json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v for v in (r.get(k) for k in keys)]


def table_json(p):
    text = decode(Path(p).read_bytes())[0]
    data = json.loads(text)
    if isinstance(data, dict) and data.get("type") == "FeatureCollection":
        fs = data["features"]
        geo = Counter((f.get("geometry") or {}).get("type", "none") for f in fs)
        s, n = profile("Features", records([f.get("properties") or {} for f in fs]))
        return f"GeoJSON, geometry: {dict(geo)}, crs: {(data.get('crs') or {}).get('properties', 'WGS84 (default)')}\n\n{s}", n
    if isinstance(data, list) and data and all(isinstance(x, dict) for x in data):
        return profile(Path(p).name, records(data))
    return json.dumps(data, ensure_ascii=False, indent=1), None


# ---------- scan ----------

def convert(p, to):
    if not shutil.which("soffice"):
        raise RuntimeError(f"legacy format; convert it to .{to} first (LibreOffice is not installed)")
    t = tempfile.mkdtemp()
    run(["soffice", "--headless", "--convert-to", to, "--outdir", t, str(p)])
    f = next(Path(t).glob(f"*.{to}"), None)
    if not f:
        raise RuntimeError("LibreOffice could not convert this file")
    return f


def extract(p, ext, ocr, lang):
    """-> text, status, notes, size label"""
    if ext in ("doc", "rtf"):
        p, ext = convert(p, "docx"), "docx"
    elif ext in ("xls", "ods"):
        p, ext = convert(p, "xlsx"), "xlsx"
    elif ext == "ppt":
        p, ext = convert(p, "pptx"), "pptx"
    if ext == "pdf":
        t, st, notes, n = read_pdf(p, ocr, lang)
        return t, st, notes, f"{n} p."
    if ext in TABLES | {"json"}:
        t, n = (table_csv(p, ext) if ext in ("csv", "tsv") else table_xlsx(p) if ext in ("xlsx", "xlsm")
                else table_json(p) if ext in ("json", "geojson") else table_sqlite(p))
        return t, "ok", [], f"{n} rows" if n is not None else f"{len(t.split())} words"
    fn = {"docx": read_docx, "pptx": read_pptx, "odt": read_odf, "odp": read_odf, "eml": read_eml, "ipynb": read_ipynb}.get(ext)
    if fn:
        t = fn(p)
    else:
        raw = Path(p).read_bytes()
        if b"\0" in raw[:8000] and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            return "", "unsupported", ["binary format with no reader here"], ""
        t = raw.decode("utf-16") if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else decode(raw)[0]
        if ext in ("html", "htm"):
            t = strip_html(t)
    return t, "ok" if t.strip() else "empty", [], f"{len(t.split())} words"


HOMES = set()            # folders of the institutions, set by walk; what is in their anexos/ are copies


def walk(folder, work, drafts=False):
    """Every file at any depth ends up in docs or in skipped, never dropped silently.
    ZIP contents and email attachments are copied to <work>/unpacked and listed as 'file.zip!/inner'."""
    docs, skipped, budget = [], [], [MAX_UNPACK]
    unpacked = work / "unpacked"
    shutil.rmtree(unpacked, ignore_errors=True)

    def unpack(rel, name, data, stamp, depth):
        budget[0] -= len(data)
        ext = "".join(c for c in name.rsplit(".", 1)[-1] if c.isalnum())[:10] if "." in name else ""
        unpacked.mkdir(parents=True, exist_ok=True)
        q = unpacked / (f"{len(list(unpacked.iterdir())):05d}" + (f".{ext}" if ext else ""))   # never the inner path
        q.write_bytes(data)
        os.utime(q, (stamp, stamp))
        add(f"{rel}!/{name}", name.rsplit("/", 1)[-1], q, depth + 1)

    def open_zip(rel, p, depth):
        with zipfile.ZipFile(p) as z:
            for m in z.infolist():
                if m.is_dir() or m.filename.startswith("__MACOSX/"):
                    continue
                name = m.filename.replace("\\", "/")
                if kind_of(name.rsplit("/", 1)[-1]) not in (None, "archive"):
                    add(f"{rel}!/{name}", name.rsplit("/", 1)[-1], None, depth + 1)
                elif m.file_size > budget[0]:
                    skipped.append((f"{rel}!/{name}", "too large to unpack"))
                else:
                    try:
                        data = z.read(m)
                    except Exception as e:
                        skipped.append((f"{rel}!/{name}", "encrypted" if m.flag_bits & 1 else f"unreadable ({type(e).__name__})"))
                        continue
                    try:
                        stamp = dt.datetime(*m.date_time).timestamp()
                    except (ValueError, OverflowError):
                        stamp = p.stat().st_mtime
                    unpack(rel, name, data, stamp, depth)

    def open_eml(rel, p, depth):
        m = email.message_from_bytes(p.read_bytes(), policy=email.policy.default)
        for n, a in enumerate(m.iter_attachments(), 1):
            data = a.get_payload(decode=True)
            if data is None and a.get_content_type() == "message/rfc822":
                data = a.get_payload(0).as_bytes()
            name = a.get_filename() or f"attachment-{n}" + (".eml" if a.get_content_type() == "message/rfc822" else "")
            if data is None:
                skipped.append((f"{rel}!/{name}", "unreadable"))
            else:
                unpack(rel, name, data, p.stat().st_mtime, depth)

    def add(rel, f, p, depth=0):
        kind = kind_of(f)
        if kind == "junk":
            return
        if kind and not (kind == "archive" and f.lower().endswith(".zip")):
            skipped.append((rel, kind))
            return
        try:
            if kind:
                if depth >= 4:
                    skipped.append((rel, "archive nested too deep"))
                else:
                    open_zip(rel, p, depth)
                return
            docs.append((rel, f.lower().rsplit(".", 1)[-1] if "." in f else "", p))
            if f.lower().endswith(".eml") and depth < 4:
                open_eml(rel, p, depth)
        except Exception as e:
            skipped.append((rel, f"{kind or 'attachments'} could not be opened ({type(e).__name__})"))

    def denied(e):
        skipped.append((Path(e.filename).relative_to(folder).as_posix() + "/", "folder could not be opened"))

    for d, dirs, files in os.walk(folder, onerror=denied):
        keep = []
        for x in sorted(dirs):
            q = Path(d) / x
            if q.resolve() == work:
                continue
            if q.is_symlink():
                skipped.append((q.relative_to(folder).as_posix() + "/", "link"))
            elif x in SKIP_DIRS or (q / "pyvenv.cfg").exists():
                skipped.append((q.relative_to(folder).as_posix() + "/", "software folder"))
            else:
                keep.append(x)
        dirs[:] = keep
        for f in sorted(files):
            p = Path(d) / f
            rel = p.relative_to(folder).as_posix()
            if p.is_symlink():
                skipped.append((rel, "link"))
            else:
                add(rel, f, p)
    guide = interviews.report(folder)      # made from the transcripts, which are already sources
    if guide:
        skipped += [(rel, interviews.KIND) for rel, *_ in docs if rel == guide.name]
        docs = [x for x in docs if x[0] != guide.name]
    made = {p.name for p in guides.reports(folder).values()} | guides.made(folder)
    skipped += [(rel, guides.KIND) for rel, *_ in docs if rel in made]
    docs = [x for x in docs if x[0] not in made]
    skipped += [(rel, STORY) for rel, *_ in docs if rel.lower() in ("draft.md", "investigation-draft.md")]      # written from the sources: indexed, the story would back itself
    skipped += [(rel, desk.KIND) for rel, *_ in docs if desk.is_desk(rel)]      # README.md, AGENTS.md, CLAUDE.md, TODO.md of the root
    docs = [x for x in docs if not desk.is_desk(x[0])]
    skipped += [(rel, posts.KIND) for rel, *_ in docs if posts.is_post(folder, rel)]      # made from the draft
    docs = [x for x in docs if not posts.is_post(folder, x[0]) and x[0].lower() not in ("draft.md", "investigation-draft.md")]
    unfiled, homes = petitions.state(folder, SKIP_DIRS)
    HOMES.clear()
    HOMES.update(homes)
    if not drafts:          # the two petition skills ask for them; for everybody else they aren't sources yet
        skipped += [(rel, "petition not filed yet") for rel, *_ in docs if petitions.nfc(rel) in unfiled]
        docs = [x for x in docs if petitions.nfc(x[0]) not in unfiled]
    # photos, audio and archives copied to anexos/: the original is already listed
    loose = [(r, k) for r, k in skipped if "!/" not in r and (folder / r).is_file()]
    if any(petitions.is_annex(r, HOMES) for r, _ in loose):
        originals = {sha(folder / r) for r, _ in loose if not petitions.is_annex(r, HOMES)}
        skipped = [(r, "copy of an annex" if (r, k) in loose and petitions.is_annex(r, HOMES) and sha(folder / r) in originals else k) for r, k in skipped]
    return docs, skipped


def kind_of(f):
    """None for a document to read; otherwise why it is not read."""
    low = f.lower()
    ext = low.rsplit(".", 1)[-1] if "." in low else ""
    if low == "context.md":
        return "existing CONTEXT.md"
    if low in petitions.TRACKERS:
        return "petitions tracker"      # PETITIONS.md or REQUESTS.md, written by the petition skills: guides, never a source
    if low in ("factcheck.md", "investigation-factcheck.md"):      # the second is its old name
        return "fact-check report"      # written by investigation-factcheck about the draft: never a source
    if f.startswith(("~$", "._", ".~lock.")) or low in ("thumbs.db", "desktop.ini", ".ds_store", ".gitignore", ".gitattributes"):
        return "junk"
    if low.startswith(".env"):
        return "credentials file"
    if low in LOCKS or ext == "lock":
        return "lockfile"
    if ext in MEDIA:
        return "media"
    if ext in BINARY:
        return "binary"
    if ext in ("zip", "rar", "7z", "gz", "tar", "tgz", "bz2", "xz"):
        return "archive"
    return None


def dedupe(docs, old=()):
    """Group byte-identical files -> [(rel, ext, path, sha, [other paths])], keeping the least nested one.
    A file outside an anexos/ folder wins over the copy annexed to a petition, and a loose file over one inside a ZIP or email. Ties: the path already in the index, then alphabetical."""
    known, groups = {v["path"] for v in old.values()} if old else set(), {}
    for rel, ext, p in docs:
        h = sha(p)
        groups.setdefault((h, rel if not p.stat().st_size else ""), []).append((rel, ext, p, h))   # empty files aren't copies
    out = []
    for g in groups.values():
        g.sort(key=lambda x: (x[0].lower() != PLAN.lower(), petitions.is_annex(x[0], HOMES), "/anexos/" in x[0].lower(), "!/" in x[0], x[0].count("/"), x[0] not in known, x[0]))
        out.append((*g[0], [x[0] for x in g[1:]]))
    return out


def split_skipped(folder, skipped):
    """Drop repeated copies of the same unopened archive, keeping the least nested one."""
    seen, out = set(), []
    for rel, kind in sorted(skipped, key=lambda x: (x[0].count("/"), x[0])):
        f = folder / rel
        if kind not in QUIET and "!/" not in rel and not f.is_symlink() and f.is_file() and f.stat().st_size:
            try:
                h = sha(f)
            except OSError:
                h = rel
            if h in seen:
                continue
            seen.add(h)
        out.append((rel, kind))
    return out


def read_index(path):
    if not path or not Path(path).exists():
        return {}
    return {m[1]: {"path": m[2].replace("\\|", "|"), "sha": m[4], "what": m[5]} for m in INDEX_ROW.finditer(Path(path).read_text("utf-8"))}


def scan(a):
    folder, work = Path(a.folder).resolve(), Path(a.work).resolve()
    if not folder.is_dir():
        sys.exit(f"Not a folder: {folder}")
    chains.rename(folder)
    (work / "text").mkdir(parents=True, exist_ok=True)
    ctx = next((p for p in folder.iterdir() if p.name.lower() == "context.md"), None)
    old = read_index(ctx)
    docs, skipped = walk(folder, work, a.drafts)
    if old:
        shutil.copy2(ctx, work / "CONTEXT.previous.md")
    skipped = split_skipped(folder, skipped)
    groups = dedupe(docs, old)
    at = {v["path"]: k for k, v in reversed(list(old.items()))}
    ids, merged, items = {}, [], []
    # 1. same content keeps its ID wherever it is now; extra IDs an older index gave to copies are merged into it
    for rel, _, p, h, copies in groups:
        same = [k for k, v in old.items() if v["sha"] == h] if p.stat().st_size else [k for k in [at.get(rel)] if k and old[k]["sha"] == h]
        if same:
            sid = next((k for k in same if old[k]["path"] == rel), same[0])
            ids[rel] = (sid, "unchanged" if old[sid]["path"] == rel else "moved")
            merged += [(k, sid) for k in same if k != sid]
    gone = {k for k, _ in ids.values()} | {k for k, _ in merged}
    # 2. same path with other content is a new version of that source
    for rel, *_ in groups:
        if rel not in ids and rel in at and at[rel] not in gone:
            ids[rel] = (at[rel], "changed")
            gone.add(at[rel])
    nxt = max([int(k[1:]) for k in old] or [0]) + 1
    for rel, ext, p, h, copies in groups:
        sid, change = ids.get(rel, (None, "new"))
        if not sid:
            sid, nxt = f"S{nxt:02d}", nxt + 1
        it = {"id": sid, "path": rel, "file": str(p), "ext": ext, "sha": h, "change": change, "size": "", "notes": [], "words": 0,
              "copies": copies, "modified": dt.datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d"), "bytes": p.stat().st_size}
        try:
            text, it["status"], it["notes"], it["size"] = extract(p, ext, a.ocr, a.lang)
        except Exception as e:
            text, it["status"], it["notes"] = "", "error", [" ".join(f"{type(e).__name__}: {e}".split())[:120]]
        it["words"], it["parts"] = len(text.split()), len(text) // 60000 + 1
        it["texthash"] = hashlib.sha256(norm(re.sub(r"(?m)^\[p\. \d+\]$", "", text)).encode()).hexdigest() if it["words"] >= 30 else ""
        (work / "text" / f"{sid}.txt").write_text(text, "utf-8")
        items.append(it)
    items.sort(key=lambda x: int(x["id"][1:]))
    removed = [{"id": k, "path": v["path"]} for k, v in old.items() if k not in gone]
    plan = next((i["path"] for i in items if i["path"].lower() == PLAN.lower()), None)       # only in the root
    esc = lambda s: s.replace("|", "\\|")
    for i in items:
        i["default"] = i["size"] or i["ext"] or "file"
        i["default"] += "; " + "; ".join(i["notes"]) if i["notes"] else ""
        what = old.get(i["id"], {}).get("what", "").replace("\\|", "|")
        i["what"] = what if what and i["change"] in ("unchanged", "moved") else i["default"]
        if i["change"] in ("unchanged", "moved") and what in ("", i["default"]):
            i["change"] = "new"      # listed by an unfinished build but never described: treat as unread
    (work / "manifest.json").write_text(json.dumps(
        {"folder": str(folder), "plan": plan, "sources": items, "removed": removed, "merged": merged, "skipped": skipped}, ensure_ascii=False, indent=1), "utf-8")
    (work / "index.md").write_text("| ID | File | Modified | Hash | What it is |\n|---|---|---|---|---|\n" + "".join(
        f"| {i['id']} | {esc(i['path'])} | {i['modified']} | {i['sha']} | {esc(i['what'])} |\n" for i in items), "utf-8")

    print(f"PLAN: {plan or 'no ' + PLAN + ' found'}")
    print(f"MODE: {'update (CONTEXT.md has an index)' if old else 'first build' + (' (existing CONTEXT.md has no index)' if ctx else '')}")
    print(f"SOURCES: {len(items)}, about {sum(i['words'] for i in items):,} words extracted to {work}/text/")
    guide = petitions.summary(folder)
    if guide:
        seen = guide[0].split()[2].rstrip(",") in (ctx.read_text("utf-8") if ctx else "")
        print("\n".join(guide) + ("\nPETITIONS.md: unchanged since CONTEXT.md was written" if seen else "\nPETITIONS.md: NEW OR CHANGED since CONTEXT.md; update section 7" if ctx else ""))
    guide = interviews.summary(folder)
    if guide:
        seen = interviews.code(folder) in (ctx.read_text("utf-8") if ctx else "")
        print("\n".join(guide) + ("\nINTERVIEWS.md: unchanged since CONTEXT.md was written" if seen else "\nINTERVIEWS.md: NEW OR CHANGED since CONTEXT.md; check conditions, basis and contradictions" if ctx else ""))
    if guides.reports(folder):
        print("\n".join(guides.summary(folder)))
        for name, code in guides.codes(folder).items() if ctx else ():
            print(f"{name}: " + ("unchanged since CONTEXT.md was written" if code in ctx.read_text("utf-8") else "NEW OR CHANGED since CONTEXT.md; check what depends on it"))
    n_copies = sum(len(i["copies"]) for i in items)
    if n_copies:
        print(f"COPIES IGNORED: {n_copies} (identical files; only the least nested one is listed)")
    todo = [i for i in items if i["change"] != "unchanged"] if old else items
    if old:
        n = Counter(i["change"] for i in items)
        print("CHANGES: " + (", ".join(f"{n[k]} {k}" for k in ("new", "changed", "moved") if n[k])
              + (f"{', ' if todo else ''}{len(removed)} removed" if removed else "")
              + (f"{', ' if todo or removed else ''}{len(merged)} merged" if merged else "") or "none, CONTEXT.md already covers every source"))
        print(f"UNCHANGED: {n['unchanged']} (don't reread)")
    if todo:
        print("\nID | change | status | words | size | modified | file | notes")
    for i in todo:
        was = [f"was {old[i['id']]['path']}"] if i["change"] == "moved" else []
        print(" | ".join([i["id"], i["change"], i["status"], str(i["words"]), i["size"], i["modified"], i["path"],
                          "; ".join(was + i["notes"] + ([f"LONG: read in {i['parts']} parts"] if i.get("parts", 1) > 1 else []))]))
    if merged:
        print("\nMERGED COPIES (replace the first ID with the second everywhere): " + ", ".join(f"{x} -> {y}" for x, y in merged))
    twins = {}
    for i in items:
        if i["texthash"]:
            twins.setdefault(i["texthash"], []).append(i)
    twins = [g for g in twins.values() if len(g) > 1]
    if twins:
        print("\nSAME TEXT, DIFFERENT FILE (compare; state each fact once): "
              + "; ".join(" = ".join(f"{i['id']} {i['path']}" for i in g) for g in twins))
    if removed:
        print("\nREMOVED FROM FOLDER: " + ", ".join(f"{r['id']} {r['path']}" for r in removed))
        for r in removed:
            if desk.is_desk(r["path"]) and (folder / r["path"]).is_file():
                print(f"  {r['id']} is still in the folder, but it is a working file and was never a source: cite the original wherever {r['id']} was cited, and drop its row")
            if posts.is_post(folder, r["path"]):
                print(f"  {r['id']} is still in the folder, but it is made from the draft and was never a source: cite the original wherever {r['id']} was cited, and drop its row")
            if r["path"] in {p.name for p in guides.reports(folder).values()} | guides.made(folder) or guide and r["path"].lower() == interviews.NAME.lower():
                print(f"  {r['id']} is still in the folder, but it was never a source: cite the {'transcript' if r['path'].lower() == interviews.NAME.lower() else 'file it was made from'} wherever {r['id']} was cited, and drop its row")
    if skipped:
        print(f"\nNOT READ ({len(skipped)}): " + ", ".join(f"{n} {k}" for k, n in Counter(k for _, k in skipped).items()))
        for r, k in [x for x in skipped if x[1] not in ("media", "binary", "lockfile", "fact-check report", "petitions tracker", "copy of an annex", interviews.KIND, guides.KIND, posts.KIND, desk.KIND, STORY)]:
            print(f"  {k}: {r}")


# ---------- check ----------

def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return " ".join(re.findall(r"[a-z0-9]+", "".join(c for c in s if not unicodedata.combining(c))))


def check(a):
    folder, work = Path(a.folder).resolve(), Path(a.work).resolve()
    ctx = Path(a.context) if a.context else folder / "CONTEXT.md"
    man = json.loads((work / "manifest.json").read_text("utf-8"))
    src = {i["id"]: i for i in man["sources"]}
    doc, index = ctx.read_text("utf-8"), read_index(ctx)
    texts = {}

    def body(sid):
        if sid not in texts:
            i = src[sid]
            raw = (work / "text" / f"{sid}.txt").read_text("utf-8")
            if i["ext"] in ("csv", "tsv", "json", "geojson") and i["bytes"] < 2e8:
                raw += "\n" + decode(Path(i["file"]).read_bytes())[0]
            texts[sid] = (" " + norm(re.sub(r"-\s*\n\s*", "", raw)) + " ",
                          " " + norm(raw) + " ",
                          {re.sub(r"[.,]", "", x).lstrip("0") for x in re.findall(r"\d[\d.,]*", raw)})
        return texts[sid]

    fail, review = [], []
    for k, i in src.items():
        if k not in index:
            fail.append(f"{k} ({i['path']}) is missing from the source index")
        elif index[k]["sha"] != i["sha"] or index[k]["path"] != i["path"]:
            fail.append(f"{k}: index row does not match the file (expected {i['path']} {i['sha']})")
        elif index[k]["what"].replace("\\|", "|") in ("", i["default"]):
            fail.append(f"{k} ({i['path']}): the index does not say what this file is; read it and describe it")
    guide = petitions.summary(folder)
    if guide and guide[0].split()[2].rstrip(",") not in doc:
        fail.append(f"the header doesn't name the version of the tracker that section 7 was written from: {' '.join(guide[0].split()[1:3]).rstrip(',')}")
    for name, code in guides.codes(folder).items():
        if code not in doc:
            fail.append(f"the header doesn't name the version of the guide that was used: {name} {code}")
    if interviews.report(folder) and interviews.code(folder) not in doc:
        fail.append(f"the header doesn't name the version of the interviews guide that was used: {interviews.NAME} {interviews.code(folder)}")
    for x in petitions.state(folder, SKIP_DIRS)[0]:
        if x in doc:
            review.append(f"{x} hasn't been filed; it can't appear as something that was asked")
    # coverage: compare with what is in the folder now, not only with the scan
    with tempfile.TemporaryDirectory() as t:
        now, skipped = walk(folder, Path(t).resolve())
        skipped = split_skipped(folder, skipped)
        known = {(i["path"], i["sha"]) for i in src.values()}
        for rel, _, _, h, _ in dedupe(now, index):
            if (rel, h) not in known:
                fail.append(f"{rel} was added or changed after the scan; run scan again and read it")
    for k in index:
        if k not in src:
            fail.append(f"{k} ({index[k]['path']}): remove this index row (deleted file or extra copy)")
    for i in src.values():
        for c in i["copies"]:
            if re.search(r"(?<![\w/.-])" + re.escape(c) + r"(?![\w/])", doc):
                fail.append(f"{c} is a copy of {i['id']} {i['path']}; mention only {i['path']}")
    prev = work / "CONTEXT.previous.md"
    if prev.exists():
        cites = lambda t: {x for l in t.splitlines() if not INDEX_ROW.match(l) for c in re.findall(r"\[(S\d+[^\]]*)\]", l) for x in re.findall(r"\bS\d+\b", c)}
        lost = sorted(k for k in cites(prev.read_text("utf-8")) - cites(doc) if k in src and src[k]["change"] in ("unchanged", "moved"))
        if lost:
            review.append(f"the update dropped every citation of unchanged sources {', '.join(lost)}; if that was not intended, compare with {prev}")
    prose = "\n".join(x for x in doc.splitlines() if not INDEX_ROW.match(x))
    unread = [(r, k) for r, k in skipped if k not in QUIET]
    unread += [(i["path"], i["status"]) for i in src.values() if i["status"] in ("error", "unsupported")]
    for r, k in unread:
        if r.rstrip("/") not in prose:
            fail.append(f"{r} was not read ({k}) and CONTEXT.md does not say so; read it another way or name its path in the gaps section")
    cited = set()
    for n, line in enumerate(doc.splitlines(), 1):
        if INDEX_ROW.match(line):
            continue
        ids = [x for c in re.findall(r"\[(S\d+[^\]]*)\]", line) for x in re.findall(r"\bS\d+\b", c)]
        cited.update(ids)
        for x in ids:
            if x not in src:
                fail.append(f"line {n}: cites {x}, which is not a source in the folder")
        ids = [x for x in ids if x in src]
        for pat, why in ((r"[\w.+-]+@[\w-]+\.\w+", "email address"), (r"(?<!\d)3\d{2}[ .-]?\d{3}[ .-]?\d{4}(?!\d)", "phone number"),
                         (r"(?i)\b(c\.?\s?c\.?|c[eé]dula)\s*(n[o.º°]*\s*)?\d[\d.]{5,}", "ID number")):
            if re.search(pat, line):
                review.append(f"line {n}: contains a possible {why}; keep it only if it is public and needed")
        if not ids:
            continue
        for q in re.findall(r"“([^”]+)”|«([^»]+)»|\"([^\"]+)\"", line):
            q = next(x for x in q if x)
            for part in re.split(r"\[[^\]]*\]|\(?(?:\.\.\.|…)\)?", q):
                w = norm(part)
                if len(w.split()) >= 4 and not any(f" {w} " in t for x in ids for t in body(x)[:2]):
                    fail.append(f"line {n}: quote not found in {', '.join(ids)}: \"{part.strip()[:90]}\"")
        if "[calc" in line:
            continue
        for x in re.findall(r"\d[\d.,]*\d", re.sub(r"\[[^\]]*\]|\b(?:[Vv]er|[Ss]ee) \d+(?:\.\d+)?\b", " ", line)):
            d = re.sub(r"[.,]", "", x).lstrip("0")
            if len(d) >= 3 or re.search(r"[.,]\d", x):
                if not any(d in body(s)[2] for s in ids):
                    review.append(f"line {n}: figure {x} not found in {', '.join(ids)} (mark computed values [calc: ...])")
    silent = [k for k, i in src.items() if k not in cited and i["status"] == "ok" and i["path"] != man["plan"] and not i["path"].startswith("data/extracted/")]      # copies of tables: the original is what gets cited
    if silent:
        review.append("read but never cited: " + ", ".join(f"{k} {src[k]['path']}" for k in silent) + " (missed, or irrelevant and noted as such?)")
    bad = [f"{k} ({i['status']})" for k, i in src.items() if i["status"] in ("needs-visual-read", "error", "unsupported", "empty")]
    if bad:
        review.append("not extracted by the script: " + ", ".join(bad) + "; read them another way or list them as unread")
    words, total = len(doc.split()), sum(i["words"] for i in src.values())
    ok = sum(i["status"] == "ok" for i in src.values())
    print(f"COVERAGE: {len(src)} documents, {ok} with text extracted, {len(unread)} unread, {sum(len(i['copies']) for i in src.values())} copies ignored; skipped by design: "
          + (", ".join(f"{n} {k}" for k, n in Counter(k for _, k in skipped if k in QUIET).items()) or "none"))
    print(f"FAILURES: {len(fail)}")
    print("\n".join("  - " + x for x in fail))
    print(f"TO REVIEW: {len(review)}")
    print("\n".join("  - " + x for x in review))
    print(f"SIZE: CONTEXT.md {words:,} words (~{len(doc) // 4:,} tokens); sources {total:,} extracted words")
    sys.exit(1 if fail else 0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("folder"); s.add_argument("--work", required=True)
    s.add_argument("--drafts", action="store_true", help="include the petitions not filed yet (the petition skills)")
    s.add_argument("--ocr", action="store_true"); s.add_argument("--lang", default="spa+eng")
    c = sub.add_parser("check")
    c.add_argument("folder"); c.add_argument("--work", required=True); c.add_argument("--context")
    a = ap.parse_args()
    (scan if a.cmd == "scan" else check)(a)
