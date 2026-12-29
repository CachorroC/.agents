#!/usr/bin/env python3
"""Helper for the investigation-petitions-builder skill. What to ask, and whom, is your judgment; this reads, compares and verifies.

  prepare <folder> --work <dir> [--ocr]   extract every file, say what changed, which petitions exist and which moves the tracker is waiting for
  docx    <folder> --work <dir>           Word file of each APPROVED draft of REQUESTS.md, in derechos_de_peticion/<INSTITUTION>/<D#_nueva_subject>/, with its PDF and annexes; skips the ones that exist
  todo    <folder>                        create derechos_de_peticion/TODO.md, the list of the letters, or bring it up to date. docx does it too
  check   <folder> --work <dir>           needs, sources, questions, approvals, duplicates, annexes and log
  stamp   <folder> --work <dir>           last step: record what this run covered

docx creates new Word files, their PDF and copies of annexes, and notes their path in section 4 of REQUESTS.md; it never overwrites anything.
stamp writes the hidden block at the end of REQUESTS.md. Apart from the list, nothing else writes in the folder, and PETITIONS.md is only read.
folder_tools.py, beside this file, is the reader of investigation-context.
"""
import argparse, datetime as dt, re, shutil, signal, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from petition_common import *
import petition_docx as word_file
import petition_files
import petition_todo

BOOK = petition_files.REQUESTS
STATE = {"covered": "covered", "cubierta": "covered", "to ask": "ask", "por pedir": "ask", "asked": "asked", "pedida": "asked", "answered": "answered", "respondida": "answered",
         "other route": "other", "otra vía": "other", "dropped": "dropped", "descartada": "dropped"}
APPROVED = re.compile(r"^- (?:Approved|Aprobad[oa]): \d{4}-\d{2}-\d{2}", re.M)
MADE = re.compile(r"^- Documento?: `([^`]+)`", re.M)
GUIDES = ("PLAN.md", "CONTEXT.md", "PETITIONS.md", "SECOP.md", "DATA.md", "SPECIES.md", "FIELDWORK.md", "INTERVIEWS.md", "DRAFT.md", "FACTCHECK.md")
OPINION = re.compile(r"(?i)\bpor qu[eé]\b|\bqu[eé] opina|\bconsidera (?:que|usted|la entidad)|\bjustifi(?:que|car)\b|\bcree que\b|\bes legal\b|\bconcepto (?:sobre|jur[ií]dico)")
PERIOD = re.compile(r"(?i)\b(?:19|20)\d{2}\b|vigente|a la fecha|actual|a la fecha de (?:la )?respuesta|\bcontrato\b|\bradicado\b|\bPOR CONFIRMAR|\bFALTA")


def needs(doc):
    """Section 2: ID | What must be established | Comes from | What the folder has | What is missing | Who should have it | State"""
    return rows(section(doc, 2), r"G\d{2,}")


def drafts(doc):
    """The drafts of section 4, each one with its whole text, whether it is approved and the needs and moves it answers"""
    s, out = section(doc, 4), word_file.drafts(section(doc, 4))
    for d in out:
        d["raw"] = s[d["span"][0]:d["span"][1]]
        d["approved"] = bool(APPROVED.search(d["raw"]))
        head = d["raw"].split("\n**")[0]
        d["needs"], d["moves"] = re.findall(r"\bG\d{2,}\b", head), re.findall(r"\bM\d{2,}\b", head)
        x = MADE.search(d["raw"])
        d["file"] = x[1] if x else None
    return out


def guides(folder):
    """{name: 8 characters} of the files of the chain in the root, without their hidden records"""
    here = {p.name.lower(): p for p in Path(folder).iterdir() if p.is_file()}
    return {g: h8(re.sub(r"(?s)\n*<!-- [\w-]+ record\b.*?-->\s*", "\n", here[g.lower()].read_text("utf-8-sig", "replace")).encode()) for g in GUIDES if g.lower() in here}


