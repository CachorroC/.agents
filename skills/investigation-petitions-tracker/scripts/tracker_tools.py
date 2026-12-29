#!/usr/bin/env python3
"""Helper for the investigation-petitions-tracker skill. The legal and editorial judgment is yours; this reads, counts and verifies.

  prepare  <folder> --work <dir> [--ocr]   extract every file, spot petitions, filings and replies, say what changed since the last run
  deadline --from 2026-12-14 (--type documents|general|consultation | --days N | --calendar-days N) [--paused DATE [--resumed DATE]]
  status   <folder> [--today DATE]         recompute every deadline in PETITIONS.md as of today
  calendar <folder> [--today DATE]         the calendar events that the open deadlines call for, against the ones already created
  check    <folder> --work <dir>           dates, events, filing numbers, quotes, questions, moves and log
  arrange  <folder> [--proof FILE NUMBER]  rename what was filed: the folder D7_... to its P##, and the proof to constancia-<number>. Repeat --proof for several
  todo     <folder>                        create derechos_de_peticion/TODO.md, the list of the letters, or bring it up to date with PETITIONS.md
  stamp    <folder> --work <dir> [--calendar]   last step: record what this run covered; --calendar only if the events were created or updated

prepare renames an older investigation-petitions.md to PETITIONS.md.
stamp writes the hidden block at the end of PETITIONS.md. Apart from arrange and todo, nothing else writes in the folder.
folder_tools.py, beside this file, is the reader of investigation-context.
"""
import argparse, datetime as dt, json, re, signal, subprocess, sys, tempfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from petition_common import *
import desk_files as desk
import petition_files
import petition_todo

REPORT = petition_files.TRACKER
EVENT = {"filed": "filed", "radicada": "filed", "forwarded": "moved", "traslado": "moved", "received": "received", "recibida": "received",
         "extension": "extended", "prórroga": "extended", "clarification requested": "ask10", "aclaración pedida": "ask10",
         "more information requested": "ask30", "ampliación pedida": "ask30", "completed": "done", "completada": "done",
         "reply": "reply", "respuesta": "reply", "refusal": "refusal", "negativa": "refusal", "insistence filed": "insist", "insistencia radicada": "insist",
         "sent to court": "court", "enviada al tribunal": "court", "other": "other", "otro": "other"}
CHILD = r"\((?:from|de|viene de)\s+(P\d{2,})\)"
WAIT = r"(?i)suspend"
BACK = r"(?i)resum|reactiv"


def block(doc, p):
    x = re.search(rf"^### {p}\b.*?(?=^### |\Z)", section(doc, 3), re.M | re.S)
    return x[0] if x else ""


def events(doc, p):
    """Date | Event | What happened | Effect on the clock | Source, in section 3"""
    return [r for r in rows(block(doc, p), r"\d{4}-\d{2}-\d{2}")]


def owed(doc, p):
    """What the entity asked the petitioner and hasn't been answered: [(kind, asked, deadline)]"""
    out = []
    for e in events(doc, p):
        k, d = word(e[1], EVENT) if len(e) > 1 else None, day(e[0])
        if k in ("ask10", "ask30"):
            out.append((k, d, add_days(d, 10)[0] if k == "ask10" else d + dt.timedelta(30)))
        elif k == "done" and out:
            out.pop(0)
    return out


def resumed(got, kind, asked, done):
    """The days already used, up to the day of the request, count; the rest run from the day after it was completed"""
    start = add_days(got, 0)[0]
    return add_days(done, max(0, kind - between(start, asked)))[0]


