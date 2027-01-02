"""Reads the investigation folder for TODO.md, and protects the tasks that are already there. Standard library only.

  prepare <folder> --work <dir>    what is new, what the guides have pending, what looks finished. Keeps a copy of TODO.md in <dir>
  new-id  <folder> [n]             IDs that aren't used in TODO.md
  check   <folder> --work <dir>    compares TODO.md with that copy: nothing lost, every tick with its proof, deadlines equal to the guides
  stamp   <folder> --work <dir>    check, and then the record that the next run compares with

It never edits a task. It only writes, with stamp, the "> Updated" line of TODO.md and the record at its end.
"""
import argparse, datetime, hashlib, os, re, secrets, sys
from collections import Counter, defaultdict
from pathlib import Path

ME = "investigation-todo"
FILE = "TODO.md"
GUIDES = ["PLAN.md", "CONTEXT.md", "REQUESTS.md", "PETITIONS.md", "INTERVIEWS.md", "FIELDWORK.md", "SECOP.md", "DATA.md", "SPECIES.md", "DRAFT.md", "FACTCHECK.md", "POST.md"]
WORKING = {"README.md", "AGENTS.md", "CLAUDE.md", FILE}
LIST = "derechos_de_peticion/TODO.md"
RECORD = re.compile(r"\n*<!-- investigation-todo record\b.*?-->[ \t]*\n?", re.S)
ANY_RECORD = re.compile(r"\n*<!-- [\w-]+ record\b.*?-->\s*", re.S)
TASK = re.compile(r"[-*+] \[([ xX])\]\s+(.*)")
ID = re.compile(r"TODO-[0-9a-f]{4,}")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
FIELDS = ("Priority", "Status", "Added", "Proposed approach", "Context")
LINK = re.compile(r"`([A-Z]+\.md)`((?:[\s,;]*(?:and |y )?\b[A-Z]{1,2}\d+(?:\.\d+)?\b)+)")
ITEM = re.compile(r"\b[A-Z]{1,2}\d+\b")
P_OPEN = {"in term", "overdue", "en término", "vencida"}
M_OPEN = {"to draft", "drafted", "por redactar", "redactada"}
CANCELLED = re.compile(r"(?i)\b(?:cancell?ed|cancelad[ao])\b")
DROPPED = re.compile(r"(?i)\b(?:dropped|descartad[ao])\b")
CONFIRMED = re.compile(r"(?i)\b(?:confirmed by|confirmad[ao] por)\b")
OLD_RULE = "Petition deadlines live in `PETITIONS.md`, and the gaps of each guide in that guide. Don't copy them here."


def h8(b):
    return hashlib.sha256(b).hexdigest()[:8]


def read(p):
    return p.read_text("utf-8-sig", "replace") if p.is_file() else ""


# ---------- TODO.md

def parse(text):
    """Tasks and loose lines. A task is its line and everything indented below it, blank lines inside included"""
    lines = RECORD.sub("\n", text).split("\n")
    tasks, loose, sec, fence, i = [], [], "", False, 0
    while i < len(lines):
        s = lines[i]
        if s.lstrip().startswith("```"):
            fence = not fence
        m = None if fence else TASK.match(s)
        if m:
            block, j = [s], i + 1
            while j < len(lines):
                if lines[j].strip() == "":
                    k = j
                    while k < len(lines) and lines[k].strip() == "":
                        k += 1
                    if k < len(lines) and lines[k][:1] in " \t":
                        block += lines[j:k]
                        j = k
                        continue
                    break
                if lines[j][:1] not in " \t":
                    break
                block.append(lines[j])
                j += 1
            block = [x.rstrip() for x in block]
            ident, title = ID.search(s), re.search(r"\*\*(.+?)\*\*", s)
            t = {"done": m[1] in "xX", "id": ident[0] if ident else "", "title": title[1] if title else m[2].strip(), "block": block, "sec": sec}
            t["fields"] = {}
            for x in block[1:]:
                f = re.match(r"\s+[-*+] \*\*(.+?):?\*\*:?\s*(.*)", x)
                if f:
                    t["fields"].setdefault(f[1].rstrip(":"), f[2])
            t["mine"] = ME in t["fields"].get("Added", "")
            t["key"] = t["id"] or "text " + h8(re.sub(r"\W+", " ", m[2]).strip().lower().encode())
            t["sum"] = h8("\n".join(x for x in block if x).encode())
            tasks.append(t)
            i = j
            continue
        h = re.match(r"##\s+(.*)", s)
        if h and not fence:
            sec = h[1].strip()
        if s.strip():
            loose.append((sec, s.rstrip()))
        i += 1
    return tasks, loose


