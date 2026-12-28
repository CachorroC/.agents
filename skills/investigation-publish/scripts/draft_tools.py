#!/usr/bin/env python3
"""Checks for investigation-draft.

status <folder>  before writing: is CONTEXT.md up to date, which media does it not cover, and what is new since the last draft?
check  <folder>  after writing: does DRAFT.md match CONTEXT.md and the sources?
stamp  <folder>  last step: record in the draft which files it was built from, so the next run knows what is new

Only stamp writes, and only the hidden block at the end of the draft. Standard library; uses pdftotext for PDFs if it is installed.
"""
import contextlib, io, argparse, datetime, hashlib, os, re, shutil, subprocess, sys, unicodedata, zipfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guide_files as guides
import interview_files as interviews
import petition_files as petitions
import post_files as posts

PLAN, CONTEXT, DRAFT = "PLAN.md", "CONTEXT.md", "DRAFT.md"
FACTCHECK = {"factcheck.md", "investigation-factcheck.md"}      # current and old name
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


STAMP = re.compile(r"\n*<!-- investigation-draft record\b.*?-->\s*", re.S)


def split_draft(doc):
    """(text without the record, {path: sha}, open items, sha of the text when it was stamped)"""
    m = STAMP.search(doc)
    body = STAMP.sub("\n", doc).rstrip() + "\n"
    if not m:
        return body, None, [], ""
    rec = dict((l[9:], l[:8]) for l in m[0].splitlines() if re.match(r"[0-9a-f]{8} \S", l))
    opened = re.search(r"^open: *(.*)$", m[0], re.M)
    text = re.search(r"^text: *(\w+)$", m[0], re.M)
    return body, rec, opened[1].split() if opened else [], text[1] if text else ""


def section(doc, n):
    m = re.search(rf"^## {n}\b.*?(?=^## |\Z)", doc, re.M | re.S)
    return m[0] if m else ""


def items(doc):
    """Open items (section 6) and resolved items (rows of the log in section 8)."""
    return (list(dict.fromkeys(re.findall(r"^\s*(?:[-*]|\d+[.)])?\s*\**(P\d+)\b", section(doc, 6), re.M))),
            list(dict.fromkeys(re.findall(r"^\|\s*\**(P\d+)\b", section(doc, 8), re.M))))


def text_sha(body):
    return hashlib.sha256(body.encode()).hexdigest()[:8]


def snapshot(folder):
    snap = {rel: sha(p) for p, rel in files(folder) if rel != DRAFT and p.suffix.lower().lstrip(".") not in QUIET}
    t = petitions.tracker(folder)           # not a source, but a deadline that ran out or a new verdict changes what the story can say
    g = interviews.report(folder)           # the same: a condition or a contradiction may have changed without a new transcript
    return snap | ({t.name: sha(t)} if t else {}) | ({g.name: interviews.code(folder)} if g else {}) | guides.codes(folder)


def since_draft(folder, idx):
    body, rec, _, stamped = split_draft((folder / DRAFT).read_text("utf-8"))
    print("\nUPDATE: a draft exists. What is new since it was written:")
    if rec is None:
        used = set(re.findall(r"\bS\d+\b", body))
        late = [f"{k} {v['path']}" for k, v in idx.items() if k not in used]
        print("  The draft has no record (older version), so changed files can't be detected. Sources in CONTEXT.md that it never names:")
        print("\n".join("  - " + x for x in late) or "  - none")
    else:
        now = snapshot(folder)
        sid, old = {v["path"]: k for k, v in idx.items()}, set(rec.values())
        groups = {"new": [], "same content as a file already used (moved or copied, not new evidence)": [], "changed": [], "removed": []}
        for x, h in now.items():
            if x not in rec:
                groups["same content as a file already used (moved or copied, not new evidence)" if h in old else "new"].append(x)
            elif rec[x] != h:
                groups["changed"].append(x)
        groups["removed"] = [x for x in rec if x not in now and rec[x] not in now.values()]
        any_new = False
        for t, l in groups.items():
            for x in l:
                any_new = True
                note = "" if t.startswith("same") else "the route may have changed" if x == PLAN else "" if x == CONTEXT else "statuses, deadlines or verdicts of the petitions may have changed" if x.lower() in petitions.TRACKERS else "conditions, contradictions or pending interviews may have changed" if x == interviews.NAME else f"{guides.SAY[x]} may have changed" if x in guides.SAY else sid.get(x, "media" if x.lower().rsplit(".", 1)[-1] in MEDIA else "not in CONTEXT.md yet")
                print(f"  - {t}: {x}" + (f" ({note})" if note else ""))
        if not any_new:
            print("  - NOTHING NEW: same files, same content")
        print(f"  DRAFT EDITED BY HAND SINCE THEN: {'yes, keep those edits' if stamped != text_sha(body) else 'no'}")
    s6 = [l.strip() for l in section(body, 6).splitlines() if l.strip() and not l.startswith("## ")]
    print(f"UNRESOLVED IN THE DRAFT: {len(s6)} lines in section 6. Test each one against the new evidence:")
    for l in s6:
        print("  " + l[:240])
    for n, l in enumerate(body.splitlines(), 1):
        for m in re.findall(r"\[POR (?:REPORTEAR|CONFIRMAR)[^\]]*\]", l):
            if not l.startswith(">"):
                print(f"  line {n}: {m}")