def clock(doc, today):
    """[(level, message, key, date)] for every deadline still running. key is None if it isn't something to put in a calendar"""
    out, seen = [], set()

    def mine(d, msg, key):
        out.append(("YOUR DEADLINE PASSED" if d < today else "YOUR DEADLINE", f"{d}: {msg}" + ("" if d < today else f" ({between(today, d)} business days left)"), key, d))
        seen.add(d)
    for p in petitions(doc):
        if len(p) < 9:
            continue
        i, who, st, due = p[0], p[1], word(p[6], STATUS), day(p[5])
        if st in ("term", "overdue"):
            for k, asked, d in owed(doc, i):
                mine(d, f"answer what {who} asked on {asked} for {i}, or it is closed", f"{i}:complete")
            if re.search(WAIT, p[5]):
                out.append(("SUSPENDED", f"{i} {who}: the term doesn't run until the petition is completed", None, None))
            elif due:
                got = day(p[3])
                then = follow_up(got, due) if got and word(p[4], TERMS) == TERMS["documents"] else None
                if then and re.search(BACK, p[5]):          # the courtesy is 5 days more than the term, also when the term was suspended
                    then = add_days(due, TERMS["general"] - TERMS["documents"])[0]
                wait = (f"; follow up after {then}" if then else "") + ("; provisional, the reception isn't proven" if "[" in p[3] else "")
                late = due < today
                out.append(("OVERDUE" if late else "RUNNING", f"{i} {who}: due {due}, " + (f"{between(due, today)} business days ago" if late else f"{between(today, due)} business days left") + wait
                            + ("" if st == ("overdue" if late else "term") else f". Its status says '{p[6]}'"), f"{i}:due", due))
                if then and then != due:
                    out.append(("FOLLOW UP", f"{i} {who}: claim the answer after {then}", f"{i}:follow", then))
            else:
                out.append(("NO DATE", f"{i} {who}: no due date, confirm when it was received", None, None))
    for v in moves(doc):
        if len(v) == 7 and word(v[6], MOVE) in ("todo", "drafted") and day(v[4]):
            mine(day(v[4]), f"{v[3]} to {v[2]} over {v[1]} ({v[0]}, {v[6]})", f"{v[0]}:file")
    for l in section(doc, 1).splitlines():       # the ones written by hand, which no table holds
        d = day(l)
        if d and d not in seen and re.search(r"(?i)file by|radicar antes|answer by|responder antes|a más tardar", l):
            out.append(("YOUR DEADLINE PASSED" if d < today else "YOUR DEADLINE", f"{d}: {l.strip(' -|*>')[:150]}", None, d))
    return list(dict.fromkeys(out))


def media(folder, m):
    return {x: h8((folder / x).read_bytes()) if (folder / x).is_file() else "--------" for x, k in m["skipped"] if k == "media"}


# ---------- commands ----------