def prepare(a):
    folder, work = Path(a.folder).resolve(), Path(a.work).resolve()
    m = scan(folder, work, a.ocr)
    src, (doc, rec) = evidence(m), load(folder, BOOK)
    trk = petition_files.tracker(folder)
    tdoc = load(folder, trk.name)[0] if trk else ""
    now, fresh = guides(folder), set()
    if doc is None:
        print(f"MODE: first run ({BOOK} doesn't exist)")
    elif not rec:
        print(f"MODE: update, but {BOOK} has no record of what it covered. Compare it with every file below")
    else:
        d = compare({s["path"]: s["sha"] for s in src}, before(folder, rec))
        last = re.search(r"^date: (.+)$", rec, re.M)
        print(f"MODE: update (last run {last[1] if last else '?'})")
        for k, label in (("new", "NEW"), ("changed", "CHANGED"), ("removed", "REMOVED")):
            for x in d[k]:
                print(f"{label}: {x}" + ("" if k == "new" or x not in doc else f" (cited in {BOOK})"))
        for x, y in d["moved"]:
            print(f"MOVED: {x} -> {y} (update the path)")
        was = recorded(rec, "guide")
        for g, h in now.items():
            if was.get(g) != h:
                print(f"{'CHANGED' if g in was else 'NEW'}: {g}")
        if not any(d.values()) and was == now:
            print("NOTHING NEW since the last run")
        fresh = set(d["new"] + d["changed"])
    if not (folder / petition_todo.FILE).is_file():
        print(f"NO TODO.md: {petition_todo.FILE} doesn't exist. Run todo, even if nothing else is new")
    print("GUIDES in the root (they say where to look, never that something is true): " + (", ".join(now) or "none"))
    if "PLAN.md" not in now:
        print("NO PLAN.md. The questions need a purpose: ask the user what the investigation must establish")
    old = old_drafts(tdoc)
    here = {d["id"] for d in drafts(doc or "")}
    if [x for x in old if x not in here]:
        print(f"OLD FORMAT: {trk.name} holds drafts of the old skill that {BOOK} lacks: {', '.join(x for x in old if x not in here)}. Bring them over word for word, with the same number")
    print("\nALREADY ASKED (never ask it again)")
    filed = [p for p in petitions(tdoc) if len(p) == 9 and word(p[6], STATUS) != "unfiled"]
    for p in filed:
        print(f"- {p[0]} {p[1]} | {p[2]} | {p[6]}" + (f" | due {p[5]}" if p[5].strip(" —-") else "") + f" | {p[8]}")
        for q in questions(tdoc):
            if q[0].split(".")[0] == p[0] and len(q) == 6:
                print(f"    {q[0]} {q[2]}: {q[1][:140]}" + (f" | missing: {q[5][:140]}" if q[5].strip(" —-") else ""))
    if not filed:
        print("- PETITIONS.md has none filed. Look for petitions among the files below: they may have been filed before the tracker existed")
    todo = sorted([v for v in moves(tdoc) if len(v) == 7 and word(v[6], MOVE) == "todo"], key=lambda v: str(day(v[4]) or "9999"))
    if todo:
        print("\nTHE TRACKER IS WAITING FOR THESE LETTERS, the most urgent first")
        for v in todo:
            left = day(v[4])
            print(f"- {v[0]} | {v[3]} | {v[2]} | {v[1]} | file by {v[4]}" + (f" ({between(a.today, left)} business days left)" if left and left >= a.today else " (PASSED)" if left else "") + f" | {v[5]}")
    ours = {}
    for s in src:
        if made_here(s) and s["ext"] == "docx":
            ours.setdefault(made_here(s), []).append(s["path"])
    if doc:
        print("\nDRAFTS")
        for d in drafts(doc):
            print(f"- {d['id']} {d['kind']} · {d['short']}: " + (f"Word file {d['file']}" if d["file"] else "approved, no Word file yet" if d["approved"] else "waiting for approval"))
    stray = {k: v for k, v in ours.items() if k not in here | set(old)}
    if stray:
        print("WORD FILES WITHOUT A DRAFT HERE (don't reuse these numbers): " + "; ".join(f"{k} {', '.join(v)}" for k, v in stray.items()))
    if data_guide(folder):
        print("\n" + "\n".join(data_note(folder)))
    print(f"\nFILES ({len(src)}). What the folder already answers must not be asked: open the ones that touch each need")
    for s in src:
        if made_here(s):
            continue
        flat = " ".join(text_of(work, s).split())
        signs = [k for k in ("petition", "reply", "filing proof") if re.search(SIGNS[k], flat, re.I)]
        print(f"- {'* ' if s['path'] in fresh else ''}{s['path']}  -> text/{s['id']}.txt, {s['words']} words" + (f" [{s['status']}]" if s["status"] != "ok" else "") + (f" | signs: {', '.join(signs)}" if signs else ""))
    if unread(m):
        print("\nNO TEXT YET (rerun with --ocr or look at the pages; until then they can't show that something is missing): " + "; ".join(unread(m)))
    return 0


