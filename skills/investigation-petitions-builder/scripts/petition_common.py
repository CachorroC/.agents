"""What investigation-petitions-builder and investigation-petitions-tracker share: the calendar, reading the folder and reading PETITIONS.md.
The same file is in both skills. Standard library only."""
import datetime as dt, hashlib, json, re, subprocess, sys, unicodedata
from pathlib import Path

import guide_files
import petition_files
import desk_files as desk
import post_files as posts

HERE = Path(__file__).resolve().parent
OWN = {"plan.md", "investigation-plan.md", "context.md", "draft.md", "investigation-draft.md", "factcheck.md", "investigation-factcheck.md", "secop.md", "interviews.md", "fieldwork.md", "species.md"} | petition_files.TRACKERS   # never evidence
RECORD = re.compile(r"\n*<!-- investigation-petitions(?:-builder)? record\b.*?-->\s*", re.S)
TERMS = {"documents": 10, "documentos": 10, "general": 15, "consultation": 30, "consulta": 30}
STATUS = {"not filed": "unfiled", "sin radicar": "unfiled", "in term": "term", "en término": "term",
          "overdue": "overdue", "vencida": "overdue", "forwarded": "moved", "trasladada": "moved",
          "answered in full": "full", "respondida": "full", "answered in part": "part", "respondida en parte": "part",
          "refused": "refused", "negada": "refused", "closed": "closed", "cerrada": "closed"}
VERDICT = {"answered": "ok", "respondida": "ok", "partial": "partial", "parcial": "partial", "evaded": "evaded", "evadida": "evaded",
           "refused": "refused", "negada": "refused", "no answer": "none", "sin respuesta": "none",
           "doesn't exist": "absent", "no existe": "absent", "forwarded": "moved", "trasladada": "moved", "pending": "wait", "pendiente": "wait"}
OPEN = {"partial", "evaded", "refused", "none"}         # these need a follow-up, or a reason not to
QUOTE = re.compile(r"“([^”]+)”|«([^»]+)»")
ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
FILING = re.compile(r"(?i)\b(?:radicad[oa]s?|radicaci[oó]n|rad\.?|sdqs|petici[oó]n|solicitud|consecutivo|pqrsd?f?)\b[^\n\d]{0,40}?((?:[A-Z]{1,5}-?)?\d[\dA-Z./-]{4,}\d)")
SIGNS = {
    "petition": r"derecho de petici[oó]n|ley 1755|art[ií]culo 23 de la constituci[oó]n|solicito (?:que|se|copia|la|el|los|las|me)",
    "reply": r"en (?:respuesta|atenci[oó]n) a|dando respuesta|damos respuesta|nos permitimos informar|me permito informar|respuesta (?:al|a su|a la|radicado)",
    "filing proof": r"(?:ha sido|fue|qued[oó]) (?:radicad|registrad|recibid)[oa]|n[uú]mero de radicad|constancia de radicaci[oó]n|acuse de recibo|c[oó]digo de verificaci[oó]n",
    "refusal": r"\breserva(?:d[oa]s?)?\b|clasificad[oa]|art[ií]culo 24 de la ley 1(?:437|755)|art[ií]culos? 1[89] de la ley 1712",
    "forwarding": r"traslad[oa]\w* (?:por competencia|a la|al|su)|remit\w+ por competencia|art[ií]culo 21\b",
    "extension": r"pr[oó]rroga|ampliaci[oó]n del t[eé]rmino|plazo adicional|no (?:es|fue) posible (?:resolver|responder|dar respuesta)"}


# ---------- calendar ----------