def prepare(a):
    folder, work = Path(a.folder).resolve(), Path(a.work).resolve()
    old = petition_files.tracker(folder)
    if old and old.name != REPORT:
        old.rename(folder / REPORT)
        print(f"RENAMED: {old.name} -> {REPORT}")
    elif (folder / petition_files.OLD_TRACKER).exists():
        print(f"TWO TRACKERS: {petition_files.OLD_TRACKER} is still there. Bring over what {REPORT} lacks, and tell the user which one to delete")
    m = scan(folder, work, a.ocr)
    src, (doc, rec) = evidence(m), load(folder, REPORT)
    wish, _ = load(folder, petition_files.REQUESTS)
    pics, d = media(folder, m), None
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
        cites = lambda x: ", ".join(p[0] for p in petitions(doc) if x in block(doc, p[0]) or f"`{x}`" in " ".join(p)) or "none"
        for k, label in (("new", "NEW"), ("changed", "CHANGED"), ("removed", "REMOVED")):
            for x in d[k]:
                print(f"{label}: {x}" + ("" if k == "new" else f" (cited in {cites(x)})"))
        for x, y in d["moved"]:
            print(f"MOVED: {x} -> {y} (update the path)")
    if doc and old_drafts(doc):
        there = set(re.findall(r"^### (D\d+)\b", section(wish or "", 4), re.M))
        left = [x for x in old_drafts(doc) if x not in there]
        print(f"OLD FORMAT: section 4 holds drafts ({', '.join(old_drafts(doc))}). " + (f"REQUESTS.md doesn't have {', '.join(left)}: leave section 4 as it is, and tell the user to run investigation-petitions-builder first" if left
              else "REQUESTS.md already has them all: turn section 4 into the table of moves"))
    print("REQUESTS.md: " + ("read it, for what each petition was meant to find out" if wish else "none"))
    if not (folder / petition_todo.FILE).is_file():
        print(f"NO TODO.md: {petition_todo.FILE} doesn't exist. Run todo after updating {REPORT}")
    for x in petition_todo.ticked(folder):
        print(f"TICKED BY HAND: {x}")
    for x in sorted(x for x in petition_files.state(folder)[0] if x.lower().endswith(".docx")):
        print(f"WRITTEN, with no proof that it was filed: {x} ({petition_files.marker(folder / x) or 'draft'})")
    fresh = set(d["new"] + d["changed"]) if d else set()
    if data_guide(folder):
        print("\n" + "\n".join(data_note(folder)))
    text, groups, quiet = {s["path"]: text_of(work, s) for s in src}, defaultdict(list), []
    print(f"\nFILES ({len(src)}). The signs are only hints: open every file before deciding what it is")
    for s in src:
        t = text[s["path"]]
        if made_here(s):
            print(f"- {'* ' if s['path'] in fresh else ''}{s['path']}  -> made by the builder as {made_here(s)}. It isn't filed unless a proof of filing says so")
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
        print("\nSAME FILING NUMBER IN SEVERAL FILES (probably one petition, or a transfer that kept its number)")
        for v in pairs.values():
            print(f"- {v[0][0]}: " + "; ".join(dict.fromkeys(p for _, p in v)))
    look = [x for x in pics if x.lower().rsplit(".", 1)[-1] in ("jpg", "jpeg", "png", "webp", "heic", "tif", "tiff", "gif", "bmp")
            and re.search(r"(?i)petici|radica|respuesta|anexo|captura|pantallazo|screenshot|constancia|sdqs|hoja|traslad|estado", x)]
    if look:
        print("\nIMAGES THAT MAY PROVE A FILING, A STATUS OR A TRANSFER (look at them): " + "; ".join(look))
    if unread(m):
        print("\nNO TEXT YET (rerun with --ocr or look at the pages): " + "; ".join(unread(m)))
    if doc:
        print("\nDEADLINES")
        for k, x, *_ in clock(doc, a.today):
            print(f"- {k}: {x}")
        live = [(p[0], p[1], re.sub(r"\[.*?\]", "", p[2]).strip("` —-")) for p in petitions(doc) if len(p) == 9 and word(p[6], STATUS) in ("term", "overdue", "moved")]
        live = [x for x in live if x[2]]
        if live:
            print("\nLOOK FOR NEWS of these numbers in Gmail and in the portal: " + "; ".join(f'{i} {who} "{no}"' for i, who, no in live))
    return 0


def deadline(a):
    if a.calendar_days:
        print(f"{a.start + dt.timedelta(a.calendar_days)} ({a.calendar_days} calendar days from {a.start})")
        return 0
    n = a.days or TERMS[a.type]
    if a.paused:
        used = between(add_days(a.start, 0)[0], a.paused)
        if not a.resumed:
            print(f"Suspended on {a.paused}, with {used} of {n} business days used. The other {max(0, n - used)} run from the day after the petition is completed")
        else:
            print(f"{resumed(a.start, n, a.paused, a.resumed)} (resumed: {used} of {n} business days were used by {a.paused}; the rest count from {a.resumed})")
        return 0
    d, skipped = add_days(a.start, n)
    print(f"{d} ({n} business days from {a.start}" + (", a non-business day, so counted from the next one" if not business(a.start) else "") + ")"
          + (". Holidays skipped: " + ", ".join(map(str, skipped)) if skipped else ""))
    if not a.days:
        if n == TERMS["documents"]:
            print(f"Follow up after: {follow_up(a.start)} ({TERMS['general']} business days; a courtesy, the legal term is the date above)")
        print(f"If the entity extends it, at most: {add_days(a.start, 2 * n)[0]}")
        print(f"If it isn't competent, it had to transfer it by: {add_days(a.start, 5)[0]}. If it was incomplete, it had to ask by: {add_days(a.start, 10)[0]}")
    return 0


def status(a):
    doc, _ = load(a.folder, REPORT)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    print(f"As of {a.today}")
    for k, x, *_ in clock(doc, a.today) or [("OK", "no deadline is running")]:
        print(f"- {k}: {x}")
    return 0


