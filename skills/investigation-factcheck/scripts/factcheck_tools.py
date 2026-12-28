#!/usr/bin/env python3
"""Helper for the investigation-factcheck skill. Verdicts are yours; this lists, searches and verifies.

  prepare <folder> --work <dir> [--ocr]   extract every source, split the draft into sentences to check, say what changed
  find    --work <dir> [--in S03] [--rows N] <terms>...   search the originals (ignores accents, case and 1.234 / 1,234)
  check   <folder> --work <dir>           is every checkable line covered, and does each row's evidence exist in its source?
  stamp   <folder> --work <dir>           last step: record in the report what it was checked against

In the folder, stamp writes only the hidden block at the end of the report, and prepare only renames a report that has the old name.
folder_tools.py, beside this file, is the reader of investigation-context, so the source IDs match CONTEXT.md.
"""
import argparse, csv, datetime, hashlib, json, re, signal, subprocess, sys, unicodedata
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import post_files as posts
import guide_files as guides
import interview_files as interviews
import petition_files as petitions

PLAN, CONTEXT, DRAFT, REPORT = "PLAN.md", "CONTEXT.md", "DRAFT.md", "FACTCHECK.md"
OLD_REPORT = "investigation-factcheck.md"      # its name before; prepare renames it
NOT_EVIDENCE = {PLAN.lower(), "investigation-plan.md", CONTEXT.lower(), DRAFT.lower(), "investigation-draft.md", REPORT.lower(), OLD_REPORT} | petitions.TRACKERS
VERDICTS = {"supported": "supported", "respaldada": "supported", "respaldado": "supported",
            "weak": "weak", "débil": "weak", "debil": "weak",
            "contradicted": "contradicted", "contradicha": "contradicted", "contradicho": "contradicted",
            "unsupported": "unsupported", "sin respaldo": "unsupported"}
DRAFT_RECORD = re.compile(r"\n*<!-- investigation-draft record\b.*?-->\s*", re.S)
RECORD = re.compile(r"\n*<!-- investigation-factcheck record\b.*?-->\s*", re.S)
QUOTE = re.compile(r"“([^”]+)”|«([^»]+)»|\"([^\"\n]+)\"")
NUM = re.compile(r"(?<![\w.,])\d[\d.,]*\d|(?<![\w.,])\d")
MARK = re.compile(r"\[(?:POR REPORTEAR|POR CONFIRMAR|VISUAL)[^\]]*\]")
ABBR = re.compile(r"(?i)(?:\b(?:art|arts|no|nro|núm|num|dr|dra|sr|sra|ing|p|pp|pág|págs|aprox|etc|cra|cl|av|vs|ltda|cía|inc)|\b[A-ZÁÉÍÓÚÑ]|\bS\.A(?:\.S)?|E\.S\.P)\.$")
FIRM = re.compile(r"(?i)\b(s\.?\s?a\.?\s?s|s\.\s?a|e\.\s?s\.\s?p|ltda|consorcio|uni[oó]n temporal|fundaci[oó]n|corporaci[oó]n)\b")
WORD = r"[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñü.&-]*"
NAME = re.compile(rf"\b{WORD}(?:\s+(?:(?:de|del|la|las|los|el|y|e|of|and|the)\s+){{0,2}}{WORD})+|\b[A-ZÁÉÍÓÚÑ]{{2,}}\b")


def h8(s):
    return hashlib.sha256(s.encode() if isinstance(s, str) else s).hexdigest()[:8]


def norm(s):
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"(?<=\d)[.,](?=\d{3}(?!\d))", "", s)      # 1.234 and 1,234 -> 1234
    return " ".join(re.sub(r"[^\w]+", " ", s).split())


def key(x):
    return re.sub(r"[.,]", "", x).lstrip("0")


def nums(s):
    """Figures of two or more digits, or with decimals, outside [brackets]."""
    s = re.sub(r"\[[^\]]*\]|\bS\d{2,}\b|\bpp?\.\s*\d{1,3}\b(?:\s*(?:[-–,]|y|and)\s*\d{1,3}\b)*", " ", s)       # IDs and page numbers aren't figures
    return [x for x in NUM.findall(s) if len(key(x)) >= 2]