def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    l = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * l) // 451
    return dt.date(y, (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1)


def holidays(y):
    """Ley 51 de 1983, and since 2026 the Virgen de Chiquinquirá (Ley 2578 de 2026)."""
    mon = lambda d: d + dt.timedelta((7 - d.weekday()) % 7)
    e = easter(y)
    fixed = [(1, 1), (5, 1), (7, 20), (8, 7), (12, 8), (12, 25)]
    moved = [(1, 6), (3, 19), (6, 29), (8, 15), (10, 12), (11, 1), (11, 11)] + ([(7, 9)] if y >= 2026 else [])
    return {dt.date(y, *x) for x in fixed} | {mon(dt.date(y, *x)) for x in moved} | {e + dt.timedelta(n) for n in (-3, -2, 43, 64, 71)}


def business(d):
    return d.weekday() < 5 and d not in holidays(d.year)


def add_days(start, n):
    """n business days after `start`. Something received on a non-business day counts as received on the next one."""
    d, skipped = start, []
    while not business(d):
        d += dt.timedelta(1)
    while n:
        d += dt.timedelta(1)
        if business(d):
            n -= 1
        elif d.weekday() < 5:
            skipped.append(d)
    return d, skipped


def follow_up(received, due=None):
    """Documents petitions only: when to claim an answer. A courtesy of 15 business days; the legal term is still 10."""
    d = add_days(received, TERMS["general"])[0]
    return max(d, due) if due else d


def between(a, b):
    """Business days left from a (exclusive) to b (inclusive)"""
    n, d = 0, a
    while d < b:
        d += dt.timedelta(1)
        n += business(d)
    return n


# ---------- files ----------

def h8(b):
    return hashlib.sha256(b).hexdigest()[:8]


def norm(s):
    s = "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", s).split())


def solid(s):
    return re.sub(r"[^0-9a-z]", "", norm(s))


def manifest(work):
    f = Path(work) / "manifest.json"
    if not f.exists():
        sys.exit("run prepare first (no manifest in --work)")
    return json.loads(f.read_text("utf-8"))


def data_guide(folder):
    """DATA.md, if investigation-data wrote it. Somebody's own notes with that name are a source like any other"""
    return guide_files.reports(folder).get("DATA.md")


def not_sources(folder):
    """DATA.md and what investigation-data makes in data/: a guide, copies and logs of tables that are already in the folder"""
    return guide_files.made(folder) | ({data_guide(folder).name} if data_guide(folder) else set())


def data_note(folder):
    """What DATA.md says, without the other guides"""
    out = []
    for l in guide_files.summary(folder) if data_guide(folder) else []:
        if not l.startswith("  "):
            on = l.startswith("DATA:")
        if on:
            out.append(l)
    return out


def before(folder, rec):
    """The sources of the last run. An older version may have recorded a guide or its files as sources: they aren't gone, they never were"""
    skip = not_sources(folder)
    return {x: h for x, h in recorded(rec, "file").items() if x not in skip and x.lower() not in OWN}


def evidence(m):
    skip = not_sources(Path(m["folder"]))
    drafts = petition_files.state(m["folder"])[0]
    for s in m["sources"]:
        if s["ext"] == "pdf" and petition_files.nfc(s["path"]) in drafts:          # the PDF of a letter that isn't filed is that letter
            s["letter"] = petition_files.marker(Path(s["file"]).with_suffix(".docx"))
    return [s for s in m["sources"] if s["path"].lower() not in OWN and s["path"] not in skip]


def made_here(s):
    """D# if this is a Word file generated by the docx command, or its PDF while it isn't filed: ours, so it proves nothing by itself"""
    return s.get("letter") or (petition_files.marker(s["file"]) if s["ext"] == "docx" else None)


def text_of(work, s):
    f = Path(work) / "text" / f"{s['id']}.txt"
    return f.read_text("utf-8") if f.exists() else ""


def media(folder, m):
    return {x: h8((folder / x).read_bytes()) if (folder / x).is_file() else "--------" for x, k in m["skipped"] if k == "media"}


def load(folder, name):
    """(text without the hidden record, record) of PETITIONS.md or REQUESTS.md"""
    f = Path(folder) / name
    if not f.exists():
        return None, ""
    t = f.read_text("utf-8-sig")
    r = RECORD.search(t)
    return RECORD.sub("\n", t), r[0] if r else ""


