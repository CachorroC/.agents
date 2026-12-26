#!/usr/bin/env python3
"""Checks for investigation-draft.

status <folder>  before writing: is CONTEXT.md up to date, and which media does it not cover?
check  <folder>  after writing: does investigation-draft.md match CONTEXT.md and the sources?

Only reads. Standard library; uses pdftotext for PDFs if it is installed.
"""
import argparse, hashlib, os, re, shutil, subprocess, sys, unicodedata, zipfile
from collections import defaultdict
from pathlib import Path

PLAN, CONTEXT, DRAFT = "investigation-plan.md", "CONTEXT.md", "investigation-draft.md"
# same folders that investigation-context skips; every other one is walked, at any depth, hidden ones included
SKIP_DIRS = {"node_modules", "__pycache__", "__MACOSX", ".git", ".svn", ".claude", ".obsidian", ".ipynb_checkpoints"}
SKIP_FILES = re.compile(r"(?i)^(\._.*|~\$.*|\.ds_store|thumbs\.db|desktop\.ini|\.gitignore|\.gitattributes)$")
MEDIA = set("jpg jpeg png gif webp bmp tif tiff heic svg raw cr2 nef dng mp3 wav m4a ogg oga opus flac aac wma aiff amr "
            "mp4 mov avi mkv webm m4v mpg mpeg 3gp".split())
QUIET = set("exe dll so dylib bin o class jar pyc wasm ttf otf woff woff2 psd ai lock tmp".split())
TEXT = set("md txt csv tsv json geojson html htm xml srt vtt eml py r js ts sql ipynb yaml yml".split())
# same index row that investigation-context writes: | S01 | path | modified | hash | what it is |
ROW = re.compile(r"^\|\s*(S\d+)\s*\|\s*`?(.+?)`?\s*\|\s*([^|]*?)\s*\|\s*`?([0-9a-f]{8})`?\s*\|[ \t]*(.*?)[ \t]*\|?[ \t]*$", re.M)
UNUSED = re.compile(r"(?i)not relevant|irrelevant|superseded|no (es )?(relevante|pertinente)|irrelevante|sustituid|reemplazad|superad[oa] por")
LIMITED = re.compile(r"(?i)off the record|on background|embargo|no consent|fuera de (registro|micr[oó]fono)|sin consentimiento|no citar|not for attribution|reserva de identidad")
QUOTE = re.compile(r"“([^”]+)”|«([^»]+)»|\"([^\"\n]+)\"")
NUM = re.compile(r"(?<![\w.,])\d[\d.,]*\d|(?<![\w.,])\d")


def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return " ".join(re.sub(r"[^\w]+", " ", "".join(c for c in s if not unicodedata.combining(c))).split())


def key(x):
    return re.sub(r"[.,]", "", x).lstrip("0")


def nums(line):
    """Figures of two or more digits, or with decimals, outside [brackets]."""
    line = re.sub(r"\[[^\]]*\]", " ", line)
    return [x for x in NUM.findall(line) if len(key(x)) >= 2]


def figures(text):
    """Every way a figure may be written in a source; in a CSV, commas also separate values."""
    return {key(x) for x in NUM.findall(text)} | {x.lstrip("0") for x in re.findall(r"\d+", text)} | {key(x) for x in re.findall(r"\d+\.\d+", text)}


def pieces(q):
    """Sentences of a quote, split also at [...] so that a partial quote can be matched."""
    return [w for w in map(norm, re.split(r"\[[^\]]*\]|\(?(?:\.\.\.|…)\)?|[.;?!]\s", q)) if len(w.split()) >= 4]


def ids(line):
    return [x for c in re.findall(r"\[([^\]]*)\]", line) for x in re.findall(r"\bS\d+\b", c)]


def index(doc):
    return {m[1]: {"path": m[2].replace("\\|", "|"), "sha": m[4], "what": m[5]} for m in ROW.finditer(doc)}


def files(folder):
    for d, ds, fs in os.walk(folder):
        ds[:] = sorted(x for x in ds if x not in SKIP_DIRS)
        for f in sorted(fs):
            if not SKIP_FILES.match(f):
                p = Path(d) / f
                yield p, unicodedata.normalize("NFC", p.relative_to(folder).as_posix())


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()[:8]


def raw(p):
    """Text of a source, or None if this script can't read it."""
    ext = p.suffix.lower().lstrip(".")
    try:
        if ext in TEXT:
            b = p.read_bytes()
            try:
                return b.decode("utf-8-sig")
            except UnicodeDecodeError:
                return b.decode("cp1252", "replace")
        if ext in ("docx", "xlsx", "pptx", "odt"):
            with zipfile.ZipFile(p) as z:
                xml = " ".join(z.read(n).decode("utf-8", "replace") for n in z.namelist() if n.endswith(".xml"))
            return re.sub(r"<[^>]+>", "", re.sub(r"</(w:p|a:p|text:p|row|c|si|v|t)>", " ", xml))
        if ext == "pdf" and shutil.which("pdftotext"):
            r = subprocess.run(["pdftotext", str(p), "-"], capture_output=True, timeout=180)
            t = r.stdout.decode("utf-8", "replace")
            return re.sub(r"-\s*\n\s*", "", t) if t.strip() else None
    except Exception:
        pass
    return None