def record(text):
    m = RECORD.search(text)
    out = {"date": "", "tasks": {}, "files": {}}
    for l in (m[0].splitlines() if m else []):
        if l.startswith("date: "):
            out["date"] = l[6:].strip()
        elif l.startswith("t|"):
            _, key, box, hand, dig, title = l.split("|", 5)
            out["tasks"][key] = (box == "x", dig, title, hand == "hand")
        elif l.startswith("f|"):
            _, dig, rel = l.split("|", 2)
            out["files"][rel] = dig
    return out


def free(t, rec):
    """Whether this skill may rewrite the task: it wrote it, and nobody else has ever edited it"""
    r = rec["tasks"].get(t["key"])
    return bool(t["mine"] and r and r[1] == t["sum"] and not r[3])


def is_next(sec):
    return bool(re.match(r"(?i)(?:next|siguiente|lo que sigue|ahora)\b", sec))


# ---------- the folder

def scan(folder):
    """{path: hash}. Photos and videos are one line per folder, with their number and size"""
    out, media = {}, defaultdict(lambda: [0, 0])
    for d, dirs, names in os.walk(folder):
        dirs[:] = sorted(x for x in dirs if not x.startswith(".") and x not in ("node_modules", "__pycache__", "_to_delete"))
        for n in sorted(names):
            p = Path(d) / n
            rel = p.relative_to(folder).as_posix()
            if n.startswith((".", "~$")) or rel in WORKING or p.is_symlink():
                continue
            size = p.stat().st_size
            if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".heic", ".tif", ".tiff", ".raw", ".dng", ".mp4", ".mov", ".avi", ".mts") and not re.search(r"(?i)constancia|derechos_de_peticion|respuestas", rel):
                k = p.parent.relative_to(folder).as_posix() + "/ (photos and videos)"
                media[k][0] += 1
                media[k][1] += size
            elif rel in GUIDES:
                out[rel] = h8(ANY_RECORD.sub("\n", read(p)).strip().encode())
            else:
                out[rel] = h8(p.read_bytes()) if size < 30_000_000 else f"s{size:x}"
    out.update({k: f"{n}x{s:x}" for k, (n, s) in media.items()})
    return out


def section(doc, n):
    m = re.search(rf"^## {n}\.[^\n]*\n(.*?)(?=^## |\Z)", doc, re.M | re.S)
    return m[1] if m else ""


def rows(text, prefix):
    for l in text.splitlines():
        c = [x.strip().replace("\\|", "|") for x in re.split(r"(?<!\\)\|", l.strip())[1:-1]] if l.strip().startswith("|") else []
        if c and re.fullmatch(rf"{prefix}\d+", c[0]):
            yield c


def guide_items(folder):
    """{(guide, id): {state: open | done | cancelled, label, date}}. The date is the one the guide gives, or nothing"""
    out = {}

    def add(g, i, state, label, date=""):
        d = DATE.search(date or "")
        out[g, i] = {"state": state, "label": label, "date": d[0] if d else ""}

    doc = read(folder / "PETITIONS.md")
    for c in rows(section(doc, 2), "P"):
        if len(c) >= 7:
            open_ = c[6].lower() in P_OPEN
            add("PETITIONS.md", c[0], "open" if open_ else "done", f"{c[1]} · {c[6]}", c[5] if open_ else "")
    for c in rows(section(doc, 4), "M"):
        if len(c) >= 7:
            word = re.sub(r"\s*\(.*", "", c[6]).lower()
            state = "open" if word in M_OPEN else "cancelled" if DROPPED.search(word) else "done"
            add("PETITIONS.md", c[0], state, f"{c[3]} to {c[2]} over {c[1]} · {c[6]}", c[4] if state == "open" else "")
    for m in re.finditer(r"^### (D\d+)\s*·?\s*(.*)$", section(read(folder / "REQUESTS.md"), 4), re.M):
        filed = re.search(r"\(P\d+\)", m[2])
        add("REQUESTS.md", m[1], "done" if filed else "open", m[2].strip() + (" · filed" if filed else " · draft"))
    for g, n, table in (("INTERVIEWS.md", 2, 3), ("FIELDWORK.md", 1, 5)):
        doc, letter = read(folder / g), "E" if g[0] == "I" else "V"
        for m in re.finditer(rf"^[-*] \[([ xX])\] ({letter}\d+)\b\s*·?\s*(.*)$", section(doc, n), re.M):
            state = "open" if m[1] == " " else "cancelled" if CANCELLED.search(m[3]) else "done"
            add(g, m[2], state, m[3][:140], m[3] if state == "open" else "")
        for c in rows(section(doc, table), letter):
            word = f" · {c[5]}" if letter == "V" and len(c) > 5 else ""
            add(g, c[0], "done", (c[1] if len(c) > 1 else "") + word)
    for c in rows(section(read(folder / "DATA.md"), 2), "D"):
        if len(c) >= 9:
            pending = c[8].lower() in ("not cleaned", "sin limpiar")
            add("DATA.md", c[0], "open" if pending else "done", f"{c[1]} · {c[8]}")
    return out