def pdfs(folder, words):
    """A PDF beside each letter that isn't filed and has none. LibreOffice runs once for all, with its own profile, so it works while the user has it open"""
    todo = [x for x in words if not x.with_suffix(".pdf").exists()]
    for x in words:
        if x not in todo and x.stat().st_mtime > x.with_suffix(".pdf").stat().st_mtime + 5:
            print(f"PDF OLDER THAN ITS WORD FILE: {x.with_suffix('.pdf').relative_to(folder).as_posix()}. If the letter was edited, delete the PDF and run docx again")
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if todo and not office:
        print(f"NO PDF: LibreOffice isn't installed. The user has to export {len(todo)} letters from Word")
        return
    if not todo:
        return
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        for n, x in enumerate(todo):
            shutil.copy2(x, t / f"{n}.docx")
        try:
            subprocess.run([office, f"-env:UserInstallation={(t / 'profile').as_uri()}", "--headless", "--convert-to", "pdf", "--outdir", str(t), *(str(t / f"{n}.docx") for n in range(len(todo)))],
                           capture_output=True, timeout=60 + 10 * len(todo))
        except (OSError, subprocess.TimeoutExpired) as e:
            print(f"LibreOffice stopped: {type(e).__name__}")
        for n, x in enumerate(todo):
            to = x.with_suffix(".pdf")
            if (t / f"{n}.pdf").is_file():
                shutil.copyfile(t / f"{n}.pdf", to)
                print(f"PDF: {to.relative_to(folder).as_posix()}")
            else:
                print(f"NO PDF: LibreOffice couldn't convert {x.relative_to(folder).as_posix()}. The user has to export it")


def docx(a):
    """One Word file per approved draft, unless that petition already exists in any form in the folder"""
    folder, work = Path(a.folder).resolve(), Path(a.work).resolve()
    doc, _ = load(folder, BOOK)
    if doc is None:
        sys.exit(f"missing: {BOOK}")
    raw = (folder / BOOK).read_text("utf-8-sig")
    m = manifest(work)
    src = evidence(m)
    trk = petition_files.tracker(folder)
    ps = {p[0]: p for p in petitions(load(folder, trk.name)[0]) if len(p) == 9} if trk else {}
    every = drafts(doc)
    todo = [d for d in every if d["approved"]]
    for d in every:
        if not d["approved"]:
            print(f"WAITING FOR APPROVAL {d['id']}: {d['kind']} · {d['short']}. No Word file until the user approves it")
    ours = {}
    for s in src:
        if made_here(s) and s["ext"] == "docx":
            ours.setdefault(made_here(s), []).append(s)
    inside = {s["path"]: s["file"] for s in src if "!/" in s["path"]}
    letters = []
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
        if not path and d["file"] and petition_files.marker(folder / d["file"]) == d["id"]:
            path, why = d["file"], "already made"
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
            target = word_file.place(folder, d) / word_file.name(d)
            others = [p.relative_to(folder).as_posix() for p in sorted(word_file.home(folder, d).rglob("*.docx")) if p != target and "anexos" not in p.parts and not p.name.startswith("~$")]      # about something else
            path = target.relative_to(folder).as_posix()
            if target.exists():
                why = "a file with that name already exists"
            else:
                marks = word_file.build(d, target, a.today)
                made += 1
                near = [f"{q[0]} ({q[6]}) {q[8]}" for q in ps.values() if q[0] not in d["refs"] and "`" in q[8]
                        and norm(q[1]) in (norm(d["short"]), norm(d["entity"]))] + [x for x in others if not any(x in q[8] for q in ps.values())]
                if near:
                    print(f"SAME INSTITUTION as {d['id']}: {'; '.join(near)}. Judging by the wording, they ask for something else. Read them; if one is the same petition, delete the new one")
                print(f"MADE {d['id']}: {path}" + (f". Highlighted, to be filled in before filing: {', '.join(dict.fromkeys(marks))}" if marks else ""))
        if why:
            print(f"SKIPPED {d['id']}: {why}: {path}")
        here = folder / path
        if petition_files.marker(here) == d["id"] and word_file.at_home(folder, d, here):
            letters.append(here)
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
    (folder / BOOK).write_text(raw, "utf-8")
    if blind:
        print("NOT COMPARED, because they have no text (they could be the same petition): " + "; ".join(blind))
    unfiled = petition_files.state(folder)[0]
    pdfs(folder, [x for x in letters if petition_files.nfc(x.relative_to(folder).as_posix()) in unfiled])
    petition_todo.sync(folder)
    if made:                        # so that check and stamp know the new files
        scan(folder, work, a.ocr)
    print(f"{made} made, {len(todo) - made} skipped, {len(every) - len(todo)} waiting for approval")
    return 0