def figures(t):
    return {key(x) for x in NUM.findall(t)} | {x.lstrip("0") for x in re.findall(r"\d+", t)} | {key(x) for x in re.findall(r"\d+[.,]\d+", t)}


def ids(s):
    return list(dict.fromkeys(re.findall(r"\bS\d{2,}\b", s)))


def pieces(q):
    return [w for w in map(norm, re.split(r"\[[^\]]*\]|\(?(?:\.\.\.|…)\)?", q)) if w]


def cells(line):
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def section(doc, n):
    m = re.search(rf"^## {n}\b.*?(?=^## |\Z)", doc, re.M | re.S)
    return m[0] if m else ""


def draft_text(folder, name=None):
    return DRAFT_RECORD.sub("\n", (Path(name) if name else folder / DRAFT).read_text("utf-8-sig")).rstrip() + "\n"


def units(doc):
    """[(line, section, sentence, sources of that sentence or of its paragraph)] for everything a reader could take as fact.
    A draft made by investigation-draft is checked in sections 1 to 4; 5 to 8 are working notes. Any other draft, whole."""
    lines, out = doc.splitlines(), []
    numbered = all(re.search(rf"^## {n}\b", doc, re.M) for n in (1, 2, 3))
    sec, para, table_ids = "0", [], []

    def flush():
        nonlocal para, table_ids
        if not para:
            return
        text, starts = "", []
        for n, l in para:
            starts.append((len(text), n))
            text += l.strip() + " "
        whole, pos, start = ids(" ".join(re.findall(r"\[[^\]]*\]", text))), 0, 0
        cuts = []
        for m in re.finditer(r"[.!?…][”»\")*]*(?:\s*\[[^\]]*\])*\s+(?=[¿¡“«\"(*]*[A-ZÁÉÍÓÚÑ\d])", text):
            head = text[start:m.start() + 1].rstrip()
            if text[m.start()] == "." and ABBR.search(head):
                continue
            cuts.append((start, m.end()))
            start = m.end()
        cuts.append((start, len(text)))
        for a, b in cuts:
            s = text[a:b].strip()
            if re.sub(r"[\W_]", "", MARK.sub("", re.sub(r"\[(?:S\d|calc|media)[^\]]*\]", "", s))):
                n = [n for at, n in starts if at <= a][-1]
                out.append((n, sec, s, ids(" ".join(re.findall(r"\[[^\]]*\]", s))) or whole))
        table_ids, para = whole, []

    fence = comment = False
    for n, l in enumerate(lines, 1):
        s = l.strip()
        if s.startswith("```"):
            flush(); fence = not fence; continue
        if s.startswith("<!--"):
            comment = "-->" not in s; flush(); continue
        if comment:
            comment = "-->" not in s; continue
        m = re.match(r"## (\d)\b", l)
        if m:
            flush(); sec = m[1]; continue
        if fence or (numbered and sec in "5678"):
            flush(); continue
        if not s or s.startswith("> ") and n < 12 or re.match(r"^\|?[\s:|-]+$", s):
            flush(); continue
        if s.startswith("|"):
            flush()
            nxt = lines[n].strip() if n < len(lines) else ""
            if not re.match(r"^\|[\s:|-]+$", nxt):       # not a header row
                out.append((n, sec, s, ids(s) or table_ids))
        elif s.startswith("#"):
            flush()
            t = s.lstrip("# ")
            if not (numbered and sec == "4" and len(t.split()) < 3):
                out.append((n, sec, "(heading) " + t, []))
        elif re.match(r"^([-*+]|\d+[.)])\s", s):
            flush(); para = [(n, s)]
        else:
            para.append((n, l))
    flush()
    return out


def manifest(work):
    f = Path(work) / "manifest.json"
    if not f.exists():
        sys.exit("run prepare first (no manifest in --work)")
    m = json.loads(f.read_text("utf-8"))
    return m, {s["id"]: s for s in m["sources"]}


def evidence(s):
    return not s.get("draft") and Path(s["path"]).name.lower() not in NOT_EVIDENCE