def links(t):
    """The guide items that a task follows: `PETITIONS.md` P01, M02"""
    text = " ".join(t["block"])
    return {(g, i) for g, ids in LINK.findall(text) for i in ITEM.findall(ids)}


def waits(t, items):
    """Another item that the task follows is still open: a partial visit with the one that completes it"""
    return any(items.get(k, {}).get("state") == "open" for k in links(t))


def boxes(folder):
    """Open boxes of the guides that have no ID"""
    for g in GUIDES + [LIST]:
        for l in ANY_RECORD.sub("\n", read(folder / g)).splitlines():
            m = re.match(r"\s*[-*] \[ \]\s+(.*)", l)
            if m and not re.match(r"[EV]\d+\b", m[1]):
                yield g, m[1]


# ---------- commands

def deadline_problems(tasks, items):
    for t in tasks:
        if t["done"]:
            continue
        name, line = f"{t['key']} ({t['title']})", t["fields"].get("Deadline", "")
        cited = {(g, i) for g, ids in LINK.findall(line) for i in ITEM.findall(ids)}
        for k in sorted(cited):
            want, got = items.get(k), DATE.search(line)
            if not want:
                yield f"{name}: its deadline cites {k[0]} {k[1]}, which isn't there"
            elif want["date"] and (not got or got[0] != want["date"]):
                yield f"{name}: says {got[0] if got else 'no date'}, {k[0]} {k[1]} says {want['date']}"
            elif not want["date"]:
                yield f"{name}: {k[0]} {k[1]} has no open deadline any more ({want['label']})"
        if t["mine"] and not line:
            for k in sorted(links(t)):
                if items.get(k, {}).get("date") and items[k]["state"] == "open":
                    yield f"{name}: lacks the deadline of {k[0]} {k[1]}, {items[k]['date']}"


