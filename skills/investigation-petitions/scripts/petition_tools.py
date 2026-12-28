#!/usr/bin/env python3
"""Helper for the investigation-petitions skill. The legal and editorial judgment is yours; this reads, counts and verifies.

  prepare  <folder> --work <dir> [--ocr]   extract every file, spot petitions, filings and replies, say what changed since the last run
  deadline --from 2026-12-14 (--type documents|general|consultation | --days N)   count business days in Colombia
  status   <folder> [--today DATE]         recompute every deadline in PETITIONS.md as of today
  docx     <folder> --work <dir>           Word file of each draft in section 4, in ./<INSTITUTION>/, with its annexes; skips the ones that exist
  check    <folder> --work <dir>           dates, filing numbers, quotes, questions, drafts and log
  stamp    <folder> --work <dir>           last step: record what this run covered

prepare renames an older investigation-petitions.md to PETITIONS.md.
docx creates new Word files and copies of annexes, and notes their path in section 4; it never overwrites anything.
stamp writes the hidden block at the end of PETITIONS.md. Nothing else writes in the folder.
folder_tools.py, beside this file, is the reader of investigation-context.
"""
import argparse, datetime as dt, hashlib, json, re, signal, subprocess, sys, unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import post_files as posts
import petition_docx as word_file
import guide_files
import petition_files

HERE = Path(__file__).resolve().parent
REPORT = petition_files.TRACKER
OWN = {"plan.md", "investigation-plan.md", "context.md", "draft.md", "investigation-draft.md", "factcheck.md", "investigation-factcheck.md", "secop.md", "interviews.md", "fieldwork.md", "species.md"} | petition_files.TRACKERS   # never evidence
RECORD = re.compile(r"\n*<!-- investigation-petitions record\b.*?-->\s*", re.S)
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
    return [s for s in m["sources"] if s["path"].lower() not in OWN and s["path"] not in skip]


def made_here(s):
    """D# if this is a Word file generated by the docx command: ours, so it proves nothing by itself"""
    return petition_files.marker(s["file"]) if s["ext"] == "docx" else None


def text_of(work, s):
    f = Path(work) / "text" / f"{s['id']}.txt"
    return f.read_text("utf-8") if f.exists() else ""


def media(folder, m):
    return {x: h8((folder / x).read_bytes()) if (folder / x).is_file() else "--------" for x, k in m["skipped"] if k == "media"}


def load(folder):
    f = Path(folder) / REPORT
    if not f.exists():
        return None, ""
    t = f.read_text("utf-8-sig")
    r = RECORD.search(t)
    return RECORD.sub("\n", t), r[0] if r else ""


def recorded(rec, kind):
    return {l.split(" ", 2)[2]: l.split(" ", 2)[1] for l in rec.splitlines() if re.match(rf"{kind} \S+ \S", l)}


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


def clock(doc, today):
    """[(level, message)] for every deadline still running"""
    out = []
    for p in petitions(doc):
        if len(p) < 9:
            continue
        st, due = word(p[6], STATUS), day(p[5])
        if st in ("term", "overdue") and due:
            got = day(p[3])
            wait = f"; follow up after {follow_up(got, due)}" if got and word(p[4], TERMS) == TERMS["documents"] else ""
            if due < today:
                out.append(("OVERDUE", f"{p[0]} {p[1]}: due {due}, {between(due, today)} business days ago{wait}" + ("" if st == "overdue" else f". Its status still says '{p[6]}'")))
            else:
                out.append(("RUNNING", f"{p[0]} {p[1]}: due {due}, {between(today, due)} business days left{wait}" + ("" if st == "term" else f". Its status says '{p[6]}'")))
        elif st in ("term", "overdue"):
            out.append(("NO DATE", f"{p[0]} {p[1]}: no due date, confirm when it was received"))
    for l in section(doc, 1).splitlines() + [x for x in section(doc, 4).splitlines() if re.search(r"(?i)file by|radicar antes|a más tardar", x)]:
        d = day(l)
        if d and re.search(r"(?i)file by|radicar antes|a más tardar", l):
            msg = f"{d}: {l.strip(' -|*>')[:150]}"
            out.append(("YOUR DEADLINE PASSED" if d < today else "YOUR DEADLINE", msg + ("" if d < today else f" ({between(today, d)} business days left)")))
    return list(dict.fromkeys(out))