def recorded(rec, kind):
    return {l.split(" ", 2)[2]: l.split(" ", 2)[1] for l in rec.splitlines() if re.match(rf"{kind} \S+ \S", l) and not (kind == "file" and desk.is_desk(l.split(" ", 2)[2]))}      # an older version recorded README.md and the like: they aren't gone, they never were sources


def compare(now, was):
    left, d = [x for x in was if x not in now], {"new": [], "changed": [], "moved": [], "removed": []}
    for x, h in now.items():
        if x in was:
            if was[x] != h:
                d["changed"].append(x)
            continue
        old = next((y for y in left if was[y] == h != "--------"), None)
        if old:
            left.remove(old)
            d["moved"].append((old, x))
        else:
            d["new"].append(x)
    d["removed"] = left
    return d


# ---------- the tracker ----------

def section(doc, n):
    x = re.search(rf"^## {n}\b.*?(?=^## \d|\Z)", doc, re.M | re.S)
    return x[0] if x else ""


def rows(block, first):
    out = []
    for l in block.splitlines():
        if l.lstrip().startswith("|"):
            c = [x.strip().replace("\\|", "|") for x in re.split(r"(?<!\\)\|", l.strip().strip("|"))]
            x = re.match(rf"({first})(?![\w.])", c[0].strip("*` "))      # "P04.1 (was P01.3)" is P04.1
            if x:
                out.append([x[1]] + c[1:])
    return out


def petitions(doc):
    """ID | Entity | Filing no. | Received | Type | Due | Status | Answered | Files"""
    return rows(section(doc, 2), r"P\d{2,}")


def questions(doc):
    """ID | What was asked | Verdict | What was answered | Source | What is missing"""
    return rows(section(doc, 3), r"P\d{2,}\.\d+[a-z]?")


def word(cell, table):
    c = re.sub(r"[*`]", "", cell).strip().lower().replace("’", "'")
    return next((table[k] for k in sorted(table, key=len, reverse=True) if c.startswith(k)), None)


def day(cell):
    x = ISO.search(cell)
    try:
        return dt.date.fromisoformat(x[0]) if x else None
    except ValueError:
        return None


def moves(doc):
    """Section 4: ID | Questions | Entity | Remedy | File by | Why | State"""
    return rows(section(doc, 4), r"M\d{2,}")


MOVE = {"to draft": "todo", "por redactar": "todo", "drafted": "drafted", "redactada": "drafted", "filed": "filed", "radicada": "filed", "dropped": "dropped", "descartada": "dropped"}


def old_drafts(doc):
    """Drafts that the old investigation-petitions kept in section 4 of the tracker"""
    return re.findall(r"^### (D\d+)\b", section(doc, 4), re.M)


# ---------- the scan ----------

def scan(folder, work, ocr=False):
    if work == folder or folder in work.parents:
        sys.exit("--work must be outside the investigation folder")
    r = subprocess.run([sys.executable, str(HERE / "folder_tools.py"), "scan", str(folder), "--drafts", "--work", str(work)] + (["--ocr"] if ocr else []),
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    return manifest(work)


def unread(m):
    """What has no text yet, or was skipped and isn't one of our own files"""
    known = ("media", "binary", "lockfile", "existing CONTEXT.md", "fact-check report", "software folder", "draft of the story", "petitions tracker", "copy of an annex", posts.KIND, desk.KIND)
    return [s["path"] for s in evidence(m) if s["status"] != "ok"] + [f"{x} ({k})" for x, k in m["skipped"] if k not in known]


def quoted(z, flat):
    """Is this quote, word for word except for its cuts, in one of these texts?"""
    bits = [w for w in map(norm, re.split(r"\[[^\]]*\]|\(?(?:\.\.\.|…)\)?", z)) if w]
    return any(all(b in f for b in bits) for f in flat)


def bogota():
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).date()