def stamp(folder, draft):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        bad = check(folder, draft)
    if bad:                     # a record with files that nobody read would hide them from the next run
        print("NOT RECORDED: check has failures. Solve them, or declare the files in section 6, and run stamp again")
        print("\n".join(l for l in out.getvalue().split("TO REVIEW")[0].splitlines()))
        return 1
    body = split_draft(draft.read_text("utf-8"))[0]
    snap = snapshot(folder)
    rows = "\n".join(f"{h} {x}" for x, h in snap.items())
    draft.write_text(f"{body}\n<!-- investigation-draft record: files this draft was built from. Don't edit; the next run uses it to find what is new.\n"
                     f"date: {datetime.date.today()}\ntext: {text_sha(body)}\nopen: {' '.join(items(body)[0])}\n{rows}\n-->\n", "utf-8")
    print(f"recorded {len(snap)} files and {len(items(body)[0])} open items in {draft.name}")
    return 0


def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    return " ".join(re.sub(r"[^\w]+", " ", "".join(c for c in s if not unicodedata.combining(c))).split())


def key(x):
    return re.sub(r"[.,]", "", x).lstrip("0")


def nums(line):
    """Figures of two or more digits, or with decimals, outside [brackets]."""
    line = re.sub(r"\[[^\]]*\]|`[^`]*`", " ", line)          # nor in file names
    return [x for x in NUM.findall(line) if len(key(x)) >= 2]


def figures(text):
    """Every way a figure may be written in a source; in a CSV, commas also separate values."""
    return {key(x) for x in NUM.findall(text)} | {x.lstrip("0") for x in re.findall(r"\d+", text)} | {key(x) for x in re.findall(r"\d+\.\d+", text)}


def pieces(q):
    """Sentences of a quote, split also at [...] so that a partial quote can be matched."""
    return [w for w in map(norm, re.split(r"\[[^\]]*\]|\(?(?:\.\.\.|…)\)?|[.;?!]\s", q)) if len(w.split()) >= 4]


def spread(text):
    """'S77 a S92' names every ID between them"""
    return re.sub(r"\bS(\d{2,})\s*(?:-|–|a|to)\s*S(\d{2,})\b", lambda m: " ".join(f"S{i:02d}" for i in range(int(m[1]), int(m[2]) + 1)) if 0 < int(m[2]) - int(m[1]) < 300 else m[0], text)


def ids(line):
    return [x for c in re.findall(r"\[([^\]]*)\]", line) for x in re.findall(r"\bS\d+\b", spread(c))]


def index(doc):
    return {m[1]: {"path": m[2].replace("\\|", "|"), "sha": m[4], "what": m[5]} for m in ROW.finditer(doc)}


def files(folder):
    """Every file that counts: not the fact-check, POST.md, the petitions tracker, INTERVIEWS.md, FIELDWORK.md, SECOP.md, DATA.md, what investigation-data makes in data/, petitions not filed yet, or the copies in their anexos/"""
    unfiled, homes = petitions.state(folder, SKIP_DIRS)
    made = {interviews.report(folder), *guides.reports(folder).values()}
    ours = guides.made(folder)
    every = [(p, rel) for p, rel in all_files(folder) if p not in made and rel not in ours and not posts.is_post(folder, rel)]
    originals = {sha(p) for p, rel in every if not petitions.is_annex(rel, homes)} if homes else set()
    for p, rel in every:
        if rel not in unfiled and not (petitions.is_annex(rel, homes) and sha(p) in originals):
            yield p, rel