def wanted(folder, doc, today):
    """[{key, date, title}] one all-day event for each deadline that is still ahead"""
    who = {p[0]: re.sub(r"\s*\([^)]*\)", "", p[1]) for p in petitions(doc) if len(p) == 9}
    slug, out = norm(Path(folder).resolve().name).replace(" ", "-"), []
    for k, msg, key, d in clock(doc, today):
        if not key or d < today:
            continue
        i, what = key.split(":")
        if what == "file":
            v = next(v for v in moves(doc) if v[0] == i)
            title = f"Radicar a más tardar hoy: {v[3]} · {v[2]} · {v[1]}"
        else:
            title = {"due": "Vence la respuesta", "follow": "Reclamar respuesta si no ha llegado", "complete": "Responder a más tardar hoy lo que pidió la entidad"}[what] + f" · {i} {who[i]}"
        out.append({"key": f"[petitions:{slug}:{key}]", "date": str(d), "title": re.sub(r"[*`]", "", title)})
    return out


def calendar(a):
    doc, rec = load(a.folder, REPORT)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    now, was = wanted(a.folder, doc, a.today), {x: d for x, d in recorded(rec, "event").items()}
    for e in now:
        old = was.get(e["key"])
        print(("CREATE " if not old else "SAME   " if old == e["date"] else f"MOVE from {old} ") + json.dumps(e, ensure_ascii=False))
    for k, d in was.items():
        if k not in {e["key"] for e in now} and dt.date.fromisoformat(d) >= a.today:
            print(f"DELETE {k}, it was on {d} and no longer applies")
    if not now and not was:
        print("no deadline ahead")
    return 0


def arrange(a):
    """The names that a petition gets when it is filed. investigation-context moves the files, because it knows how to correct the paths in every guide"""
    folder = Path(a.folder).resolve()
    doc, _ = load(folder, REPORT)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    dirs, moves_ = {}, []
    for p in petitions(doc):
        if len(p) == 9 and word(p[6], STATUS) != "unfiled":
            for m in re.finditer(rf"`({petition_todo.TOP}/[^/`]+/)(D\d+)(_[^/`]+)/", p[8]):
                old = f"{m[1]}{m[2]}{m[3]}/"
                if (folder / old).is_dir():
                    dirs[old] = f"{m[1]}{p[0]}{m[3]}/"
    moves_ += [[x, y] for x, y in dirs.items()]
    for f, no in a.proof or []:
        p = (folder / f).resolve()
        if not p.is_file() or folder not in p.parents:
            sys.exit(f"NOTHING WAS RENAMED. Not a file of the folder: {f}")
        if not re.fullmatch(r"[A-Za-z0-9][\w.-]*", no) or not re.search(r"\d{4}", no):
            sys.exit(f"NOTHING WAS RENAMED. Not a filing number: {no}")
        rel = p.relative_to(folder).as_posix()
        home = rel.rsplit("/", 1)[0] + "/"
        to = f"{dirs.get(home, home)}constancia-{no}{p.suffix}"
        if to != rel:
            moves_.append([rel, to])
    if not moves_:
        print("NOTHING TO RENAME")
        return 0
    tool = HERE.parent.parent / "investigation-context" / "scripts" / "folder_map.py"
    if not tool.is_file():
        print("NOT RENAMED: investigation-context isn't installed, and it is the one that corrects the paths in the guides. Leave the names as they are: " + "; ".join(f"{x} -> {y}" for x, y in moves_))
        return 1
    with tempfile.TemporaryDirectory() as t:
        f = Path(t) / "moves.json"
        f.write_text(json.dumps(moves_, ensure_ascii=False), "utf-8")
        r = subprocess.run([sys.executable, "-B", str(tool), "move", str(folder), "--moves", str(f)], capture_output=True, text=True)
    print((r.stdout + r.stderr).strip())
    if r.returncode:
        return 1
    petition_todo.sync(folder)
    print("Run prepare again before check: the paths changed")
    return 0


def todo(a):
    petition_todo.sync(Path(a.folder).resolve())
    return 0