def todo(a):
    petition_todo.sync(Path(a.folder).resolve())
    return 0


def check(a):
    folder = Path(a.folder).resolve()
    m = manifest(a.work)
    doc, rec = load(folder, BOOK)
    if doc is None:
        sys.exit(f"missing: {BOOK}")
    trk = petition_files.tracker(folder)
    tdoc = load(folder, trk.name)[0] if trk else ""
    src = evidence(m)
    text = {s["path"]: text_of(a.work, s) for s in src}
    ours = {s["path"] for s in src if made_here(s)}
    flat = {p: norm(t) for p, t in text.items() if p not in ours}
    blind = {s["path"] for s in src if s["status"] != "ok"}
    every = set(text) | {x for x, _ in m["skipped"]} | {c for s in src for c in s["copies"]}
    fail, look = [], []
    for n in range(1, 8):
        if not section(doc, n):
            fail.append(f"section {n} is missing")
    gs, ds, ps = needs(doc), drafts(doc), {p[0]: p for p in petitions(tdoc) if len(p) == 9}
    if not gs:
        fail.append("section 2 has no needs (| G01 | ...)")
    gid, did = [g[0] for g in gs], [d["id"] for d in ds]
    for t in (gid, did):
        fail += [f"{x} is repeated" for x in dict.fromkeys(t) if t.count(x) > 1]
    for g in gs:
        if len(g) != 7:
            fail.append(f"{g[0]}: the row has {len(g)} columns, not 7")
            continue
        st, files = word(g[6], STATE), re.findall(r"`([^`]+)`", g[3])
        if not st:
            fail.append(f"{g[0]}: unknown state '{g[6]}'")
        for x in files:
            if x not in every:
                fail.append(f"{g[0]}: cites a file that isn't in the folder: {x}")
            if x.split("/")[-1].lower() in OWN:
                fail.append(f"{g[0]}: {x} is a guide, not a source. Cite the original file")
        if st == "covered" and not files:
            fail.append(f"{g[0]}: covered, but without the file that covers it")
        if st in ("ask", "asked") and not g[4].strip(" —-"):
            fail.append(f"{g[0]}: '{g[6]}' without saying what is missing")
        if st == "ask" and not any(g[0] in d["needs"] for d in ds):
            fail.append(f"{g[0]}: to be asked, but no draft of section 4 answers it")
        if st in ("asked", "answered") and ps and not any(p in ps for p in re.findall(r"P\d{2,}", g[6])):
            fail.append(f"{g[0]}: '{g[6]}' must name its petition: asked (P01.2)")
        if st == "dropped" and g[0] not in section(doc, 5):
            fail.append(f"{g[0]}: dropped, and section 5 doesn't say why")
        for z in QUOTE.findall(g[3]):
            z = z[0] or z[1]
            where = [x for x in files if x in flat]
            if where and not quoted(z, [flat[x] for x in where]):
                (look if any(x in blind for x in where) else fail).append(f"{g[0]}: this quote isn't in {', '.join(where)}: “{z[:80]}”")
    mine = set(gid) | {v[0] for v in moves(tdoc)} | set(ps) | {q[0] for q in questions(tdoc)}
    for d in ds:
        if not d["needs"] and not d["moves"] and not d["refs"]:
            fail.append(f"{d['id']}: doesn't say which needs (G01) or which move of the tracker (M01) it answers")
        fail += [f"{d['id']}: {x} isn't in section 2" for x in d["needs"] if x not in gid]
        if not d["entity"] or not d["body"]:
            fail.append(f"{d['id']}: **Entidad:** or **Petición:** is missing")
            continue
        if word_file.portal(d)[1]:
            fail.append(f"{d['id']}: {word_file.portal(d)[1]}")
        said = " ".join([d["entity"], d["ref"], d["intro"], d["title"], *d["body"], *d["law"], *map(word_file.annex_text, d["annexes"])])
        for x in dict.fromkeys(re.findall(r"\b(?:[GM]\d{2,}|P\d{2,}(?:\.\d+[a-z]?)?)\b", said)):
            if x in mine:
                fail.append(f"{d['id']}: the letter shows our internal number {x}")
        if re.search(r"(?i)\bPLAN\.md|hip[oó]tesis|REQUESTS\.md|PETITIONS\.md", said):
            fail.append(f"{d['id']}: the letter mentions the plan, a hypothesis or a file of ours")
        for x in re.findall(r"\b(?=[\w./-]*\d{5})[A-Z\d][\w./-]{6,}\d\b", d["ref"]):
            if not any(solid(x) in solid(t) for p, t in text.items() if p not in ours):
                look.append(f"{d['id']}: the number {x} of its Ref isn't in the text of any file")
        for z in QUOTE.findall(said):
            z = z[0] or z[1]
            if len(norm(z).split()) >= 3 and not quoted(z, flat.values()):
                (look if blind else fail).append(f"{d['id']}: quotes something that isn't in any file: “{z[:80]}”")
        if re.search(r"(?i)^derecho|^petici", d["kind"]):
            for x in d["body"]:
                n = re.match(r"(\d+)[.)]\s", x)
                if not n:
                    continue
                if OPINION.search(x):
                    look.append(f"{d['id']} no. {n[1]}: it seems to ask for an opinion or a justification, which can turn it into a consulta of 30 days. Ask for the document that holds the reason")
                if not PERIOD.search(x):
                    look.append(f"{d['id']} no. {n[1]}: it gives no period, contract or date")
                if len(x.split()) > 75:
                    look.append(f"{d['id']} no. {n[1]}: {len(x.split())} words. Is it more than one question? Use a), b), c) so that a gap in the reply shows")
        for y in d["annexes"]:
            for z in word_file.PATH.findall(y):
                if z not in every and not (folder / z).is_file():
                    fail.append(f"{d['id']}: this annex isn't in the folder: {z}")
                elif re.search(r"(?i)entrevista|interview|off.?the.?record|notas?[ _-]|fieldwork|transcrip", z) or z.split("/")[-1].lower() in OWN:
                    look.append(f"{d['id']}: this annex may reveal a source or the reporting: {z}")
        if d["file"] and not d["approved"]:
            fail.append(f"{d['id']}: it has a Word file and no date of approval")
        elif d["approved"] and not d["file"]:
            fail.append(f"{d['id']}: approved, but without its Word file: run docx")
        elif d["file"] and d["file"] not in every:
            fail.append(f"{d['id']}: its Word file isn't in the folder: {d['file']}")
        elif d["file"] in ours and not word_file.matches(d, text[d["file"]]):
            look.append(f"{d['id']}: the draft and its Word file no longer say the same. Tell the user which one is right: {d['file']}")
        for s in src:
            if not d["file"] and s["path"] not in ours and re.search(SIGNS["petition"], " ".join(text[s["path"]].split()), re.I) and word_file.same_entity(d, text[s["path"]]) \
                    and not any(p in ps and f"`{s['path']}`" in ps[p][8] for p in d["refs"]):
                share = word_file.overlap(d["body"], text[s["path"]])
                if share >= 0.4:
                    look.append(f"{d['id']}: {share:.0%} of its text is already in {s['path']}. Is it the same petition?")
    for i, d in enumerate(ds):
        for e in ds[i + 1:]:
            if d["body"] and e["body"] and norm(d["entity"]) == norm(e["entity"]) and word_file.overlap(d["body"], " ".join(e["body"])) >= 0.5:
                look.append(f"{d['id']} and {e['id']} ask the same entity for much the same")
    for v in moves(tdoc):
        if len(v) == 7 and word(v[6], MOVE) == "todo" and v[0] not in doc:
            fail.append(f"the tracker asked for {v[0]} ({v[3]}, {v[2]}, file by {v[4]}) and it is nowhere in {BOOK}: draft it, or say in section 5 why not")
    for x in old_drafts(tdoc):
        if x not in did:
            fail.append(f"{x} is a draft in the old {trk.name} and hasn't been brought over")
    head = doc.split("\n## ")[0]
    for rx, n, what in ((r"(\d+) (?:needs|necesidades)", len(gs), "needs"), (r"(\d+) (?:drafts|borradores)", len(ds), "drafts"),
                        (r"(\d+) (?:covered|cubiertas?)", sum(word(g[6], STATE) == "covered" for g in gs if len(g) == 7), "covered")):
        x = re.search(rx, head)
        if x and int(x[1]) != n:
            fail.append(f"the header says {x[0]}, but there are {n} {what}")
    log = section(doc, 7)
    if rec:
        diff = compare({s["path"]: s["sha"] for s in src}, before(folder, rec))
        for k in ("new", "changed", "removed"):
            fail += [f"{k} file missing from the update log: {x}" for x in diff[k] if x not in log and not (k == "new" and x in ours)]
        for x in recorded(rec, "row"):
            if x not in gid + did and x not in log:
                fail.append(f"{x} disappeared without a line in the log")
    for x in dict.fromkeys(re.findall(r"(?i)(?:c\.?\s?c\.?|c[eé]dula)[^\n\d]{0,25}\d[\d.]{6,}|(?<!\d)3\d{2}[ -]?\d{3}[ -]?\d{4}(?!\d)", doc)):
        look.append(f"personal data? '{x.strip()}' (the template already has the journalist's)")
    fail += petition_todo.problems(folder)
    look += petition_todo.warnings(folder)
    print(f"{len(gs)} needs, {len(ds)} drafts, {sum(d['approved'] for d in ds)} approved")
    print("FAIL\n" + "\n".join(f"- {x}" for x in fail) if fail else "PASS")
    if look:
        print("REVIEW\n" + "\n".join(f"- {x}" for x in look))
    return 1 if fail else 0