def source_text(work, s):
    """Text of a source. Large tables are only profiled by the reader, so add their rows."""
    f = Path(work) / "text" / f"{s['id']}.txt"
    t = f.read_text("utf-8") if f.exists() else ""
    rows, p = Path(work) / "text" / f"{s['id']}.rows.txt", Path(s["file"])
    if s["ext"] in ("csv", "tsv", "xlsx", "xlsm") and p.exists():
        if not rows.exists():
            out = []
            try:
                if s["ext"] in ("csv", "tsv"):
                    raw = p.read_bytes()
                    try:
                        raw = raw.decode("utf-8-sig")
                    except UnicodeDecodeError:
                        raw = raw.decode("cp1252", "replace")
                    out = [f"--- row {i} ---\n{l}" for i, l in enumerate(raw.splitlines(), 1)]
                else:
                    import openpyxl
                    for ws in openpyxl.load_workbook(p, read_only=True, data_only=True):
                        out += [f"--- sheet {ws.title}, row {i} ---\n" + " | ".join("" if c is None else str(c) for c in r)
                                for i, r in enumerate(ws.iter_rows(values_only=True), 1) if any(c is not None for c in r)]
            except Exception as e:
                out = [f"(rows not readable: {e})"]
            rows.write_text("\n".join(out), "utf-8")
        t += "\n" + rows.read_text("utf-8")
    return t


def record(folder):
    """Previous report: (text, {path: sha}, {line: sha of the draft line})"""
    f = folder / REPORT
    if not f.exists():
        return None, {}, {}
    doc = f.read_text("utf-8-sig")
    m = RECORD.search(doc)
    rec = m[0] if m else ""
    return RECORD.sub("\n", doc), dict((l[14:], l[5:13]) for l in rec.splitlines() if re.match(r"file [0-9a-f]{8} \S", l)), \
        {int(x[1]): x[2] for x in re.finditer(r"^line (\d+) ([0-9a-f]{8})$", rec, re.M)}


def media(folder, m):
    """{path: sha} of photos, audio and video; inside a ZIP only the path is known"""
    return {x: h8((folder / x).read_bytes()) if (folder / x).is_file() else "--------" for x, k in m["skipped"] if k == "media"}


def compare(folder, m, src, text):
    """What is new in the evidence since the report whose full text is given; None if it has no record."""
    rec = RECORD.search(text)
    if not rec:
        return None
    got = lambda kind: {l.split(" ", 2)[2]: l.split(" ", 2)[1] for l in rec[0].splitlines() if re.match(rf"{kind} \S+ \S", l)}
    was, sid = got("file"), got("id")
    now, new_id = {s["path"]: s["sha"] for s in src.values() if evidence(s)}, {s["path"]: s["id"] for s in src.values()}
    was_m, now_m = got("media"), media(folder, m)
    d = {k: [] for k in ("new", "changed", "removed", "moved", "renumbered", "new media", "removed media")}
    left = [x for x in was if x not in now]
    for x, h in now.items():
        if x in was:
            if was[x] != h:
                d["changed"].append(x)
        else:
            src_of = next((y for y in left if was[y] == h), None)
            if src_of:
                left.remove(src_of)
                d["moved"].append((src_of, x))
            elif h not in was.values():
                d["new"].append(x)
    d["removed"] = left
    pairs = [(x, x) for x in now if x in was] + d["moved"]
    d["renumbered"] = [(sid[a], new_id[b]) for a, b in pairs if a in sid and sid[a] != new_id[b]]
    d["new media"] = [x for x, h in now_m.items() if was_m.get(x) != h and (x in was_m or h == "--------" or h not in was_m.values())]
    d["removed media"] = [x for x, h in was_m.items() if x not in now_m and (h == "--------" or h not in now_m.values())]
    d["old id"], d["id"] = sid, new_id
    return d


def ledger(doc):
    rows = []
    for l in section(doc, 4).splitlines():
        if re.match(r"^\s*\|\s*\**C\d+", l):
            c = cells(l)
            if len(c) == 7:
                rows.append(dict(zip(("id", "line", "claim", "verdict", "source", "says", "affects"), c), raw=l))
            else:
                rows.append({"id": c[0], "bad": len(c)})
    return rows


def row_lines(r):
    out = []
    for a, b in re.findall(r"(\d+)(?:\s*[-–]\s*(\d+))?", r["line"]):
        out += range(int(a), int(b or a) + 1)
    return out