def all_files(folder):
    for d, ds, fs in os.walk(folder):
        ds[:] = sorted(x for x in ds if x not in SKIP_DIRS)
        for f in sorted(fs):
            if not SKIP_FILES.match(f) and f.lower() not in FACTCHECK and f.lower() not in petitions.TRACKERS:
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


def repeated(p, known):
    """True if every document in the ZIP is already in the index, loose (or it only has photos, which are listed as media)"""
    try:
        with zipfile.ZipFile(p) as z:
            inner = [n for n in z.namelist() if not n.endswith("/") and "__MACOSX" not in n and n.lower().rsplit(".", 1)[-1] not in MEDIA]
            return all(hashlib.sha256(z.read(n)).hexdigest()[:8] in known for n in inner)
    except (zipfile.BadZipFile, OSError, RuntimeError):
        return False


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
        elif any(k.startswith(rel + "!/") for k in paths) or ext == "zip" and repeated(p, known):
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
    print("\n".join(petitions.summary(folder)) or "PETITIONS.md: none")
    print("\n".join(interviews.summary(folder)) or "INTERVIEWS.md: none")
    print("\n".join(guides.summary(folder)) or "FIELDWORK.md, SECOP.md, DATA.md, SPECIES.md: none")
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
    if (folder / DRAFT).exists():
        since_draft(folder, idx)
    return 0


def check(folder, draft):
    ctx = (folder / CONTEXT).read_text("utf-8")
    (doc, rec, before, _), idx = split_draft(draft.read_text("utf-8")), index(ctx)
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
    heads = [norm(l.lstrip("# ")) for l in lines if l.startswith("#")]
    calc = visuals = False
    used, limited = set(), {x for l in clines if LIMITED.search(l) for x in ids(l)}
    limited |= {k for k, v in idx.items() if LIMITED.search(v["what"])}
    terms = interviews.restricted(folder)
    limited |= {k for k, v in idx.items() if v["path"] in terms}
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
        used.update(x for x in re.findall(r"\bS\d{2,}\b", spread(l)) if x in idx)
        for x in dict.fromkeys(cited):
            if x not in idx:
                fail.append(f"line {n}: cites {x}, which is not in the CONTEXT.md index")
        cited = [x for x in dict.fromkeys(cited) if x in idx]
        hit = [x for x in cited if x in limited]
        if hit:
            review.append(f"line {n}: uses {', '.join(hit)}, which has restrictions" + (f" ({'; '.join(terms[idx[x]['path']] for x in hit if idx[x]['path'] in terms)})" if any(idx[x]["path"] in terms for x in hit) else " in CONTEXT.md") + "; check this fact may be used")
        # headings and section 4 quote proposed headlines and captions, not people
        for m in [] if visuals or l.startswith("#") else QUOTE.findall(l):
            for w in pieces(next(x for x in m if x)):
                if any(w in h for h in heads):          # the story's own subtitle
                    continue
                t = [text(x) for x in (cited or idx)]
                if f" {w} " in nctx:
                    if cited and all(t) and not any(f" {w} " in x[0] for x in t):
                        review.append(f"line {n}: this quote is in CONTEXT.md, but not in {', '.join(cited)}: is the source right? \"{w[:90]}\"")
                    continue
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

    opened, solved = items(doc)
    story = doc.replace(section(doc, 6), "").replace(section(doc, 8), "")
    for x in dict.fromkeys(re.findall(r"\[POR (?:REPORTEAR|CONFIRMAR) (P\d+)", story)):
        if x not in opened:
            fail.append(f"{x} is still marked as pending in the text but " + ("the log says it was resolved" if x in solved else "is not in section 6"))
    for x in before:
        if x not in opened and x not in solved:
            fail.append(f"{x} was open in the previous draft and has disappeared; keep it in section 6 or record in section 8 what resolved it")
    for x in opened:
        if x in solved:
            review.append(f"{x} is both open (section 6) and in the log of resolved items; reopened, or resolved only in part?")

    marks = {m: len(re.findall(re.escape("[" + m), doc)) for m in ("POR REPORTEAR", "POR CONFIRMAR", "VISUAL")}
    print(f"SOURCES: {len(used & set(idx))} of {len(idx)} used. MARKS: " + ", ".join(f"{v} {k}" for k, v in marks.items()) + f". ITEMS: {len(opened)} open, {len(solved)} resolved")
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
    ap.add_argument("cmd", choices=["status", "check", "stamp"])
    ap.add_argument("folder")
    ap.add_argument("--draft", help="draft path, if it isn't <folder>/DRAFT.md")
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
    sys.exit((stamp if a.cmd == "stamp" else check)(root, d))