def check(a):
    folder = Path(a.folder).resolve()
    m = manifest(a.work)
    doc, rec = load(folder, REPORT)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    src = evidence(m)
    text = {s["path"]: text_of(a.work, s) for s in src}
    ours = {s["path"] for s in src if made_here(s)}       # our own drafts can't confirm a quote or a filing number
    flat, glued = {p: norm(t) for p, t in text.items() if p not in ours}, {p: solid(t) for p, t in text.items() if p not in ours}
    pics, blind = media(folder, m), {s["path"] for s in src if s["status"] != "ok"}
    every = set(text) | set(pics) | {c for s in src for c in s["copies"]} | {x for x, k in m["skipped"] if k == desk.KIND}      # the list of petitions: a box ticked by hand is the only sign of some filings
    fail, look = [], []
    for n in range(1, 8):
        if not section(doc, n):
            fail.append(f"section {n} is missing")
    ps, qs, ms = petitions(doc), questions(doc), moves(doc)
    if not ps:
        fail.append("section 2 has no petition rows (| P01 | ...)")
    pid = [p[0] for p in ps]
    for t in (pid, [q[0] for q in qs], [v[0] for v in ms]):
        fail += [f"{x} is repeated" for x in dict.fromkeys(t) if t.count(x) > 1]
    for p in ps:
        if len(p) != 9:
            fail.append(f"{p[0]}: the row has {len(p)} columns, not 9")
            continue
        i, st, kind, got, due, ev = p[0], word(p[6], STATUS), word(p[4], TERMS), day(p[3]), day(p[5]), events(doc, p[0])
        kinds = [word(e[1], EVENT) for e in ev if len(e) > 1]
        if not st:
            fail.append(f"{i}: unknown status '{p[6]}'")
        if st == "unfiled":
            look.append(f"{i}: a petition that isn't filed belongs in REQUESTS.md, not here. Take the row out once REQUESTS.md has its draft")
            continue
        for e in ev:
            if len(e) != 5:
                fail.append(f"{i}: the event of {e[0]} has {len(e)} columns, not 5")
            elif not word(e[1], EVENT):
                fail.append(f"{i}: unknown event '{e[1]}' on {e[0]}")
            elif not re.search(r"`[^`]+`|(?i:chat|gmail)|\[", e[4]):
                fail.append(f"{i}: the event of {e[0]} doesn't say where it comes from")
            for x in re.findall(r"`([^`]+)`", e[4] if len(e) == 5 else ""):
                if x not in every:
                    fail.append(f"{i}: the event of {e[0]} cites a file that isn't in the folder: {x}")
            if day(e[0]) and day(e[0]) > a.today:
                fail.append(f"{i}: the event of {e[0]} is in the future")
        if not ev:
            fail.append(f"{i}: section 3 has no events, not even its filing")
        no = re.sub(r"\[.*?\]", "", p[2]).strip("` —-")
        for x in re.split(r"\s*[;,]\s*", no) if no else []:
            named = any(solid(x) in solid(y.rsplit("/", 1)[-1]) and (folder / y).is_file() for y in re.findall(r"`([^`]+)`", p[8]))      # constancia-<number>.png
            if x and not named and not any(solid(x) in g for g in glued.values()):
                soft = pics or blind or "[" in p[2]
                (look if soft else fail).append(f"{i}: filing number {x} isn't in the text of any file" + (" (is it in an image or a scan, or only in the chat?)" if soft else ""))
        if not no and "[" not in p[2]:
            fail.append(f"{i}: no filing number and no mark saying it is missing")
        if not kind and "[" not in p[4]:
            fail.append(f"{i}: unknown type '{p[4]}'")
        waits = owed(doc, i) if st in ("term", "overdue") else []
        paused = bool(re.search(WAIT, p[5]))
        if waits and not paused:
            fail.append(f"{i}: the entity asked for something on {waits[0][1]} and it hasn't been answered, so the term is suspended: say it in Due")
        if paused and st in ("term", "overdue") and not waits:
            fail.append(f"{i}: Due says it is suspended, but no request to complete it is pending in the events")
        if got and kind and st != "moved" and not paused:
            exp, top = add_days(got, kind)[0], add_days(got, 2 * kind)[0]
            asks = [day(e[0]) for e in ev if len(e) > 1 and word(e[1], EVENT) in ("ask10", "ask30")]
            backs = [day(e[0]) for e in ev if len(e) > 1 and word(e[1], EVENT) == "done"]
            if re.search(BACK, p[5]) and len(asks) == len(backs) == 1:
                exp = resumed(got, kind, asks[0], backs[0])
            if due is None:
                fail.append(f"{i}: received {got}, so the due date can be computed: {exp}")
            elif re.search(r"(?i)exten|pr[oó]rrog", p[5]):
                ext = [day(e[0]) for e in ev if len(e) > 1 and word(e[1], EVENT) == "extended"]
                if not ext:
                    fail.append(f"{i}: extended, but the events don't say when the entity announced it")
                elif min(ext) > exp:
                    fail.append(f"{i}: the extension was announced on {min(ext)}, after the term ended on {exp}. It isn't valid: keep {exp}")
                if due > top:
                    look.append(f"{i}: extended to {due}, beyond the legal maximum of {top}. Say so in section 3")
            elif due != exp and len(asks) < 2:
                fail.append(f"{i}: due {due}, but it should be {exp} ({kind} business days from {got}). If the entity extended it, write 'extended' / 'prórroga'; if it was suspended and went on, 'resumed' / 'reactivado'")
        elif not got and "[" not in p[3]:
            fail.append(f"{i}: no reception date and no mark")
        if due and st == "term" and due < a.today and not paused:
            fail.append(f"{i}: it was due {due}, so it is overdue")
        if due and st == "overdue" and due >= a.today:
            fail.append(f"{i}: it isn't overdue until {due} has passed")
        if st in ("full", "part", "refused") and not day(p[7]):
            fail.append(f"{i}: answered, but without the date of the answer")
        if st in ("full", "part", "refused") and not {"reply", "refusal"} & set(kinds):
            fail.append(f"{i}: answered, but the events don't have the reply")
        if due and day(p[7]) and day(p[7]) > due and not re.search(r"(?i)\blate\b|tard[eí]|fuera de t[eé]rmino|extempor", p[7] + block(doc, i)):
            look.append(f"{i}: answered {day(p[7])}, after {due}. Say that it was late")
        gone = [e for e in ev if len(e) > 1 and word(e[1], EVENT) == "moved"]
        kids = [x[0] for x in ps if len(x) > 1 and i in re.findall(CHILD, x[1])]
        if (gone or st == "moved") and not kids:
            fail.append(f"{i}: it was forwarded, and no petition says '(from {i})' / '(de {i})'. The entity that received it needs its own row")
        if st == "moved" and not gone:
            fail.append(f"{i}: forwarded, but the events don't say when")
        for e in gone:
            if got and day(e[0]) > add_days(got, 5)[0]:
                look.append(f"{i}: forwarded on {e[0]}, after the 5 business days that ended on {add_days(got, 5)[0]}. Say that the transfer was late")
        if not re.findall(r"`([^`]+)`", p[8]):
            (look if re.search(r"(?i)chat|gmail|\[", p[8]) else fail).append(f"{i}: the Files column has no path in `backticks`")
        mine = [q for q in qs if q[0].startswith(i + ".")]
        if not mine:
            fail.append(f"{i}: section 3 has no question rows")
        v = {word(q[2], VERDICT) for q in mine if len(q) > 2}
        if st == "full" and v & (OPEN | {"wait"}):
            fail.append(f"{i}: marked as answered in full, but some questions aren't")
        if st in ("part", "refused") and mine and not v & OPEN and "moved" not in v:
            look.append(f"{i}: status '{p[6]}', but no question is open")
        if st == "overdue" and "wait" in v:
            fail.append(f"{i}: the term is over, so its questions are 'no answer', not 'pending'")
        listed = max([len(re.findall(r"(?m)^\s*(?:\d{1,2}(?:\.\d{1,2})*[.)\-]|[a-z]\))\s+\S", text.get(x, ""))) for x in re.findall(r"`([^`]+)`", p[8])
                      if x not in ours and re.search(SIGNS["petition"], " ".join(text.get(x, "").split()), re.I) and not re.search(SIGNS["reply"], " ".join(text.get(x, "").split()), re.I)] or [0])
        if listed > len(mine):
            look.append(f"{i}: the petition seems to have {listed} numbered items and there are {len(mine)} rows. Is a question missing?")
    plan = section(doc, 4)
    old = old_drafts(doc)
    if old:
        look.append(f"section 4 still holds the drafts of the old skill ({', '.join(old)}). They go to REQUESTS.md: investigation-petitions-builder brings them over")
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
            (look if v == "moved" and re.search(r"(?i)chat|gmail", q[4]) else fail).append(f"{q[0]}: '{q[2]}' needs the file it rests on, in `backticks`")
        if v == "moved" and not re.search(rf"P\d{{2,}}\.\d+[a-z]? \((?:was|antes) {re.escape(q[0])}\)", section(doc, 3)):
            fail.append(f"{q[0]}: forwarded, but no question of the new petition says '(was {q[0]})' / '(antes {q[0]})'")
        if v in OPEN and not q[5].strip(" —-"):
            fail.append(f"{q[0]}: '{q[2]}' without saying what is missing")
        if v in OPEN and not re.search(rf"\b{re.escape(q[0])}\b", plan):
            fail.append(f"{q[0]}: '{q[2]}', but section 4 has neither a move for it nor the reason not to pursue it")
        if v in ("evaded", "partial", "refused") and not QUOTE.search(q[3]):
            look.append(f"{q[0]}: '{q[2]}' without a quote of what the entity said")
        for z in QUOTE.findall(q[3]):
            z = z[0] or z[1]
            where = [c for c in cited if c in flat]
            if where and not quoted(z, [flat[c] for c in where]):
                (look if any(c in blind for c in where) else fail).append(f"{q[0]}: this quote isn't in {', '.join(where)}: “{z[:80]}”")
    wish, _ = load(folder, petition_files.REQUESTS)
    for v in ms:
        if len(v) != 7:
            fail.append(f"{v[0]}: the row has {len(v)} columns, not 7")
            continue
        st, d = word(v[6], MOVE), day(v[4])
        if not st:
            fail.append(f"{v[0]}: unknown state '{v[6]}'")
        if st in ("todo", "drafted") and d and str(d) not in section(doc, 1):
            fail.append(f"{v[0]}: its date, {d}, isn't in section 1")
        if re.search(r"(?i)insist|reposici|apelaci", v[3]) and st in ("todo", "drafted") and not d:
            fail.append(f"{v[0]}: a recurso without a date to file it by")
        x = re.search(rf"^### (D\d+)\b(?:(?!^### ).)*?\b{v[0]}\b", section(wish or "", 4), re.M | re.S)
        if st == "todo" and x:
            look.append(f"{v[0]}: REQUESTS.md already has it as {x[1]}, so its state is 'drafted' / 'redactada'")
    count = lambda k: len([q for q in qs if len(q) > 2 and k(word(q[2], VERDICT))])
    head = doc.split("\n## ")[0]
    for rx, n, what in ((r"(\d+) (?:petitions|peticiones)", len(ps), "petitions"), (r"(\d+) (?:questions|preguntas)", len(qs), "questions"),
                        (r"(\d+) (?:answered|respondidas?)", count(lambda v: v in ("ok", "absent")), "answered (including \"doesn't exist\")"),
                        (r"(\d+) (?:open|abiertas?)", count(lambda v: v not in ("ok", "absent", "moved")), "open (without the forwarded ones, which count in their new petition)")):
        x = re.search(rx, head)
        if x and int(x[1]) != n:
            fail.append(f"the header says {x[0]}, but the tables have {n} {what}")
    for x in dict.fromkeys(x for n in (2, 3) for x in re.findall(r"`([^`\n]+\.\w{2,5})`", section(doc, n))):
        if x.lower().endswith(".zip") and (folder / x).is_file():
            continue
        if x not in every and not re.search(r"(?i)not received|no recibido|falta|missing|removed|retirad|plan\.md", next((l for l in doc.splitlines() if f"`{x}`" in l), "")):
            fail.append(f"cited file that isn't in the folder: {x}")
    diff = compare({s["path"]: s["sha"] for s in src} | pics, before(folder, rec) | recorded(rec, "media")) if rec else None
    log = section(doc, 7)
    if diff:
        for k in ("new", "changed", "removed"):
            fail += [f"{k} file missing from the update log: {x}" for x in diff[k] if x not in log and not (k == "new" and x in ours)]
        for x in recorded(rec, "row"):
            if x not in pid and x not in [q[0] for q in qs] and x not in [v[0] for v in ms] and x not in log:
                fail.append(f"{x} disappeared without a line in the log")
    for x in dict.fromkeys(re.findall(r"(?i)(?:c\.?\s?c\.?|c[eé]dula)[^\n\d]{0,25}\d[\d.]{6,}|(?<!\d)3\d{2}[ -]?\d{3}[ -]?\d{4}(?!\d)", doc)):
        look.append(f"personal data? '{x.strip()}' (use a placeholder)")
    used = " ".join(section(doc, n) for n in (2, 3, 4, 6, 7))
    for s in src:
        if s["path"] not in used and s["path"] not in ours and re.search("|".join(SIGNS[k] for k in ("petition", "reply", "filing proof")), " ".join(text[s["path"]].split()), re.I):
            look.append(f"looks like a petition or a reply and isn't mentioned: {s['path']}")
    fail += petition_todo.problems(folder)
    look += petition_todo.warnings(folder) + petition_todo.ticked(folder)
    print(f"{len(ps)} petitions, {len(qs)} questions, {len(ms)} moves")
    print("FAIL\n" + "\n".join(f"- {x}" for x in fail) if fail else "PASS")
    if look:
        print("REVIEW\n" + "\n".join(f"- {x}" for x in look))
    for k, x, *_ in clock(doc, a.today):
        print(f"{k}: {x}")
    return 1 if fail else 0