def stamp(a):
    folder = Path(a.folder).resolve()
    m = manifest(a.work)
    doc, _ = load(folder, BOOK)
    if doc is None:
        sys.exit(f"missing: {BOOK}")
    out = [f"made {s['path']}" for s in evidence(m) if made_here(s)] + [f"file {s['sha']} {s['path']}" for s in evidence(m)] + \
        [f"guide {h} {g}" for g, h in guides(folder).items()] + [f"row - {x}" for x in [g[0] for g in needs(doc)] + [d["id"] for d in drafts(doc)]]
    (folder / BOOK).write_text(f"{doc.rstrip()}\n\n<!-- investigation-petitions-builder record: what the last run covered. Don't edit; the next run uses it.\n"
                               f"date: {a.today}\n" + "\n".join(out) + "\n-->\n", "utf-8")
    print(f"recorded {len(evidence(m))} files and {len(drafts(doc))} drafts in {BOOK}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("prepare", "docx", "todo", "check", "stamp"):
        p = sub.add_parser(c)
        p.add_argument("folder")
        p.add_argument("--today", type=dt.date.fromisoformat, default=bogota())
        p.add_argument("--work", required=c != "todo")
        if c in ("prepare", "docx"):
            p.add_argument("--ocr", action="store_true")
    a = ap.parse_args()
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    sys.exit({"prepare": prepare, "docx": docx, "todo": todo, "check": check, "stamp": stamp}[a.cmd](a))