def prepare(folder, work, _):
    if not (folder / "PLAN.md").is_file():
        old = folder / "investigation-plan.md"
        print(f"NO PLAN.md in {folder}." + (" There is an investigation-plan.md, its old name." if old.is_file() else " Run investigation-plan first."))
        return 1
    work.mkdir(parents=True, exist_ok=True)
    copy, now = work / "before.md", read(folder / FILE)
    if copy.is_file():
        print(f"COPY KEPT: {copy} is from an earlier prepare, and check compares with it. For a new run use an empty --work")
        now = read(copy)
    else:
        copy.write_text(now, "utf-8")
    tasks, _loose = parse(now)
    rec, files, items = record(now), scan(folder), guide_items(folder)
    first = not rec["date"]
    print("FIRST RUN" + (" (TODO.md exists, written by others)" if tasks else "") if first else f"UPDATE of the run of {rec['date']}")

    print("\n== TASKS")
    for t in tasks:
        who = re.sub(rf"^{DATE.pattern}\s*(?:by|por)?\s*", "", t["fields"].get("Added", "")) or "by hand"
        flags = []
        if not first:
            old = rec["tasks"].get(t["key"])
            if not old:
                flags.append("ADDED SINCE")
            else:
                if t["done"] and not old[0]:
                    flags.append("TICKED SINCE")
                if old[0] and not t["done"]:
                    flags.append("UNTICKED BY HAND")
                if t["sum"] != old[1] and t["done"] == old[0]:
                    flags.append("EDITED SINCE")
        if t["mine"] and not t["done"] and not free(t, rec):
            flags.append("KEEP ITS WORDS")
        print(f"[{'x' if t['done'] else ' '}] {t['id'] or 'no ID'} · {t['title'][:110]} · {who}" + (f" · {', '.join(flags)}" if flags else ""))
    here = {t["key"] for t in tasks}
    for k, (_d, _s, title, _h) in rec["tasks"].items():
        if k not in here:
            print(f"GONE SINCE LAST RUN: {k} · {title}. Somebody deleted it: don't restore it, tell the user")
    if not tasks:
        print("none")

    old, new = rec["files"], files
    if first:
        print("\n== FILES (all of them, by folder)")
        by = defaultdict(list)
        for f in new:
            by["" if "/" not in f else f.rsplit("/", 1)[0]].append(f)
        for d in sorted(by):
            for f in by[d][:40]:
                print("  " + f)
            if len(by[d]) > 40:
                print(f"  ... and {len(by[d]) - 40} more in {d}/")
    else:
        print("\n== FILES SINCE THE LAST RUN")
        gone, came, any_ = {f for f in old if f not in new}, [f for f in new if f not in old], False
        for f in came:
            src = next((g for g in sorted(gone) if old[g] == new[f]), None)
            gone.discard(src)
            print(f"MOVED: {src} -> {f}" if src else f"NEW: {f}")
            any_ = True
        for f in new:
            if f in old and old[f] != new[f]:
                print(f"CHANGED: {f}")
                any_ = True
        for f in sorted(gone):
            print(f"REMOVED: {f}")
            any_ = True
        if not any_:
            print("NOTHING NEW in the files")

    linked = defaultdict(list)
    for t in tasks:
        for k in links(t):
            linked[k].append(t)
    print("\n== GUIDES AGAINST TASKS")
    said = False
    for k, it in items.items():
        who = linked.get(k, [])
        if it["state"] == "open" and not who:
            print(f"NOT IN TODO: {k[0]} {k[1]} · {it['label']}" + (f" · {it['date']}" if it["date"] else ""))
            said = True
        for t in who:
            if it["state"] != "open" and not t["done"] and not waits(t, items):
                print(f"{'LOOKS DONE' if it['state'] == 'done' else 'CANCELLED IN THE GUIDE'}: {t['key']} ({t['title']}) <- {k[0]} {k[1]} · {it['label']}")
                said = True
            if it["state"] == "open" and t["done"]:
                print(f"DONE HERE, OPEN IN THE GUIDE: {t['key']} ({t['title']}) <- {k[0]} {k[1]} · {it['label']}")
                said = True
    for g, l in boxes(folder):
        print(f"OPEN BOX: {g} · {l[:200]}")
        said = True
    for x in deadline_problems(tasks, items):
        print(f"DEADLINE: {x}")
        said = True
    if not said:
        print("nothing to settle")
    if OLD_RULE in read(folder / "AGENTS.md"):
        print("\nOLD RULE IN AGENTS.md: section 8 forbids copying deadlines. See 'The rule in AGENTS.md' in SKILL.md")
    return 0


def new_id(folder, _work, a):
    used, out = set(ID.findall(read(folder / FILE))), []
    while len(out) < a.n:
        x = f"TODO-{secrets.token_hex(2)}"
        if x not in used:
            used.add(x)
            out.append(x)
    print("\n".join(out))
    return 0