# ---------- commands ----------

def prepare(a):
    folder, work = Path(a.folder).resolve(), Path(a.work).resolve()
    if work == folder or folder in work.parents:
        sys.exit("--work must be outside the investigation folder")
    old = petition_files.tracker(folder)
    if old and old.name != REPORT:
        old.rename(folder / REPORT)
        print(f"RENAMED: {old.name} -> {REPORT}")
    elif (folder / petition_files.OLD_TRACKER).exists():
        print(f"TWO TRACKERS: {petition_files.OLD_TRACKER} is still there. Bring over what {REPORT} lacks, and tell the user which one to delete")
    r = subprocess.run([sys.executable, str(HERE / "folder_tools.py"), "scan", str(folder), "--drafts", "--work", str(work)] + (["--ocr"] if a.ocr else []),
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    m = manifest(work)
    src, (doc, rec) = evidence(m), load(folder)
    pics = media(folder, m)
    d = None
    if doc is None:
        print(f"MODE: first run ({REPORT} doesn't exist)")
    elif not rec:
        print(f"MODE: update, but {REPORT} has no record of what it covered. Compare it with every file below")
    else:
        d = compare({s["path"]: s["sha"] for s in src} | pics, before(folder, rec) | recorded(rec, "media"))
        last = re.search(r"^date: (.+)$", rec, re.M)
        print(f"MODE: update (last run {last[1] if last else '?'})")
        if not any(d.values()):
            print("NOTHING NEW in the folder. The calendar still moved: see DEADLINES")
        cites = lambda x: ", ".join(p for p in dict.fromkeys(re.findall(r"^### (P\d+)", section(doc, 3), re.M))
                                    if x in (re.search(rf"^### {p}\b.*?(?=^### |\Z)", section(doc, 3), re.M | re.S) or [""])[0]) or "none"
        for k, label in (("new", "NEW"), ("changed", "CHANGED"), ("removed", "REMOVED")):
            for x in d[k]:
                print(f"{label}: {x}" + ("" if k == "new" else f" (cited in {cites(x)})"))
        for x, y in d["moved"]:
            print(f"MOVED: {x} -> {y} (update the path)")
    fresh = set(d["new"] + d["changed"]) if d else set()
    if data_guide(folder):
        print("\n" + "\n".join(data_note(folder)))
    text, groups, quiet = {s["path"]: text_of(work, s) for s in src}, defaultdict(list), []
    print(f"\nFILES ({len(src)}). The signs are only hints: open every file before deciding what it is")
    for s in src:
        t = text[s["path"]]
        if made_here(s):
            print(f"- {'* ' if s['path'] in fresh else ''}{s['path']}  -> generated here as {made_here(s)}. It isn't filed unless a proof of filing says so")
            continue
        flat = " ".join(t.split())
        signs = [k for k, x in SIGNS.items() if re.search(x, flat, re.I)]
        nos = [x for x in dict.fromkeys(FILING.findall(t)) if sum(c.isdigit() for c in x) >= 6]
        for x in nos:
            groups[solid(x)].append((x, s["path"]))
        look = [x for x in s.get("notes", []) if "LOOK AT THEM" in x]
        if not signs and not nos and not look and s["status"] == "ok":
            quiet.append(s["path"])
            continue
        print(f"- {'* ' if s['path'] in fresh else ''}{s['path']}  -> text/{s['id']}.txt" + (f" [{s['status']}]" if s["status"] != "ok" else "")
              + (f"\n    signs: {', '.join(signs)}" if signs else "") + (f"\n    filing numbers: {', '.join(nos[:8])}" if nos else "")
              + (f"\n    {'; '.join(look)}" if look else ""))
    if quiet:
        print("- no sign of a petition (they may still be annexes): " + "; ".join(quiet))
    pairs = {k: v for k, v in groups.items() if len({p for _, p in v}) > 1}
    if pairs:
        print("\nSAME FILING NUMBER IN SEVERAL FILES (probably one petition)")
        for v in pairs.values():
            print(f"- {v[0][0]}: " + "; ".join(dict.fromkeys(p for _, p in v)))
    look = [x for x in pics if x.lower().rsplit(".", 1)[-1] in ("jpg", "jpeg", "png", "webp", "heic", "tif", "tiff", "gif", "bmp")
            and re.search(r"(?i)petici|radica|respuesta|anexo|captura|pantallazo|screenshot|constancia|sdqs", x)]
    if look:
        print("\nIMAGES THAT MAY PROVE A FILING OR BE AN ANNEX (look at them): " + "; ".join(look))
    bad = [s["path"] for s in src if s["status"] != "ok"] + [f"{x} ({k})" for x, k in m["skipped"] if k not in ("media", "binary", "lockfile", "existing CONTEXT.md", "fact-check report", "software folder", "draft of the story", "petitions tracker", "copy of an annex", posts.KIND)]
    if bad:
        print("\nNO TEXT YET (rerun with --ocr or look at the pages): " + "; ".join(bad))
    if doc:
        print("\nDEADLINES")
        for k, x in clock(doc, a.today):
            print(f"- {k}: {x}")
    return 0


def docx(a):
    """One Word file per draft, unless that petition already exists in any form in the folder"""
    folder, work = Path(a.folder).resolve(), Path(a.work).resolve()
    doc, _ = load(folder)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    raw = (folder / REPORT).read_text("utf-8-sig")
    m = manifest(work)
    src = evidence(m)
    ps = {p[0]: p for p in petitions(doc) if len(p) == 9}
    todo = word_file.drafts(section(doc, 4))
    ours = {}
    for s in src:
        k = made_here(s)
        if k:
            ours.setdefault(k, []).append(s)
    inside = {s["path"]: s["file"] for s in src if "!/" in s["path"]}
    es, made, done = "orrador" in section(doc, 4).split("\n")[0], 0, []
    blind = [s["path"] for s in src if s["status"] != "ok"]
    for d in todo:
        missing = [k for k, v in (("Entidad", d["entity"]), ("Petición", d["body"])) if not v]
        if missing:
            print(f"NOT MADE {d['id']}: the draft has no **{'** or **'.join(missing)}:** field")
            continue
        path, why = None, ""
        for s in ours.get(d["id"], []):
            if word_file.same_entity(d, text_of(work, s)):
                path, why = s["path"], "already made" + ("" if word_file.matches(d, text_of(work, s)) else "; ITS TEXT NO LONGER MATCHES THE DRAFT (edited by hand, or new information arrived): tell the user")
        followed = {f for p in d["refs"] if p in ps and word(ps[p][6], STATUS) != "unfiled" for f in re.findall(r"`([^`]+)`", ps[p][8])}
        if not path:                # another petition to the same entity that already asks for this; the ones being followed up don't count
            for s in src:
                t = " ".join(text_of(work, s).split())
                if s["path"] in followed or not re.search(SIGNS["petition"] + r"|recurso de insistencia|requerimiento", t, re.I):
                    continue
                share = word_file.overlap(d["body"], t)
                # a reply that transcribes it counts too: the petition was filed, and answered
                if share >= 0.6 and word_file.same_entity(d, text_of(work, s)):
                    path, why = s["path"], f"this petition already exists ({share:.0%} of the text is in it)"
                    break
        if not path:
            twin = next((x for x in done if norm(x["entity"]) == norm(d["entity"]) and word_file.overlap(d["body"], " ".join(x["body"])) >= 0.6), None)
            if twin:
                print(f"SKIPPED {d['id']}: repeats {twin['id']}. Merge the two drafts")
                continue
            target = word_file.home(folder, d) / word_file.name(d)
            other = target.relative_to(folder).as_posix() if target.exists() else ""
            if other:               # another petition to the same institution, about something else
                target = target.with_name(f"{target.stem}-{d['id']}.docx")
            path = target.relative_to(folder).as_posix()
            if target.exists():
                why = "a file with that name already exists"
            else:
                marks = word_file.build(d, target, a.today)
                made += 1
                near = [f"{q[0]} ({q[6]}) {q[8]}" for q in ps.values() if q[0] not in d["refs"] and "`" in q[8]
                        and norm(q[1]) in (norm(d["short"]), norm(d["entity"]))] + ([other] if other else [])
                if near:
                    print(f"SAME INSTITUTION as {d['id']}: {'; '.join(near)}. Judging by the wording, they ask for something else. Read them; if one is the same petition, delete the new one")
                print(f"MADE {d['id']}: {path}" + (f". Highlighted, to be filled in before filing: {', '.join(dict.fromkeys(marks))}" if marks else ""))
        if why:
            print(f"SKIPPED {d['id']}: {why}: {path}")
        here = folder / path
        if petition_files.marker(here) == d["id"] and here.parent == word_file.home(folder, d):
            copied, bad = word_file.copy_annexes(d, folder, here.parent, inside)
            for x in copied:
                print(f"  annex copied: {x}")
            for x in bad:
                print(f"  ANNEX MISSING: {x}")
        done.append(d)
        label = "Documento" if es else "Document"
        where, clash = word_file.portal(d)
        if clash:
            print(f"  WHICH ENTITY? {d['id']}: {clash}. Correct the draft")
        print(f"  file {d['id']} in Bogotá te escucha as: {where['name']}" if where else f"  {d['id']}: {d['entity']} ISN'T IN BOGOTÁ TE ESCUCHA. See section 2 of references/bogota-te-escucha.md")
        portal = f"- {'Radicar en' if es else 'File at'}: Bogotá te escucha, {where['name']}\n" if where else ""
        head = re.search(rf"^### {d['id']}\b.*\n(?:- (?:Documento|Document): .*\n)?(?:- (?:Radicar en|File at): Bogotá te escucha, .*\n)?", raw, re.M)
        raw = raw[:head.start()] + head[0].splitlines()[0] + f"\n- {label}: `{path}`\n{portal}" + raw[head.end():]
    (folder / REPORT).write_text(raw, "utf-8")
    if blind:
        print("NOT COMPARED, because they have no text (they could be the same petition): " + "; ".join(blind))
    if made:                        # so that check and stamp know the new files
        subprocess.run([sys.executable, str(HERE / "folder_tools.py"), "scan", str(folder), "--drafts", "--work", str(work)] + (["--ocr"] if a.ocr else []), capture_output=True, check=True)
    print(f"{made} made, {len(todo) - made} not made")
    return 0


def deadline(a):
    n = a.days or TERMS[a.type]
    d, skipped = add_days(a.start, n)
    print(f"{d} ({n} business days from {a.start}" + (f", a non-business day, so counted from the next one" if not business(a.start) else "") + ")"
          + (". Holidays skipped: " + ", ".join(map(str, skipped)) if skipped else ""))
    if not a.days and n == TERMS["documents"]:
        print(f"Follow up after: {follow_up(a.start)} ({TERMS['general']} business days; a courtesy, the legal term is the date above)")
    if not a.days:
        print(f"If the entity extends it, at most: {add_days(a.start, 2 * n)[0]}")
    return 0


def status(a):
    doc, _ = load(a.folder)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    print(f"As of {a.today}")
    for k, x in clock(doc, a.today) or [("OK", "no deadline is running")]:
        print(f"- {k}: {x}")
    return 0


def check(a):
    folder = Path(a.folder).resolve()
    m = manifest(a.work)
    doc, rec = load(folder)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    src = evidence(m)
    text = {s["path"]: text_of(a.work, s) for s in src}
    ours = {s["path"] for s in src if made_here(s)}       # our own drafts can't confirm a quote or a filing number
    flat, glued = {p: norm(t) for p, t in text.items() if p not in ours}, {p: solid(t) for p, t in text.items() if p not in ours}
    pics, blind = media(folder, m), {s["path"] for s in src if s["status"] != "ok"}
    every = set(text) | set(pics) | {c for s in src for c in s["copies"]}
    fail, look = [], []
    for n in range(1, 8):
        if not section(doc, n):
            fail.append(f"section {n} is missing")
    ps, qs = petitions(doc), questions(doc)
    if not ps:
        fail.append("section 2 has no petition rows (| P01 | ...)")
    pid = [p[0] for p in ps]
    for x in {x for x in pid if pid.count(x) > 1} | {q[0] for q in qs if [r[0] for r in qs].count(q[0]) > 1}:
        fail.append(f"{x} is repeated")
    for p in ps:
        if len(p) != 9:
            fail.append(f"{p[0]}: the row has {len(p)} columns, not 9")
            continue
        i, st, kind, got, due = p[0], word(p[6], STATUS), word(p[4], TERMS), day(p[3]), day(p[5])
        if not st:
            fail.append(f"{i}: unknown status '{p[6]}'")
        if st == "unfiled":
            if due:
                fail.append(f"{i}: it isn't filed, so no term is running")
            continue
        no = re.sub(r"\[.*?\]", "", p[2]).strip("` —-")
        for x in re.split(r"\s*[;,]\s*", no) if no else []:
            if x and not any(solid(x) in g for g in glued.values()):
                (look if pics or blind else fail).append(f"{i}: filing number {x} isn't in the text of any file" + (" (is it in an image or a scan?)" if pics or blind else ""))
        if not no and "[" not in p[2]:
            fail.append(f"{i}: no filing number and no mark saying it is missing")
        if not kind and "[" not in p[4]:
            fail.append(f"{i}: unknown type '{p[4]}'")
        if got and kind:
            exp, top = add_days(got, kind)[0], add_days(got, 2 * kind)[0]
            if due is None:
                fail.append(f"{i}: received {got}, so the due date can be computed: {exp}")
            elif due != exp:
                if re.search(r"(?i)exten|pr[oó]rrog", p[5]):
                    if due > top:
                        look.append(f"{i}: extended to {due}, beyond the legal maximum of {top}. Say so in section 3")
                else:
                    fail.append(f"{i}: due {due}, but {kind} business days from {got} is {exp}. If the entity extended it, write 'extended' / 'prórroga'")
        elif not got and "[" not in p[3]:
            fail.append(f"{i}: no reception date and no mark")
        if due and st == "term" and due < a.today:
            fail.append(f"{i}: it was due {due}, so it is overdue")
        if due and st == "overdue" and due >= a.today:
            fail.append(f"{i}: it isn't overdue until {due} has passed")
        if st in ("full", "part", "refused") and not day(p[7]):
            fail.append(f"{i}: answered, but without the date of the answer")
        if due and day(p[7]) and day(p[7]) > due and not re.search(r"(?i)\blate\b|tard[eí]|fuera de t[eé]rmino|extempor", p[7] + section(doc, 3)):
            look.append(f"{i}: answered {day(p[7])}, after {due}. Say that it was late")
        if not re.findall(r"`([^`]+)`", p[8]):
            fail.append(f"{i}: the Files column must give the paths in `backticks`")
        mine = [q for q in qs if q[0].startswith(i + ".")]
        if not mine:
            fail.append(f"{i}: section 3 has no question rows")
        v = {word(q[2], VERDICT) for q in mine if len(q) > 2}
        if st == "full" and v & (OPEN | {"wait"}):
            fail.append(f"{i}: marked as answered in full, but some questions aren't")
        if st in ("part", "refused") and mine and not v & OPEN:
            look.append(f"{i}: status '{p[6]}', but no question is open")
        if st == "overdue" and "wait" in v:
            fail.append(f"{i}: the term is over, so its questions are 'no answer', not 'pending'")
        listed = max([len(re.findall(r"(?m)^\s*(?:\d{1,2}(?:\.\d{1,2})*[.)\-]|[a-z]\))\s+\S", text.get(x, ""))) for x in re.findall(r"`([^`]+)`", p[8])
                      if re.search(SIGNS["petition"], " ".join(text.get(x, "").split()), re.I) and not re.search(SIGNS["reply"], " ".join(text.get(x, "").split()), re.I)] or [0])
        if listed > len(mine):
            look.append(f"{i}: the petition seems to have {listed} numbered items and there are {len(mine)} rows. Is a question missing?")
    for q in qs:
        if len(q) != 6:
            fail.append(f"{q[0]}: the row has {len(q)} columns, not 6")
            continue
        v = word(q[2], VERDICT)
        if q[0].split(".")[0] not in pid:
            fail.append(f"{q[0]}: its petition isn't in section 2")
        if not v:
            fail.append(f"{q[0]}: unknown verdict '{q[2]}'")
        cited = re.findall(r"`([^`]+)`", q[4])
        if v in ("ok", "partial", "evaded", "refused", "absent", "moved") and not cited:
            fail.append(f"{q[0]}: '{q[2]}' needs the file it rests on, in `backticks`")
        if v in OPEN and not q[5].strip(" —-"):
            fail.append(f"{q[0]}: '{q[2]}' without saying what is missing")
        if v in OPEN and not re.search(rf"\b{re.escape(q[0])}\b", section(doc, 4)):
            fail.append(f"{q[0]}: '{q[2]}', but section 4 neither drafts a follow-up for it nor says why not")
        if v in ("evaded", "partial", "refused") and not QUOTE.search(q[3]):
            look.append(f"{q[0]}: '{q[2]}' without a quote of what the entity said")
        for z in QUOTE.findall(q[3]):
            z = z[0] or z[1]
            where = [c for c in cited if c in flat]
            bits = [w for w in map(norm, re.split(r"\[[^\]]*\]|\(?(?:\.\.\.|…)\)?", z)) if w]
            if where and not any(all(b in flat[c] for b in bits) for c in where):
                (look if any(c in blind for c in where) else fail).append(f"{q[0]}: this quote isn't in {', '.join(where)}: “{z[:80]}”")
    for z in QUOTE.findall(section(doc, 4)):        # what a draft quotes will be filed
        z = z[0] or z[1]
        bits = [w for w in map(norm, re.split(r"\[[^\]]*\]|\(?(?:\.\.\.|…)\)?", z)) if w]
        if len(norm(z).split()) >= 3 and not any(all(b in f for b in bits) for f in flat.values()):
            (look if blind else fail).append(f"section 4 quotes something that isn't in any file: “{z[:80]}”")
    for x in word_file.drafts(section(doc, 4)):
        if word_file.portal(x)[1]:
            fail.append(f"{x['id']}: {word_file.portal(x)[1]}")
        body = re.search(rf"^### {x['id']}\b.*?(?=^###? |\Z)", section(doc, 4), re.M | re.S)[0]
        where = re.search(r"^- Document(?:o)?: `([^`]+)`", body, re.M)
        if not where:
            fail.append(f"{x['id']} has no Word file: run docx")
        elif where[1] not in every:
            fail.append(f"{x['id']}: its Word file isn't in the folder: {where[1]}. Run prepare and docx again")
        elif where[1] in ours and not word_file.matches(x, text[where[1]]):
            look.append(f"{x['id']}: the draft and its Word file no longer say the same. Tell the user which one is right: {where[1]}")
        for y in x["annexes"]:
            for z in word_file.PATH.findall(y):
                if z not in every and "!/" not in z:
                    fail.append(f"{x['id']}: this annex isn't in the folder: {z}")
            if not word_file.PATH.search(y) and not re.match(r"(?i)^\W*(ninguno|none|no aplica)", y):
                look.append(f"{x['id']}: annex without a file: {y[:70]}")
    count = lambda k: len([q for q in qs if len(q) > 2 and k(word(q[2], VERDICT))])
    head = doc.split("\n## ")[0]
    for rx, n, what in ((r"(\d+) (?:petitions|peticiones)", len(ps), "petitions"), (r"(\d+) (?:questions|preguntas)", len(qs), "questions"),
                        (r"(\d+) (?:answered|respondidas?)", count(lambda v: v in ("ok", "absent")), "answered (including \"doesn't exist\")"),
                        (r"(\d+) (?:open|abiertas?)", count(lambda v: v not in ("ok", "absent")), "open")):
        x = re.search(rx, head)
        if x and int(x[1]) != n:
            fail.append(f"the header says {x[0]}, but the tables have {n} {what}")
    for x in dict.fromkeys(x for n in (2, 3) for x in re.findall(r"`([^`\n]+\.\w{2,5})`", section(doc, n))):
        plan = x.lower() == "plan.md" and f"`{x}`" not in section(doc, 3) and all(word(q[6], STATUS) == "unfiled" for q in ps if len(q) == 9 and f"`{x}`" in q[8])
        if plan or x.lower().endswith(".zip") and (folder / x).is_file():      # a proposal of the plan, or the ZIP itself and not a file in it
            continue
        if x not in every and not re.search(r"(?i)not received|no recibido|falta|missing|removed|retirad", next((l for l in doc.splitlines() if f"`{x}`" in l), "")):
            fail.append(f"cited file that isn't in the folder: {x}")
    old = compare({s["path"]: s["sha"] for s in src} | pics, before(folder, rec) | recorded(rec, "media")) if rec else None
    log = section(doc, 7)
    if old:
        for k in ("new", "changed", "removed"):
            fail += [f"{k} file missing from the update log: {x}" for x in old[k] if x not in log and not (k == "new" and x in ours)]
        for x in recorded(rec, "row"):
            if x not in pid and x not in [q[0] for q in qs] and x not in log:
                fail.append(f"{x} disappeared without a line in the log")
    for x in dict.fromkeys(re.findall(r"(?i)(?:c\.?\s?c\.?|c[eé]dula)[^\n\d]{0,25}\d[\d.]{6,}|(?<!\d)3\d{2}[ -]?\d{3}[ -]?\d{4}(?!\d)", doc)):
        look.append(f"personal data? '{x.strip()}' (use a placeholder)")
    used = " ".join(x for n in (2, 3, 4, 6, 7) for x in [section(doc, n)])
    for s in src:
        if s["path"] not in used and re.search("|".join(SIGNS[k] for k in ("petition", "reply", "filing proof")), " ".join(text[s["path"]].split()), re.I):
            look.append(f"looks like a petition or a reply and isn't mentioned: {s['path']}")
    print(f"{len(ps)} petitions, {len(qs)} questions")
    print("FAIL\n" + "\n".join(f"- {x}" for x in fail) if fail else "PASS")
    if look:
        print("REVIEW\n" + "\n".join(f"- {x}" for x in look))
    for k, x in clock(doc, a.today):
        print(f"{k}: {x}")
    return 1 if fail else 0


def stamp(a):
    folder = Path(a.folder).resolve()
    m = manifest(a.work)
    doc, _ = load(folder)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    out = [f"made {s['path']}" for s in evidence(m) if made_here(s)] + [f"file {s['sha']} {s['path']}" for s in evidence(m)] + [f"media {h} {x}" for x, h in media(folder, m).items()] + \
        [f"row - {r[0]}" for r in petitions(doc) + questions(doc)]
    (folder / REPORT).write_text(f"{doc.rstrip()}\n\n<!-- investigation-petitions record: what the last run covered. Don't edit; the next run uses it.\n"
                                 f"date: {a.today}\n" + "\n".join(out) + "\n-->\n", "utf-8")
    print(f"recorded {len(evidence(m))} files and {len(petitions(doc))} petitions in {REPORT}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    date = dt.date.fromisoformat
    bogota = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).date()
    for c in ("prepare", "deadline", "status", "docx", "check", "stamp"):
        p = sub.add_parser(c)
        if c == "deadline":
            p.add_argument("--from", dest="start", type=date, required=True)
            g = p.add_mutually_exclusive_group(required=True)
            g.add_argument("--type", choices=TERMS)
            g.add_argument("--days", type=int)
            continue
        p.add_argument("folder")
        p.add_argument("--today", type=date, default=bogota)
        if c != "status":
            p.add_argument("--work", required=True)
        if c in ("prepare", "docx"):
            p.add_argument("--ocr", action="store_true")
    a = ap.parse_args()
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    sys.exit({"prepare": prepare, "deadline": deadline, "status": status, "docx": docx, "check": check, "stamp": stamp}[a.cmd](a))