def freshness(folder, idx):
    known, paths = {v["sha"] for v in idx.values()}, {v["path"]: v["sha"] for v in idx.values()}
    new, changed, media, seen = [], [], defaultdict(list), set()
    for p, rel in files(folder):
        seen.add(rel)
        ext = p.suffix.lower().lstrip(".")
        if rel in (CONTEXT, DRAFT) or ext in QUIET:
            continue
        if ext in MEDIA:
            media[str(Path(rel).parent)].append(Path(rel).name)
        elif any(k.startswith(rel + "!/") for k in paths):
            pass
        elif sha(p) not in known:
            (changed if rel in paths else new).append(rel)
        if ext == "zip":
            try:
                with zipfile.ZipFile(p) as z:
                    for n in z.namelist():
                        if n.lower().rsplit(".", 1)[-1] in MEDIA and "__MACOSX" not in n:
                            media[rel + "!/" + str(Path(n).parent)].append(Path(n).name)
            except (zipfile.BadZipFile, OSError):
                pass
    gone = [k for k in paths if k.split("!/")[0] not in seen]
    return new, changed, gone, media


def inventory(folder):
    n = defaultdict(int)
    for _, rel in files(folder):
        if rel not in (PLAN, CONTEXT, DRAFT):
            n[str(Path(rel).parent)] += 1
    return n


def status(folder):
    for n in (PLAN, CONTEXT, DRAFT):
        print(f"{n}: {'found' if (folder / n).exists() else 'MISSING' if n != DRAFT else 'not written yet'}")
    if not (folder / CONTEXT).exists():
        print("Build CONTEXT.md first (investigation-context).")
        idx = {}
    else:
        idx = index((folder / CONTEXT).read_text("utf-8"))
        print(f"SOURCES IN CONTEXT.md: {len(idx)}" + ("" if idx else "  (no source index found: was it written by hand?)"))
    inv = inventory(folder)
    print(f"FILES IN THE FOLDER AND ALL SUBFOLDERS: {sum(inv.values())} in {len(inv)} folders")
    for d, n in inv.items():
        print(f"  - {'(root)' if d == '.' else d + '/'}: {n}")
    new, changed, gone, media = freshness(folder, idx)
    if idx:
        print(f"UP TO DATE: {'no' if new or changed or gone else 'yes'}")
        for t, l in (("not in CONTEXT.md (new, or declared unread)", new), ("changed since", changed), ("no longer in the folder", gone)):
            for x in l:
                print(f"  - {t}: {x}")
    print(f"MEDIA NOT COVERED BY CONTEXT.md: {sum(map(len, media.values()))}")
    for d, l in media.items():
        print(f"  - {d}/: {', '.join(l)}")
    return 0