def check(folder, work, a, quiet=False):
    fails, review, copy = [], [], work / "before.md"
    if not copy.is_file():
        print(f"FAIL: no copy in {work}. Run prepare before editing TODO.md, always with the same --work")
        return 1
    if not (folder / FILE).is_file():
        print("FAIL: TODO.md doesn't exist")
        return 1
    was, is_ = read(copy), read(folder / FILE)
    old, old_loose = parse(was)
    new, new_loose = parse(is_)
    rec, items = record(was), guide_items(folder)

    ids = Counter(t["id"] for t in new if t["id"])
    fails += [f"{i} is used by {n} tasks" for i, n in ids.items() if n > 1]
    pool = defaultdict(list)
    for t in new:
        pool[t["key"]].append(t)
    known = set()
    for o in old:
        name = f"{o['key']} ({o['title']})"
        got = pool.get(o["key"], [])
        n = next((x for x in got if id(x) not in known), None)
        if n is None:
            fails.append(f"LOST: {name}. Put it back as it was: {o['block'][0]}")
            continue
        known.add(id(n))
        a_, b_ = [x for x in o["block"] if x], [x for x in n["block"] if x]
        if o["done"]:
            if a_ != b_:
                fails.append(f"{name} was finished, and its text changed or its box was unticked. A finished task only moves")
            continue
        body = lambda s: re.sub(r"^([-*+]) \[[ xX]\]", r"\1 [ ]", s)
        if free(o, rec):
            if n["title"] != o["title"]:
                fails.append(f"{name}: its title changed to '{n['title']}'. Keep it, so that people recognise it, and put what is new in the text")
            if n["fields"].get("Added") != o["fields"].get("Added"):
                fails.append(f"{name}: its Added line changed")
        else:
            left = Counter(body(x) for x in b_)
            for x in a_:
                f = re.match(r"\s+[-*+] \*\*(.+?):?\*\*", x)
                field = f[1].rstrip(":") if f else ""
                if field == "Status" or field == "Deadline" and LINK.search(x):
                    continue
                if left[body(x)] <= 0:
                    fails.append(f"{name} was written or edited by somebody else, and this line is missing or changed: {x.strip()}")
                left[body(x)] -= 1
        if n["done"]:
            r = n["fields"].get("Resolved", "")
            proof(folder, n, r, fails, review)
            if DROPPED.search(r) and not o["mine"] and not CONFIRMED.search(r):
                fails.append(f"{name} isn't from {ME}: only the user can drop it. Ask")

    for t in new:
        if id(t) in known:
            continue
        name = f"{t['key']} ({t['title']})"
        if not t["id"]:
            fails.append(f"new task without an ID: {t['title']}")
        for f in FIELDS:
            if not t["fields"].get(f):
                fails.append(f"{name}: lacks {f}")
        if t["fields"].get("Priority") and not re.match(r"P[0-3]\b", t["fields"]["Priority"]):
            fails.append(f"{name}: Priority must be P0, P1, P2 or P3")
        if t["fields"].get("Status") and not re.match(r"(open|in-progress|blocked)\b", t["fields"]["Status"]):
            fails.append(f"{name}: Status must be open, in-progress or blocked")
        if not (t["mine"] and DATE.match(t["fields"].get("Added", ""))):
            fails.append(f"{name}: Added must be 'YYYY-MM-DD by {ME}'")
        if t["done"]:
            proof(folder, t, t["fields"].get("Resolved", ""), fails, review)

    left = Counter(s for _, s in new_loose)
    for sec, s in old_loose:
        mine = s.startswith("> Updated") or s.startswith("> Actualizado") or is_next(sec) and ID.search(s)
        if left[s] <= 0 and not mine:
            if not s.startswith("#"):
                fails.append(f"LOST: a line that was there is missing: {s}")
            elif any(o["sec"] == s.lstrip("# ") and any(n["key"] == o["key"] and not n["done"] for n in new) for o in old):
                review.append(f"heading that was there, with tasks still open, is missing: {s}")
        left[s] -= 1

    by = {t["id"]: t for t in new if t["id"]}
    nexts = [i for sec, s in new_loose if is_next(sec) for i in ID.findall(s)[:1]]
    opened = [t for t in new if not t["done"]]
    if opened and not nexts:
        fails.append("there are open tasks and '## Next' names none")
    if len(nexts) > 7:
        fails.append(f"'## Next' has {len(nexts)} tasks; 7 at most")
    for i in nexts:
        if i not in by:
            fails.append(f"'## Next' names {i}, which doesn't exist")
        elif by[i]["done"]:
            fails.append(f"'## Next' names {i} ({by[i]['title']}), which is finished")
        elif by[i]["fields"].get("Status", "").startswith("blocked"):
            fails.append(f"'## Next' names {i} ({by[i]['title']}), which is blocked: name what unblocks it")
    for t in new:
        for i in set(ID.findall(" ".join(t["block"]))) - {t["id"]} - set(by):
            fails.append(f"{t['key']} ({t['title']}) refers to {i}, which doesn't exist")
    fails += ["deadline of " + x for x in deadline_problems(new, items)]

    linked = defaultdict(list)
    for t in new:
        for k in links(t):
            linked[k].append(t)
    for k, it in items.items():
        if it["state"] == "open" and k not in linked:
            fails.append(f"no task follows {k[0]} {k[1]} · {it['label']}")
        for t in linked.get(k, []):
            if it["state"] != "open" and not t["done"] and not waits(t, items):
                review.append(f"{t['key']} ({t['title']}) is open and {k[0]} {k[1]} isn't: {it['label']}")
    titles = Counter(re.sub(r"\W+", " ", t["title"]).strip().lower() for t in opened)
    review += [f"{n} open tasks are called '{x}'" for x, n in titles.items() if n > 1]

    for x in fails:
        print("FAIL: " + x)
    for x in review:
        print("REVIEW: " + x)
    done = sum(t["done"] for t in new)
    if not fails and not quiet:
        print(f"OK: {len(new)} tasks, {done} finished, {len(new) - done} open; the {len(old)} that were there are still there")
    return 1 if fails else 0