def prepare(a):
    folder, work = Path(a.folder).resolve(), Path(a.work).resolve()
    if work == folder or folder in work.parents:
        sys.exit("--work must be outside the investigation folder")
    dpath = Path(a.draft) if a.draft else folder / DRAFT
    if not dpath.exists():
        sys.exit(f"missing: {dpath}. Nothing to check; write it first (investigation-draft), or pass --draft")
    if (folder / OLD_REPORT).exists():
        if (folder / REPORT).exists():
            print(f"TWO REPORTS: {REPORT} is the one in use; {OLD_REPORT} is an older one. Tell the user, and don't delete it")
        else:
            (folder / OLD_REPORT).rename(folder / REPORT)
            print(f"RENAMED: {OLD_REPORT} -> {REPORT}, same content")
    r = subprocess.run([sys.executable, str(HERE / "folder_tools.py"), "scan", str(folder), "--work", str(work)] + (["--ocr"] if a.ocr else []),
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit("scan failed:\n" + r.stdout + r.stderr)
    for f in (work / "text").glob("*.rows.txt"):
        f.unlink()
    m, src = manifest(work)
    full = dpath.read_text("utf-8-sig")
    doc = draft_text(folder, a.draft)
    us = units(doc)

    (work / "sentences.md").write_text("\n".join(f"L{n} §{s} [{', '.join(i) or 'NO SOURCE'}] {t}" for n, s, t, i in us) + "\n", "utf-8")

    # the draft under any other name, and exports or old versions of it, must not confirm the draft
    said = {norm(t) for _, _, t, _ in us if len(t.split()) >= 6}
    for s in src.values():
        if evidence(s):
            t = f" {norm(source_text(work, s))} "
            same = sum(f" {x} " in t for x in said)
            s["draft"] = Path(s["file"]).resolve() == dpath.resolve() or (len(said) >= 3 and same >= 0.5 * len(said))
    (work / "manifest.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), "utf-8")
    ev = [s for s in src.values() if evidence(s)]
    print(f"DRAFT: {dpath.name}, {len(us)} sentences, headings and table rows to check. Fingerprint {h8(doc)}")
    print(f"EVIDENCE: {len(ev)} files, text in {work}/text/S##.txt" + ("" if (folder / CONTEXT).exists() else ". No CONTEXT.md: these IDs may not match the draft's citations; check the draft's source table"))
    for s in ev:
        note = "" if s["status"] == "ok" else f"  <- {s['status'].upper()}: look at the original yourself"
        note += "".join(f"  <- {x}" for x in s.get("notes", []) if "LOOK AT THEM" in x)
        print(f"  {s['id']} {s['path']}" + (f" ({s['change']} since CONTEXT.md)" if s["change"] != "unchanged" and (folder / CONTEXT).exists() else "") + note)
    print("NOT EVIDENCE (generated or planning files): " + (", ".join(f"{s['id']} {s['path']}" for s in src.values() if not evidence(s)) or "none"))
    out = [f"{k}: {x}" for x, k in m["skipped"] if k not in ("binary", "lockfile", "software folder", "existing CONTEXT.md", "fact-check report", "petitions tracker", "petition not filed yet", "copy of an annex", interviews.KIND, guides.KIND, posts.KIND, "draft of the story")]
    if out:
        print("NOT READ BY THIS SCRIPT:\n" + "\n".join("  " + x for x in out))
    for x in petitions.summary(folder) + interviews.summary(folder) + guides.summary(folder):
        print(x)
    twins = defaultdict(list)
    for s in ev:
        if s.get("texthash"):
            twins[s["texthash"]].append(s["id"])
    for g in twins.values():
        if len(g) > 1:
            print("SAME TEXT, count as one source: " + " = ".join(g))

    rec = DRAFT_RECORD.search(full)
    if rec:
        was = dict((l[9:], l[:8]) for l in rec[0].splitlines() if re.match(r"[0-9a-f]{8} \S", l))
        late = [s["path"] for s in ev if "!/" not in s["path"] and was.get(s["path"]) != s["sha"] and s["sha"] not in was.values()]
        if late:
            print("EVIDENCE NEWER THAN THE DRAFT (the draft ignores it; it may contradict something):\n" + "\n".join("  " + x for x in late))
    cited = {x for u in us for x in u[3]}
    if cited - set(src):
        print("CITED IN THE DRAFT BUT NOT IN THE FOLDER: " + ", ".join(sorted(cited - set(src))))

    names = defaultdict(list)
    for n, _, s, _ in us:
        for x in NAME.findall(re.sub(r"\[[^\]]*\]|\(heading\)", " ", s)):
            if n not in names[x.rstrip(".")]:
                names[x.rstrip(".")].append(n)
    print("POSSIBLE NAMES OF PEOPLE AND ENTITIES (rough; lines):")
    for x, l in sorted(names.items(), key=lambda t: (-len(t[1]), t[0])):
        print(f"  {x}: {', '.join(map(str, l))}")
    marks = [(n, x) for n, l in enumerate(doc.splitlines(), 1) for x in re.findall(r"\[POR (?:REPORTEAR|CONFIRMAR)[^\]]*\]", l) if not l.startswith(">")]
    print(f"ALREADY MARKED AS PENDING BY THE DRAFT: {len(marks)}")
    for n, x in marks:
        print(f"  L{n} {x}")

    print(f"SENTENCES: {work}/sentences.md")

    (work / "previous.md").unlink(missing_ok=True)
    old, files, lines = record(folder)
    if old is not None:
        rows = ledger(old)
        print(f"\nRERUN: {REPORT} exists with {len(rows)} claims.")
        full_old = (folder / REPORT).read_text("utf-8-sig")
        (work / "previous.md").write_text(full_old, "utf-8")
        d = compare(folder, m, src, full_old)
        if d:
            rest = lambda i: "not recorded by this older report; look for them in the ledger" if not i else ", ".join(r["id"] for r in rows if "bad" not in r and i and i in ids(r["source"])) or "none"
            for x in d["new"]:
                print(f"  NEW FILE {d['id'][x]} {x}: read it whole and test every claim against it")
            for x in d["changed"]:
                print(f"  CHANGED FILE {d['id'][x]} {x}: read it again. Claims that rest on it: {rest(d['old id'].get(x))}")
            for x in d["removed"]:
                print(f"  REMOVED FILE {d['old id'].get(x, '')} {x}. Claims that rested on it: {rest(d['old id'].get(x))}")
            for x, y in d["moved"]:
                print(f"  moved, same content: {x} -> {y}")
            for x in d["new media"]:
                print(f"  NEW OR CHANGED MEDIA {x}")
            for x in d["removed media"]:
                print(f"  REMOVED MEDIA {x}")
            if d["renumbered"]:
                print("  SOURCE IDs THAT CHANGED (update them in the ledger, all at once): " + ", ".join(f"{x} -> {y}" for x, y in d["renumbered"]))
            new = defaultdict(list)
            for n, l in enumerate(doc.splitlines(), 1):
                new[h8(l.strip())].append(n)
            to = {}
            for n, sha in sorted(lines.items()):
                if new.get(sha):
                    to[n] = new[sha].pop(0)
            same = {to[n] for n in to}
            stay = [r for r in rows if "bad" not in r and row_lines(r) and all(x in to for x in row_lines(r))]
            print(f"  claims on lines that didn't change: {len(stay)}")
            text_same = len(stay) == len(rows) and all(u[0] in same for u in us)
            news = any(d[k] for k in ("new", "changed", "removed", "new media", "removed media"))
            was = re.search(r"^interviews (\w+)$", RECORD.search(full_old)[0], re.M)
            if interviews.code(folder) != (was[1] if was else ""):
                news = True
                print("  INTERVIEWS.md IS NEW OR CHANGED: conditions, basis or contradictions may affect the claims that rest on a transcript")
            was = dict(re.findall(r"^guide (\S+) (\w+)$", RECORD.search(full_old)[0], re.M))
            now = guides.codes(folder)
            for x in sorted({*was, *now}):
                if was.get(x) != now.get(x):
                    news = True
                    print(f"  {x} IS NEW, CHANGED OR GONE: {guides.SAY.get(x, 'what it says')} may affect the claims that rest on its sources")
            print("  " + ("NOTHING NEW: same draft, same files" if text_same and not news else
                          f"TO DO: draft {'unchanged' if text_same else 'CHANGED'}, evidence {'CHANGED' if news else 'unchanged'}"))
            moved = [f"{r['id']} L{r['line']} -> L{', '.join(str(to[x]) for x in row_lines(r))}" for r in stay if any(to[x] != x for x in row_lines(r))]
            if moved:
                print("  same text, new line number: " + "; ".join(moved))
            print("  claims whose line changed or disappeared: " + (", ".join(r["id"] for r in rows if r not in stay) or "none"))
            print("  lines to check as new: " + (", ".join(f"L{n}" for n in dict.fromkeys(u[0] for u in us) if n not in same) or "none"))
        else:
            print("  It has no record, so check everything again and keep its IDs.")
    return 0


def find(a):
    m, src = manifest(a.work)
    want = [norm(t) for t in a.terms]
    hits = 0
    for s in src.values():
        if not evidence(s) or (a.source and s["id"] not in a.source.split(",")):
            continue
        loc, n, window = "", 0, []
        shown = set()
        full = source_text(a.work, s)
        by_row = Path(a.work) / "text" / f"{s['id']}.rows.txt"
        lines = (by_row.read_text("utf-8") if by_row.exists() else full).splitlines()
        for i, l in enumerate(lines):
            k = re.match(r"^\s*(?:\[((?:p\.|page|slide|sheet) ?[^\]]*)\]\s*$|--- ((?:row|sheet) .*) ---$)", l)
            if k:
                loc = k[1] or k[2]
                window = []
                continue
            window = (window + [(i, l)])[-3:]
            w = " ".join(x for _, x in window)
            t = f" {norm(w)} "
            if all((f" {x} " if x.isdigit() else x) in t for x in want) and not shown & {j for j, _ in window}:
                shown |= {j for j, _ in window}
                n += 1
                if n <= a.rows:
                    print(f"{s['id']} {s['path']}" + (f", {loc}" if loc else f", line {i + 1}") + f": {' '.join(w.split())[:400]}")
        if n > a.rows:
            print(f"  ... {n - a.rows} more in {s['id']}")
        hits += n
    blind = [f"{s['id']} {s['path']}" for s in src.values() if evidence(s) and s["status"] != "ok"]
    print(f"{hits} hits" + (f". NOT SEARCHED (no text): {', '.join(blind)}" if blind else ""))
    return 0


def check(a):
    folder, work = Path(a.folder).resolve(), Path(a.work).resolve()
    m, src = manifest(work)
    doc, rep = draft_text(folder, a.draft), RECORD.sub("\n", (folder / REPORT).read_text("utf-8-sig"))
    us, dl = units(doc), doc.splitlines()
    fail, review, rows, cache = [], [], [], {}

    def text(s):
        if s not in cache:
            t = source_text(work, src[s])
            cache[s] = (f" {norm(t)} ", figures(t)) if t.strip() else None
        return cache[s]

    if h8(doc) not in rep:
        fail.append(f"the header doesn't carry the fingerprint of the draft being checked ({h8(doc)}); did the draft change after prepare?")
    for n in range(1, 7):
        if not section(rep, n):
            fail.append(f"section {n} is missing")
    for r in ledger(rep):
        if "bad" in r:
            fail.append(f"{r['id']}: {r['bad']} columns instead of 7 (escape | as \\|)")
            continue
        r["v"] = VERDICTS.get(re.sub(r"[*_`]", "", r["verdict"]).strip().lower())
        if not r["v"]:
            fail.append(f"{r['id']}: unknown verdict '{r['verdict']}'")
        rows.append(r)
    seen, terms, data = set(), interviews.restricted(folder), guides.derived(folder)
    for r in rows:
        if r["id"] in seen:
            fail.append(f"{r['id']}: repeated ID")
        seen.add(r["id"])

    by_line = defaultdict(list)
    sent = defaultdict(list)
    for n, _, s, _ in us:
        sent[n].append(s)
    for r in rows:
        ln = row_lines(r)
        if not ln:
            fail.append(f"{r['id']}: no line number")
        for n in ln:
            by_line[n].append(r)
            if n > len(dl) or not dl[n - 1].strip():
                fail.append(f"{r['id']}: line {n} is empty or doesn't exist in the draft")
        cited, w = ids(r["source"]), r["says"]
        for x in cited:
            if x not in src:
                fail.append(f"{r['id']}: {x} is not in the folder")
            elif not evidence(src[x]):
                fail.append(f"{r['id']}: {x} is {src[x]['path']}, which is not evidence; go to the original")
        good = [x for x in cited if x in src and evidence(src[x])]
        if r["v"] in ("supported", "contradicted") and not good and "media" not in r["source"].lower() \
                and not any(Path(p).name and Path(p).name in r["source"] for p, _ in m["skipped"]):
            fail.append(f"{r['id']}: {r['verdict']} without a source")
        blind = [x for x in good if text(x) is None]
        found = [text(x) for x in good if text(x)]
        for q in QUOTE.findall(w):
            for p in pieces(next(x for x in q if x)):
                if not any(f" {p} " in t[0] for t in found):
                    (review if blind or not good else fail).append(f"{r['id']}: quoted evidence not found in {', '.join(good) or 'any cited source'}: \"{p[:90]}\"" + (f" ({', '.join(blind)} has no text; confirm it by eye)" if blind else ""))
        if r["v"] == "supported" and good and "[calc" not in w and not blind:
            odd = [x for x in dict.fromkeys(nums(r["claim"])) if not any(key(x) in t[1] for t in found)]
            if odd:
                review.append(f"{r['id']}: supported, but {', '.join(odd)} is not in {', '.join(good)} (computed? add [calc: ...])")
        for x in good:
            if src[x]["path"] in terms:
                review.append(f"{r['id']}: rests on {x}, {terms[src[x]['path']]}. May the draft use it, and does it give the person away?")
        if good and all(src[x]["path"] in data for x in good):
            review.append(f"{r['id']}: rests only on {', '.join(good)}, {data[src[good[0]]['path']]}")
        if r["v"] in ("supported", "contradicted") and good and not QUOTE.search(w) and "[calc" not in w and not any(src[x]["ext"] in ("csv", "tsv", "xlsx", "xlsm", "xls", "json", "geojson") for x in good):
            review.append(f"{r['id']}: {r['verdict']} with no quoted words from the source")
        at = " ".join(" ".join(sent[n]) for n in ln)
        odd = [x for x in nums(r["claim"]) if ln and key(x) not in {key(y) for y in NUM.findall(at)}]
        if odd:
            review.append(f"{r['id']}: {', '.join(odd)} is not in the draft at line {r['line']}; is the claim as written there?")

    idle = re.search(r"(?im)^\W*(?:lines without claims|l[ií]neas sin afirmaciones)\W*:?\W*([\d,;\s–-]+)", section(rep, 4))
    idle = set(row_lines({"line": idle[1]})) if idle else set()
    for n in sorted(idle & set(sent)):
        if any(nums(s) or NAME.search(re.sub(r"\(heading\)", "", s)) for s in sent[n]):
            review.append(f"line {n} is listed as having no claims, but it has figures or names: {sent[n][0][:110]}")
    loose = []
    for n, ss in sent.items():
        if not by_line[n]:
            if n in idle:
                continue
            fail.append(f"line {n} has no claim in the ledger: {ss[0][:110]}")
            continue
        have = {key(y) for r in by_line[n] for y in NUM.findall(r["claim"])}
        miss = [x for s in ss for x in nums(s) if key(x) not in have]
        if miss:
            fail.append(f"line {n}: figures in the draft that no claim covers: {', '.join(dict.fromkeys(miss))}")
        if len(by_line[n]) < len(ss):
            loose.append(f"{n} ({len(ss)}/{len(by_line[n])})")
    if loose:
        review.append("lines with more sentences than claims (sentences/claims), in case one was skipped: " + ", ".join(loose))

    ghost = sorted({x for n in (1, 2, 3) for x in re.findall(r"\bC\d{2,}\b", section(rep, n))} - seen)
    if ghost:
        fail.append(f"sections 1 to 3 mention claims that are not in the ledger: {', '.join(ghost)}")
    prev = work / "previous.md"
    if prev.exists():
        d, log, now_ids = compare(folder, m, src, prev.read_text("utf-8")), section(rep, 6), seen
        for k in ("new", "changed", "removed", "new media", "removed media") if d else ():
            for x in d[k]:
                if x not in log:
                    fail.append(f"{k}: {x} isn't in section 6; read it and say there what it changed, even if nothing")
        for r in ledger(prev.read_text("utf-8")):
            if r["id"] not in now_ids and r["id"] not in log:
                fail.append(f"{r['id']} was in the previous ledger and has disappeared; keep it, or say in section 6 why it went")
    s2, s3, tally = section(rep, 2), section(rep, 3), defaultdict(int)
    n3 = norm(s3)
    for r in rows:
        tally[r["v"]] += 1
        if r["v"] in ("weak", "contradicted", "unsupported") and not re.search(rf"\b{re.escape(r['id'])}\b", s2):
            fail.append(f"{r['id']} is {r['verdict']} but section 2 doesn't deal with it")
        for x in re.split(r"[;,]", r["affects"]):
            x = re.sub(r"[*_`]", "", x).strip()
            if re.sub(r"[\W_]", "", x) and norm(x) not in n3:
                fail.append(f"{r['id']} affects '{x}', who is not in the right-of-reply table")
    top = norm(re.sub(r"[*_`]", "", section(rep, 1)))
    for v in ("supported", "weak", "contradicted", "unsupported"):
        labels = [norm(k) for k, x in VERDICTS.items() if x == v] + [norm(k) + "s" for k, x in VERDICTS.items() if x == v] + (["debiles"] if v == "weak" else [])
        if not any(re.search(rf"(?<!\w){l} {tally[v]}(?!\d)|(?<!\d){tally[v]} {l}(?!\w)", top) for l in labels):
            fail.append(f"section 1 should give the count {v}: {tally[v]}")
    for x in dict.fromkeys(x.strip(" .") for n, _, s, _ in us for x in NAME.findall(re.sub(r"\[[^\]]*\]", " ", s)) if FIRM.search(x)):
        if norm(x) not in n3:
            review.append(f"'{x}' is named in the draft and not in section 3; does anything there affect it?")

    print(f"CLAIMS: {len(rows)} (" + ", ".join(f"{tally[v]} {v}" for v in ("supported", "weak", "contradicted", "unsupported")) + f") on {len(sent)} lines")
    for t, l in (("FAILURES", fail), ("TO REVIEW", review)):
        print(f"{t}: {len(l)}")
        for x in l:
            print("  - " + x)
    return 1 if fail else 0


def stamp(a):
    folder = Path(a.folder).resolve()
    m, src = manifest(a.work)
    doc, f = draft_text(folder, a.draft), folder / REPORT
    body = RECORD.sub("\n", f.read_text("utf-8-sig")).rstrip()
    want = dict.fromkeys(u[0] for u in units(doc))
    dl = doc.splitlines()
    rows = [f"file {s['sha']} {s['path']}" for s in src.values() if evidence(s)] + \
        [f"id {s['id']} {s['path']}" for s in src.values() if evidence(s)] + [f"media {h} {x}" for x, h in media(folder, m).items()] + [f"line {n} {h8(dl[n - 1].strip())}" for n in want]
    f.write_text(f"{body}\n\n<!-- investigation-factcheck record: what this check covered. Don't edit; the next run uses it.\n"
                 f"date: {datetime.date.today()}\ndraft: {h8(doc)}\n" + (f"interviews {interviews.code(folder)}\n" if interviews.report(folder) else "") + "".join(f"guide {x} {c}\n" for x, c in guides.codes(folder).items()) + "\n".join(rows) + "\n-->\n", "utf-8")
    print(f"recorded {len(want)} draft lines and {sum(map(evidence, src.values()))} files in {REPORT}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("prepare", "find", "check", "stamp"):
        p = sub.add_parser(c)
        if c == "find":
            p.add_argument("terms", nargs="+")
            p.add_argument("--in", dest="source")
            p.add_argument("--rows", type=int, default=6)
        else:
            p.add_argument("folder")
            p.add_argument("--draft", help="draft path, if it isn't <folder>/DRAFT.md")
        if c == "prepare":
            p.add_argument("--ocr", action="store_true")
        p.add_argument("--work", required=True)
    a = ap.parse_args()
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)      # "| head" is fine
    if a.cmd == "check" and not (Path(a.folder) / REPORT).exists():
        sys.exit(f"missing: {REPORT}")
    sys.exit({"prepare": prepare, "find": find, "check": check, "stamp": stamp}[a.cmd](a))