def check(folder, draft):
    ctx = (folder / CONTEXT).read_text("utf-8")
    doc, idx = draft.read_text("utf-8"), index(ctx)
    lines, clines = doc.splitlines(), [l for l in ctx.splitlines() if not ROW.match(l)]
    fail, review, cache = [], [], {}

    def text(s):
        if s not in cache:
            p = folder / idx[s]["path"]
            t = raw(p) if p.exists() else None
            cache[s] = (f" {norm(t)} ", figures(t)) if t else None
        return cache[s]

    nctx = f" {norm(' '.join(clines))} "
    cnum = {key(x) for l in clines for x in NUM.findall(l)}

    # the closing source table lists every ID, so it doesn't count as using a source
    is_row = lambda l: re.match(r"^\|\s*\[?S\d+\]?\s*\|", l)
    calc = visuals = False
    used, limited = set(), {x for l in clines if LIMITED.search(l) for x in ids(l)}
    limited |= {k for k, v in idx.items() if LIMITED.search(v["what"])}
    for n, l in enumerate(lines, 1):
        if l.startswith("## "):
            visuals = bool(re.match(r"## 4\b", l))
        # a [calc] on the line that introduces a table covers the rows of that table
        table = l.lstrip().startswith("|")
        calc = "[calc" in l or (calc and (table or not l.strip()))
        if is_row(l):
            continue
        cited = ids(l)
        used.update(cited)
        used.update(x for x in re.findall(r"\bS\d{2,}\b", l) if x in idx)
        for x in dict.fromkeys(cited):
            if x not in idx:
                fail.append(f"line {n}: cites {x}, which is not in the CONTEXT.md index")
        cited = [x for x in dict.fromkeys(cited) if x in idx]
        hit = [x for x in cited if x in limited]
        if hit:
            review.append(f"line {n}: uses {', '.join(hit)}, which has restrictions in CONTEXT.md; check this fact may be used")
        # headings and section 4 quote proposed headlines and captions, not people
        for m in [] if visuals or l.startswith("#") else QUOTE.findall(l):
            for w in pieces(next(x for x in m if x)):
                if f" {w} " in nctx:
                    continue
                t = [text(x) for x in (cited or idx)]
                if any(x and f" {w} " in x[0] for x in t):
                    continue
                msg = f"line {n}: quote not found in {', '.join(cited) or 'any source'}: \"{w[:90]}\""
                (review if any(x is None for x in t) else fail).append(msg + (" (some of these files can't be read by the script)" if any(x is None for x in t) else ""))
        if re.match(r"\s*(>|#)", l) or calc:
            continue
        odd = [x for x in dict.fromkeys(nums(l)) if key(x) not in cnum and not any(t and key(x) in t[1] for t in map(text, cited or idx))]
        if odd:
            review.append(f"line {n}: not in CONTEXT.md or the sources: {', '.join(odd)} (computed? add [calc: ...])")

    forgotten = [f"{k} {v['path']}" for k, v in idx.items() if k not in used and v["path"] != PLAN and not UNUSED.search(v["what"])]
    for x in forgotten:
        fail.append(f"{x}: never mentioned outside the source table; use it or say in section 5 why not")

    dnum, ndoc, dropped = {key(x) for l in lines for x in NUM.findall(l)}, f" {norm(doc)} ", []
    for l in clines:
        if LIMITED.search(l) or not (ids(l)):
            continue
        miss = [x for x in dict.fromkeys(nums(l)) if key(x) not in dnum]
        quotes = [w for m in QUOTE.findall(l) for q in m if q for w in pieces(q) if f" {w} " not in ndoc]
        if miss or quotes:
            dropped.append((", ".join(miss + ["quote"] * bool(quotes)), l.strip()))

    for pat, why in ((r"[\w.+-]+@[\w-]+\.\w+", "email"), (r"(?<!\d)3\d{2}[ .-]?\d{3}[ .-]?\d{4}(?!\d)", "phone number"),
                     (r"(?i)\b(c\.?\s?c\.?|c[eé]dula)\s*(n[o.º°]*\s*)?\d[\d.]{5,}", "ID number")):
        for n, l in enumerate(lines, 1):
            if re.search(pat, l):
                review.append(f"line {n}: possible {why}")
    new, changed, gone, media = freshness(folder, idx)
    low = unicodedata.normalize("NFC", doc)
    for x in new + changed:
        if x not in low:
            fail.append(f"{x}: in the folder but not covered by CONTEXT.md or the draft; read it, or declare it in section 6")
    if gone:
        review.append(f"in CONTEXT.md but no longer in the folder: {', '.join(gone)}")
    # a file name repeated in several subfolders needs its path; naming "folder/" covers all of that folder
    names = [f for l in media.values() for f in l]
    for d, l in media.items():
        at = "" if d == "." else d.replace("!/.", "!") + "/"
        if at and re.search(r"(?<![\w/])" + re.escape(at) + r"(?![\w])", low):
            continue
        unseen = [f for f in l if at + f not in low and (names.count(f) > 1 or f not in low)]
        if unseen:
            fail.append(f"media in {at or 'the root'} not mentioned: {', '.join(unseen)}; use them or list them as pending in section 6")

    marks = {m: len(re.findall(re.escape("[" + m), doc)) for m in ("POR REPORTEAR", "POR CONFIRMAR", "VISUAL")}
    print(f"SOURCES: {len(used & set(idx))} of {len(idx)} used. MARKS: " + ", ".join(f"{v} {k}" for k, v in marks.items()))
    for t, l in ((f"FAILURES: {len(fail)}", fail), (f"TO REVIEW: {len(review)}", review)):
        print(t)
        for x in l:
            print("  - " + x)
    print(f"DATA IN CONTEXT.md THAT THE DRAFT DOESN'T CONTAIN: {len(dropped)} lines (add it, or confirm it doesn't bear on the plan)")
    for m, l in dropped:
        print(f"  - {m} <- {l[:220]}")
    return 1 if fail else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["status", "check"])
    ap.add_argument("folder")
    ap.add_argument("--draft", help="draft path, if it isn't <folder>/investigation-draft.md")
    a = ap.parse_args()
    root = Path(a.folder).resolve()
    if not root.is_dir():
        sys.exit(f"not a folder: {root}")
    if a.cmd == "status":
        sys.exit(status(root))
    d = Path(a.draft) if a.draft else root / DRAFT
    for p in (root / CONTEXT, d):
        if not p.exists():
            sys.exit(f"missing: {p}")
    sys.exit(check(root, d))