def proof(folder, t, r, fails, review):
    name = f"{t['key']} ({t['title']})"
    if not DATE.match(r):
        fails.append(f"{name}: ticked without '**Resolved:** YYYY-MM-DD — <what changed>'")
        return
    if CONFIRMED.search(r) or DROPPED.search(r):
        return
    paths = [re.sub(r":\d+$", "", x) for x in re.findall(r"`([^`]+)`", r)]
    real = [x for x in paths if (folder / x).exists() and (folder / x).resolve().is_relative_to(folder)]
    if not real:
        fails.append(f"{name}: ticked without a file of the folder that proves it, or 'confirmed by <who>'")
    elif all(x in GUIDES or x == LIST for x in real):
        review.append(f"{name}: its only proof is a guide ({', '.join(real)}). Cite the original file, unless the task was to make that guide")


def stamp(folder, work, a):
    if check(folder, work, a):
        print("NOT STAMPED")
        return 1
    text = read(folder / FILE)
    tasks, _ = parse(text)
    was = read(work / "before.md")
    rec = record(was)
    hand = {t["key"] for t in parse(was)[0] if not free(t, rec)}          # for good: what a person edited once stays theirs
    body = [f"date: {a.today}"]
    body += [f"t|{t['key']}|{'x' if t['done'] else ' '}|{'hand' if t['key'] in hand else ''}|{t['sum']}|{t['title'].replace('-->', '')}" for t in tasks]
    body += [f"f|{h}|{f}" for f, h in scan(folder).items() if "-->" not in f and "\n" not in f]
    done = sum(t["done"] for t in tasks)
    head = f"> Updated {a.today} · {len(tasks) - done} open · {done} finished"
    text = RECORD.sub("\n", text)
    text = re.sub(r"(?m)^> (?:Updated|Actualizado)\b.*$", head, text, count=1) if re.search(r"(?m)^> (?:Updated|Actualizado)\b", text) else re.sub(r"(?m)^(?=## )", head + "\n\n", text, count=1)
    (folder / FILE).write_text(text.rstrip() + f"\n\n<!-- {ME} record: what the last run saw. Don't edit; the next run uses it.\n" + "\n".join(body) + "\n-->\n", "utf-8")
    print("STAMPED")
    return 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["prepare", "new-id", "check", "stamp"])
    p.add_argument("folder")
    p.add_argument("n", nargs="?", type=int, default=1)
    p.add_argument("--work")
    p.add_argument("--today", default=str(datetime.date.today()))
    a = p.parse_args()
    folder = Path(a.folder).expanduser().resolve()
    if not folder.is_dir():
        sys.exit(f"{folder} isn't a folder")
    if a.command != "new-id" and not a.work:
        sys.exit("--work is needed: a temporary folder outside the investigation")
    work = Path(a.work).expanduser().resolve() if a.work else None
    if work and work.is_relative_to(folder):
        sys.exit("--work must be outside the investigation folder")
    sys.exit({"prepare": prepare, "new-id": new_id, "check": check, "stamp": stamp}[a.command](folder, work, a))