def stamp(a):
    folder = Path(a.folder).resolve()
    m = manifest(a.work)
    doc, rec = load(folder, REPORT)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    was = [f"made {x}" for x in re.findall(r"^made (.+)$", rec, re.M)]         # how the other skills know a Word file that another program saved
    made = [f"made {s['path']}" for s in evidence(m) if made_here(s)]
    ev = {e["key"]: e["date"] for e in wanted(folder, doc, a.today)} if a.calendar else recorded(rec, "event")
    out = list(dict.fromkeys(made + [x for x in was if (folder / x[5:]).is_file()])) + [f"file {s['sha']} {s['path']}" for s in evidence(m)] + [f"media {h} {x}" for x, h in media(folder, m).items()] + \
        [f"row - {r[0]}" for r in petitions(doc) + questions(doc) + moves(doc)] + [f"event {d} {k}" for k, d in ev.items()]
    (folder / REPORT).write_text(f"{doc.rstrip()}\n\n<!-- investigation-petitions record: what the last run covered. Don't edit; the next run uses it.\n"
                                 f"date: {a.today}\n" + "\n".join(out) + "\n-->\n", "utf-8")
    print(f"recorded {len(evidence(m))} files, {len(petitions(doc))} petitions and {len(ev)} calendar events in {REPORT}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    date = dt.date.fromisoformat
    for c in ("prepare", "deadline", "status", "calendar", "arrange", "todo", "check", "stamp"):
        p = sub.add_parser(c)
        if c == "deadline":
            p.add_argument("--from", dest="start", type=date, required=True)
            g = p.add_mutually_exclusive_group(required=True)
            g.add_argument("--type", choices=TERMS)
            g.add_argument("--days", type=int)
            g.add_argument("--calendar-days", type=int)
            p.add_argument("--paused", type=date, help="the day the entity asked to complete the petition")
            p.add_argument("--resumed", type=date, help="the day it was completed")
            continue
        p.add_argument("folder")
        p.add_argument("--today", type=date, default=bogota())
        if c in ("prepare", "check", "stamp"):
            p.add_argument("--work", required=True)
        if c == "prepare":
            p.add_argument("--ocr", action="store_true")
        if c == "arrange":
            p.add_argument("--proof", nargs=2, action="append", metavar=("FILE", "NUMBER"))
        if c == "stamp":
            p.add_argument("--calendar", action="store_true")
    a = ap.parse_args()
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    sys.exit({"prepare": prepare, "deadline": deadline, "status": status, "calendar": calendar, "arrange": arrange, "todo": todo, "check": check, "stamp": stamp}[a.cmd](a))
