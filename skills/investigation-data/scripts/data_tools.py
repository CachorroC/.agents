#!/usr/bin/env python3
"""Helper for the investigation-data skill. Deciding what a column means and what is an error is yours; this reads, compares, repeats and verifies.

  prepare <folder> --work <dir> [--ocr]      read every file, list the tables and say what changed since the last run
  inspect <folder> "<file>" [--sheet x] [--header n] [--delimiter ;]    what is wrong with a table, before cleaning it
  run     <folder> [D01 figures ...]         redo the recipes and print the rows for DATA.md, and which figures moved
  check   <folder> --work <dir>              repeat everything from the raw files in another place and compare it with data/ and DATA.md
  stamp   <folder> --work <dir>              last step: record what this run covered

Only run writes in data/, and only stamp writes in DATA.md (a hidden block at the end).
folder_tools.py, beside this file, is the reader of investigation-context.
"""
import argparse, csv, datetime as dt, difflib, hashlib, json, os, re, shutil, signal, subprocess, sys, tempfile
from collections import Counter, defaultdict
from itertools import islice
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import post_files as posts
sys.dont_write_bytecode = True
import datakit as kit
from datakit import blank, fold, show

REPORT = "DATA.md"
OURS = re.compile(r"^data/(?:(?:clean|log)/D\d{2,}-[^/]+\.csv|log/written\.csv|recipes/(?:D\d{2,}-[^/]+|figures|datakit)\.py|figures\.csv)$")      # made by this skill. data/extracted/ is a copy of a source
CHAIN = {"plan.md", "investigation-plan.md", "context.md", "draft.md", "investigation-draft.md", "factcheck.md", "investigation-factcheck.md", "petitions.md", "investigation-petitions.md",
         "secop.md", "interviews.md", "fieldwork.md", "species.md"}
OTHERS = re.compile(r"^(?:fieldwork/data/[^/]+\.csv|(?:secop|species)/[^/]+\.json)$")       # kept by another skill: they can be used, never cleaned here
TABLES = ("csv", "tsv", "xlsx", "xlsm", "json", "geojson", "sqlite", "sqlite3", "db", "gpkg", "xls", "ods")
READS = TABLES[:-2]
RECORD = re.compile(r"\n*<!-- investigation-data record\b.*?-->\s*", re.S)
RECORD_ANY = re.compile(r"<!-- investigation-\w+ record\b.*?-->", re.S)
MARK = re.compile(r"\[(?:FALTA|MISSING|POR CONFIRMAR|TO CONFIRM)[^\]]*\]", re.I)
NONE = {"", "—", "-", "–"}
CLEAN = {"clean", "limpio"}
STATUS = CLEAN | {"as is", "tal cual", "not cleaned", "sin limpiar", "superseded", "reemplazado", "not relevant", "no relevante"}
COLS = {2: 10, 3: 6, 4: 5, 5: 6, 6: 8}                                          # columns of the table of each section
PERSON = re.compile(r"(?i)c[eé]dula|\bcc\b|documento[ _]?(?:de[ _]?)?ident|n[uú]m(?:ero)?[ _]?(?:de[ _]?)?doc|nombres?[ _](?:y[ _]|completo|(?:del?[ _](?:la[ _])?)?(?:peticionari|usuari|persona|ciudadan|denunciante|quejos|solicitante|beneficiari|propietari|contacto))|^nombres?$|apellido|tel[eé]fono|celular|correo|e-?mail|direcci[oó]n|fecha[ _]?(?:de[ _]?)?nacimiento|full[ _]name|phone|address|birth")
VALUE_PERSON = re.compile(r"[\w.+-]+@[\w-]+\.\w+|(?<!\d)3[0-5]\d[ -]?\d{3}[ -]?\d{4}(?!\d)")
CUTS = {1000: "the default limit of the datos.gov.co API", 5000: "a usual download limit", 10000: "a usual download limit", 50000: "a usual API limit", 65535: "the limit of .xls", 65536: "the limit of .xls",
        1048575: "the limit of Excel", 1048576: "the limit of Excel"}
SAY_TOTAL = re.compile(r"(?i)^\s*(?:gran |sub)?total(?:es)?\b")


def h8(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()[:8]


def setroot(folder):
    kit.ROOT, kit.OUT = folder, folder / "data"
    return folder


# ---------- files ----------

def manifest(work):
    f = Path(work) / "manifest.json"
    if not f.exists():
        sys.exit("run prepare first (no manifest in --work)")
    return json.loads(f.read_text("utf-8"))


def sources(m):
    out = []
    for s in m["sources"]:
        paths = [s["path"], *s["copies"]]
        real = [p for p in paths if not OURS.match(p) and p != REPORT and p.lower() not in CHAIN]
        if real:                                     # a clean table identical to its raw file must not hide the raw file
            out.append({**s, "path": real[0], "copies": real[1:]})
    return out


def chain(folder):
    return {p.name: h8(RECORD_ANY.sub("", p.read_text("utf-8-sig", "replace"))) for p in sorted(folder.iterdir()) if p.is_file() and p.name.lower() in CHAIN}


def made(folder):
    """What this skill keeps in data/ -> hash. The logs follow from the rest"""
    return {r: h8(p.read_bytes()) for p in sorted((folder / "data").rglob("*")) if p.is_file() for r in [p.relative_to(folder).as_posix()] if OURS.match(r) and "/log/" not in r}


def load(folder):
    f = folder / REPORT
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
            d["changed"] += [x] * (was[x] != h)
            continue
        old = next((y for y in left if was[y] == h), None)
        if old:
            left.remove(old)
            d["moved"].append((old, x))
        else:
            d["new"].append(x)
    d["removed"] = left
    return d


# ---------- DATA.md ----------

def section(doc, n):
    x = re.search(rf"^## {n}\b.*?(?=^## \d|\Z)", doc, re.M | re.S)
    return x[0] if x else ""


def rows(block, first):
    out = []
    for l in block.splitlines():
        l = l.strip()
        if l.startswith("|"):
            c = [x.strip().replace("\\|", "|") for x in re.split(r"(?<!\\)\|", l[1:-1] if l.endswith("|") else l[1:])]
            x = c[0].strip("*` ")
            if re.fullmatch(first, x):
                out.append([x] + c[1:])
    return out


def datasets(doc):
    """ID | Dataset | Raw file | From | What a row is | Period and coverage | Rows raw -> clean | Clean file | Status | Limits"""
    return rows(section(doc, 2), r"D\d{2,}")


def per_dataset(doc, n):
    """The ### D01 blocks of sections 3 and 4"""
    return {m[1]: m[0] for m in re.finditer(r"^### (D\d{2,})\b.*?(?=^### |\Z)", section(doc, n), re.M | re.S)}


def columns(block):
    """Column | In the raw file | Meaning | Type and unit | What empty means | Meaning from"""
    out = []
    for l in block.splitlines():
        if l.strip().startswith("|") and not re.match(r"\s*\|[\s:|-]+\|?\s*$", l):
            c = [x.strip() for x in re.split(r"(?<!\\)\|", l.strip().strip("|"))]
            out.append([c[0].strip("*` ")] + c[1:])
    return out[1:]


def steps(block):
    """Step | What was done | Why | Rows | Cells"""
    return rows(block, r"T\d{2,}")


def decisions(doc):
    """ID | Decision or doubt | Alternatives | Effect on the figures | Status | Uses"""
    return rows(section(doc, 5), r"J\d{2,}")


def figures(doc):
    """ID | Figure | Value | Unit | n | How it is calculated | Uses | Limits"""
    return rows(section(doc, 6), r"N\d{2,}")


def pending(doc):
    return [(m[2].strip(), m[1] != " ") for m in re.finditer(r"^\s*[-*] \[([ xX])\] (.+)$", section(doc, 7), re.M)]


def rowmap(doc):
    out = {f"{r[0]}": h8("|".join(r)) for t in (datasets(doc), decisions(doc), figures(doc)) for r in t}
    out |= {f"{d}.{c[0]}".replace("\n", " "): h8("|".join(c)) for d, b in per_dataset(doc, 3).items() for c in columns(b)}
    out |= {f"{d}.{s[0]}": h8("|".join(s)) for d, b in per_dataset(doc, 4).items() for s in steps(b)}
    return out | {f"pending: {t[:90]}": h8(t + str(x)) for t, x in pending(doc)}


def table(p):
    if not p.exists():
        return []
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def log_of(folder, name, kind):
    return table(folder / "data/log" / f"{name}-{kind}.csv")


# ---------- looking at a table ----------

def head_of(path, sheet=None, delimiter=None):
    """(row number of the header, its cells). The first full row made of words"""
    buf = list(islice(kit.grid(path, sheet, delimiter), 30))
    w = max((sum(not blank(c) for c in r) for _, r in buf), default=0)
    for n, r in buf:
        full = [c for c in r if not blank(c)]
        if len(full) >= max(1, w * .7) and sum(isinstance(c, str) and not re.fullmatch(r"[-\d.,$% ]+", c) or bool(re.fullmatch(r"(?:19|20)\d\d", show(c))) for c in full) >= len(full) * .6:
            return n, [" ".join(show(c).split()) for c in r]
    return None, []


def signature(path):
    """{sheet: (header, set of row hashes)} to recognise another version or another period of the same table"""
    out = {}
    for s in kit.sheets(path):
        n, head = head_of(path, s)
        head = [fold(c) for c in head]
        while head and not head[-1]:
            head.pop()
        if len(head) > 1:
            out[s] = (tuple(head), {h8("|".join(fold(show(c)) for c in r[:len(head)])) for k, r in islice(kit.grid(path, s), 300000) if n is not None and k > n and not all(map(blank, r))})
    return out


def shape(s):
    return re.sub(r"[^\W\d_]+", "a", re.sub(r"\d", "9", s))


def inspect(a):
    folder = setroot(Path(a.folder).resolve())
    path = a.file
    if Path(path).is_absolute():
        path = Path(path).resolve().relative_to(folder).as_posix()
    names = [a.sheet] if a.sheet else kit.sheets(path)
    if path.lower().endswith((".xlsx", ".xlsm")):
        workbook(path)
    for s in names:
        n, head = (a.header, None) if a.header is not None else head_of(path, s, a.delimiter)
        print(f"\n== {path}" + (f" [{s}]" if s else ""))
        if n is None:
            print("no header row recognised: look at the first rows and use --header")
            for k, r in islice(kit.grid(path, s, a.delimiter), 12):
                print(f"  row {k}: {[show(c) for c in r][:14]}")
            continue
        d = kit.Dataset("D00-inspect")
        above = [(k, [show(c) for c in r if not blank(c)]) for k, r in islice(kit.grid(path, s, a.delimiter), max(n, 1)) if k < n and not all(map(blank, r))]
        for k, r in above:
            print(f"above the header, row {k}: {' · '.join(r)[:200]}")
        try:
            d.read(path, s, header=n, delimiter=a.delimiter)
        except SystemExit as e:
            print(e)
            continue
        print(f"header in row {n} · {d.steps[0][-1]}")
        if len(d.rows) in CUTS:
            print(f"! exactly {len(d.rows)} rows: {CUTS[len(d.rows)]}. Is the download cut?")
        dup = len(d.rows) - len({tuple(show(v) for v in r.values()) for r in d.rows})
        if dup:
            print(f"! {dup} rows are exact copies of another. An error, or a table without an identifier where equal rows are possible?")
        tot = [r.at for r in d.rows if any(isinstance(v, str) and SAY_TOTAL.match(v) for v in r.values())]
        if tot:
            print(f"! rows that look like totals: {tot[:15]}. They double every sum; take them out and use them as a control")
        thin = [r.at for r in d.rows if len(d.cols) > 3 and sum(not blank(v) for v in r.values()) == 1]
        if thin:
            print(f"! rows with a single cell (notes, titles, groups?): {thin[:15]}")
        for c in d.cols:
            column(d, c)
    return 0


def workbook(path):
    import io, openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(kit.raw(path)), read_only=False, data_only=False)
    for ws in wb.worksheets:
        say = ["HIDDEN sheet"] * (ws.sheet_state != "visible")
        hid = [k for k, x in ws.row_dimensions.items() if x.hidden]
        hic = [k for k, x in ws.column_dimensions.items() if x.hidden]
        say += [f"{len(hid)} hidden rows, e.g. {hid[:8]}"] * bool(hid) + [f"hidden columns {hic[:8]}"] * bool(hic)
        say += [f"active filter {ws.auto_filter.ref}"] * bool(ws.auto_filter.ref) + [f"{len(ws.merged_cells.ranges)} merged ranges"] * bool(ws.merged_cells.ranges)
        cells = [c for r in ws.iter_rows() for c in r]
        form = [c.coordinate for c in cells if c.data_type == "f"]
        say += [f"{len(form)} formulas, e.g. {form[:4]}: the value read is the last one Excel saved"] * bool(form)
        note = [f"{c.coordinate}: {' '.join(c.comment.text.split())[:120]}" for c in cells if c.comment]
        say += [f"comments: {'; '.join(note[:8])}"] * bool(note)
        if say:
            print(f"sheet '{ws.title}': " + " · ".join(say))
    from folder_tools import fills
    with tempfile.NamedTemporaryFile(suffix=".xlsx") as t:      # it may be inside a ZIP
        t.write(kit.raw(path))
        t.flush()
        for s, x in fills(t.name).items():
            print(f"! sheet '{s}': {x}. read() brings no colours: if they mean something, put it in a column of the recipe")


def column(d, c):
    vals = [(r.at, r[c]) for r in d.rows]
    full = [(k, v) for k, v in vals if not blank(v)]
    kinds = Counter("number" if isinstance(v, (int, float, kit.Decimal)) and not isinstance(v, bool) else "date" if isinstance(v, (dt.date, dt.datetime, dt.time)) else "text" for _, v in full)
    text = [(k, v) for k, v in full if isinstance(v, str)]
    dist = Counter(show(v) for _, v in full)
    shapes = Counter(shape(v.strip()) for _, v in text)
    first = {}
    for k, v in text:
        first.setdefault(shape(v.strip()), (k, v))
    numeric = lambda v: bool(re.fullmatch(r"[-+$€ ]*\d[\d.,]*\s*%?", v.strip()))
    nums, warn = [(k, v) for k, v in text if numeric(v)], []
    print(f"- {c} | {len(vals) - len(full)} empty | {len(dist)} different | {dict(kinds)}")
    if len(kinds) > 1:
        warn.append("mixes " + " and ".join(f"{n} {k}" for k, n in kinds.items()) + (": Excel may have read some dates as month/day and left the rest as text. Compare with the period" if kinds["date"] else ""))
    if text and len(nums) >= len(text) * .5:
        odd = Counter(v.strip() for _, v in text if not numeric(v))
        if odd:
            warn.append("not numbers: " + ", ".join(f"'{k}' ({n})" for k, n in odd.most_common(10)))
        com, dot = [x for x in nums if re.search(r",\d{1,2}$|,\d{4,}$|\..*,", x[1])], [x for x in nums if re.search(r"\.\d{1,2}$|\.\d{4,}$|,.*\.", x[1])]
        amb = [x for x in nums if re.fullmatch(r"\D*[1-9]\d{0,2}[.,]\d{3}", x[1].strip())]
        if com and dot:
            warn.append(f"two number formats: '{com[0][1]}' (row {com[0][0]}) and '{dot[0][1]}' (row {dot[0][0]})")
        if amb:
            warn.append(f"{len(amb)} like '{amb[0][1]}' (row {amb[0][0]}): thousands or decimals? " + ("Others in the column have a decimal comma" if com and not dot else "Others have a decimal point" if dot and not com else "Nothing in the column settles it"))
        zero = [v for _, v in nums if re.match(r"0\d", v.strip())]
        if zero:
            warn.append(f"{len(zero)} with leading zeros, e.g. '{zero[0]}': a code, not a number")
    dates = [(k, v) for k, v in text if re.fullmatch(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}.*", v.strip())]
    if dates:
        p = [tuple(map(int, re.match(r"(\d+)\D(\d+)", v.strip()).groups())) for _, v in dates]
        dmy, mdy = sum(x > 12 for x, _ in p), sum(y > 12 for _, y in p)
        warn.append(f"dates {'day/month' if dmy and not mdy else 'month/day' if mdy and not dmy else 'in BOTH orders: ' + str(dmy) + ' can only be day/month, ' + str(mdy) + ' only month/day' if dmy else 'whose order nothing in the column settles'}")
    if len(shapes) > 1 and (dates or len(shapes) <= 12):
        warn.append("written in different ways: " + "; ".join(f"'{first[s][1]}' ({n}, row {first[s][0]})" for s, n in shapes.most_common(8)))
    if kinds["number"] or nums:
        x = []
        for k, v in full:
            try:
                x.append((kit.number(v), k))
            except ValueError:
                pass
        if len(x) >= 8:
            x.sort()
            q1, q3 = x[len(x) // 4][0], x[len(x) * 3 // 4][0]
            far = [y for y in x if y[0] > q3 + 6 * (q3 - q1) or y[0] < q1 - 6 * (q3 - q1)] if q3 > q1 else []
            if not PERSON.search(c):
                print(f"    min {show(x[0][0])}, median {show(x[len(x) // 2][0])}, max {show(x[-1][0])}" + (" (only what reads with a decimal point)" if len(x) < len(full) else ""))
            if far:
                warn.append(f"{len(far)} very far from the rest, e.g. " + ", ".join(f"{show(v)} (row {k})" for v, k in (far[-3:] if far[-1][0] > q3 else far[:3])) + ": an error, another unit, or the news?")
            if any(v < 0 for v, _ in x):
                warn.append("has negative values")
        if any(len(re.sub(r"\D", "", show(v))) > 15 for _, v in full if isinstance(v, (int, float))):
            warn.append("numbers of more than 15 digits: Excel has already changed the last ones")
    words = [v for v in dist if not numeric(v) and len(v) < 80]
    if text and len(words) <= 400:
        groups = defaultdict(list)
        for v in words:
            groups[fold(v)].append(v)
        same = [g for g in groups.values() if len(g) > 1]
        if same:
            warn.append("same name, written differently: " + "; ".join(" = ".join(f"'{v}' ({dist[v]})" for v in g) for g in same[:12]))
        keys, near = sorted(k for k in groups if len(k) > 4), []
        for i, k in enumerate(keys):
            for o in keys[i + 1:]:
                if abs(len(k) - len(o)) <= 2 and re.sub(r"\D", "", k) == re.sub(r"\D", "", o) and difflib.SequenceMatcher(None, k, o).ratio() > .88:
                    near.append(f"'{groups[k][0]}' ~ '{groups[o][0]}'")
        if near:
            warn.append("similar, perhaps the same: " + "; ".join(near[:12]))
    if any(re.search(r"Ã.|Â.|\ufffd", v) for v in dist):
        warn.append("broken accents (Ã, Â, \ufffd): read it with another encoding")
    some = list(islice(dist, 200))
    hits = sum(bool(VALUE_PERSON.search(v)) for v in some)
    personal = PERSON.search(c) or hits > 3 or hits * 2 >= len(some) > 0
    if personal:
        warn = ["PERSONAL DATA? If so, declare it in private=[...] and don't take it to the clean table. Its values aren't shown here"]
    elif len(dist) <= 12:
        print("    values: " + "; ".join(f"{k[:50]} ({n})" for k, n in dist.most_common()))
    elif dist.most_common(1)[0][1] == 1 and len(full) == len(vals):
        print("    different in every row: it may be the identifier")
    for w in warn:
        print(f"    ! {w}")


# ---------- prepare ----------

def says(written, value):
    """Is '5.980.000', '19,8' or '20' a way of writing (or rounding) this value of figures.csv?"""
    try:
        v = float(value)
    except ValueError:
        return False
    for t in {written.replace(".", "").replace(",", "."), written.replace(",", "")}:
        try:
            if abs(float(t) - v) <= 0.5 * 10 ** -len(t.partition(".")[2]) + 1e-9:
                return True
        except ValueError:
            pass
    return False


def layout_table(t):
    """Lines that look like the rows of a table in the text of a PDF or a Word document, and titles such as 'Tabla 3.'"""
    return 4 * len(re.findall(r"(?mi)^\s*(?:tabla|cuadro|table)\s+(?:n\S*\s*)?\d+\b(?!\s+(?:y|del?|and|of)\b)", t)) + sum(1 for l in t.splitlines() if l.count(" | ") >= 2 or len(x := re.split(r"\s{2,}", l.strip())) >= 3 and sum(bool(re.fullmatch(r"[-$\d.,%]*\d[\d.,%]*", y)) for y in x) >= 2)


def prepare(a):
    folder, work = setroot(Path(a.folder).resolve()), Path(a.work).resolve()
    if work == folder or folder in work.parents:
        sys.exit("--work must be outside the investigation folder")
    r = subprocess.run([sys.executable, str(HERE / "folder_tools.py"), "scan", str(folder), "--work", str(work)] + ["--ocr"] * a.ocr, capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    m = manifest(work)
    src, (doc, rec) = sources(m), load(folder)
    fresh, used = None, set()
    if doc is None:
        print(f"MODE: first run ({REPORT} doesn't exist)")
        if made(folder):
            print(f"but data/ already has files with the names of this skill: {', '.join(made(folder))}. Ask before replacing them")
    elif not rec and not all(section(doc, n) for n in range(1, 9)):
        print(f"MODE: first run, but there is a {REPORT} that this skill didn't write. Read it, show the user what it is, and ask before replacing it")
    elif not rec:
        print(f"MODE: update, but {REPORT} has no record of what it covered. Compare it with every file below, and don't rewrite what it says")
    else:
        last = re.search(r"^date: (.+)$", rec, re.M)
        print(f"MODE: update (last run {last[1] if last else '?'})")
        d, c = compare({s["path"]: s["sha"] for s in src}, recorded(rec, "file")), compare(chain(folder), recorded(rec, "chain"))
        o, hand = compare(made(folder), recorded(rec, "made")), compare(rowmap(doc), recorded(rec, "row"))
        fresh = set(d["new"] + d["changed"])
        by = {}
        for x in datasets(doc):
            for f in re.findall(r"`([^`]+)`", x[2]) if len(x) > 2 else []:
                by.setdefault(f.split("!/")[0], []).append(x[0])
        tag = lambda x: f"  -> used by {', '.join(by[x.split('!/')[0]])}" if x.split("!/")[0] in by else ""
        for k in ("new", "changed", "removed"):
            for x in d[k]:
                print(f"{k.upper()}: {x}{tag(x)}")
        for x, y in d["moved"]:
            print(f"MOVED: {x} -> {y} (update the path in its recipe and in section 2){tag(x)}")
        for k in ("new", "changed", "removed"):
            for x in c[k]:
                print(f"{k.upper()} IN THE CHAIN: {x} (does it ask for another figure, or question one?)")
        for x in o["changed"] + o["new"] + o["removed"] + [y for _, y in o["moved"]]:
            print(f"CHANGED BY HAND: {x}. " + ("Read it before running it" if x.endswith(".py") else "Turn the edit into a step of the recipe, or the next run erases it"))
        for k, say in (("changed", "ROW CHANGED BY HAND"), ("new", "ROW ADDED BY HAND"), ("removed", "ROW DELETED BY HAND")):
            for x in hand[k]:
                print(f"{say}: {x} " + ("(a figure comes from figures.py: find out where theirs comes from)" if re.fullmatch(r"N\d+", x) else "(keep the user's version)"))
        if not any(map(any, (d.values(), c.values(), o.values(), hand.values()))):
            print("NOTHING NEW")
        used = {f for x in datasets(doc) if len(x) > 2 for f in re.findall(r"`([^`]+)`", x[2])}
    if doc:
        for t, done in pending(doc):
            print(f"PENDING{' (ticked: is the answer in the file?)' if done else ''}: {t[:200]}")
    text = lambda s: (work / "text" / f"{s['id']}.txt").read_text("utf-8")
    tabs, talk, other, sigs = [], [], [], {}
    for s in src:
        s["star"] = "* " if fresh is not None and s["path"] in fresh else ""
        if s["ext"] in TABLES and not OTHERS.match(s["path"]):
            tabs.append(s)
            if s["ext"] in READS and "!/" not in s["path"] and s["bytes"] < 2e8:
                try:
                    sigs[s["path"]] = signature(s["path"])
                except (SystemExit, Exception):
                    pass
        elif OTHERS.match(s["path"]):
            other.append(s)
        else:
            talk.append(s)
    print(f"\nTABLES ({len(tabs)}). Look at each {'one marked *' if fresh is not None else 'one'} with inspect")
    for s in tabs:
        print(f"- {s['star']}{s['path']} ({s['size'] or s['status']}) -> text/{s['id']}.txt" + (f" + {len(s['copies'])} identical copies" if s["copies"] else "")
              + ("  [convert to .xlsx outside the folder and copy each sheet to data/extracted/]" if s["ext"] not in READS else "") + ("" if fresh is None or s["path"] in used or s["star"] else "  (not in section 2)"))
    pairs = [(p, x, q, y, sigs[p][x], sigs[q][y]) for i, p in enumerate(sigs) for q in list(sigs)[i:] for x in sigs[p] for y in sigs[q] if p != q or list(sigs[p]).index(x) < list(sigs[q]).index(y)]
    say = []
    for p, x, q, y, one, two in pairs:
        cols = len(set(one[0]) & set(two[0])) / max(len(set(one[0])), len(set(two[0])))
        if cols >= .7 and min(len(one[1]), len(two[1])) > 2:
            both = len(one[1] & two[1])
            n = [f"{f}{f' [{z}]' if z else ''}" for f, z in ((p, x), (q, y))]
            say.append(f"- {n[0]} and {n[1]}: {'same' if cols == 1 else f'{cols:.0%} of the'} columns, {both} rows in common of {len(one[1])} and {len(two[1])}. "
                       + ("Another period or place?" if not both else "Hardly any row in common (a total, a note?): another period or place?" if both < .35 * min(len(one[1]), len(two[1])) else "One contains the other: a newer version or an extract?" if both == min(len(one[1]), len(two[1])) else "They overlap and differ: two versions of the same table? Compare the rows that changed"))
    if say:
        print("\nTHEY LOOK LIKE THE SAME TABLE\n" + "\n".join(say[:40]))
    if other:
        print("\nKEPT BY ANOTHER SKILL (use them as they are, don't clean them): " + "; ".join(s["star"] + s["path"] for s in other))
    print(f"\nOTHER FILES ({len(talk)}). They may hold tables, or say what a column or a code means")
    plain = []
    for s in talk:
        t = text(s)
        n = layout_table(t)
        dic = re.search(r"(?i)diccionario de datos|ficha t[eé]cnica|metadat|data dictionary|nombre del campo|descripci[oó]n del campo", t[:200000])
        sign = [f"about {n} lines like the rows of a table"] * (n >= 4) + ["describes data"] * bool(dic) + [s["status"]] * (s["status"] != "ok") + [x for x in s.get("notes", []) if "LOOK AT THEM" in x]
        if sign:
            print(f"- {s['star']}{s['path']} -> text/{s['id']}.txt ({'; '.join(sign)})")
        else:
            plain.append(s["star"] + s["path"])
    if plain:
        print("- no sign of data: " + "; ".join(plain))
    bad = [f"{x} ({k})" for x, k in m["skipped"] if k not in ("media", "binary", "lockfile", "existing CONTEXT.md", "fact-check report", "software folder", "draft of the story", "petitions tracker", "petition not filed yet", "copy of an annex", posts.KIND)]
    pics = [x for x, k in m["skipped"] if k == "media" and x.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".heic", ".tif", ".tiff"))]
    if bad:
        print("\nNOT READ: " + "; ".join(bad))
    if pics:
        print(f"\nIMAGES ({len(pics)}), in case one is a table: {'; '.join(pics[:20])}" + (" ..." if len(pics) > 20 else ""))
    if chain(folder):
        print("\nIN THE CHAIN: " + ", ".join(chain(folder)))
    return 0


# ---------- run ----------

def describe(p):
    """Rows for section 3"""
    data = table(p)
    out = []
    for c in (c for c in (data[0] if data else []) if c not in ("raw_row", "raw_file")):
        v = [r[c] for r in data]
        full = [x for x in v if x != ""]
        n = [y for x in full for y in [_num(x)] if y is not None]
        kind = "empty" if not full else f"number, {show(min(n))} to {show(max(n))}" if len(n) == len(full) and not any(re.match(r"0\d", x) for x in full) else \
            f"date, {min(full)} to {max(full)}" if all(re.fullmatch(r"\d{4}-\d\d(-\d\d)?( \d\d:\d\d)?", x) for x in full) else f"text, {len(set(full))} different"
        out.append(f"  {c} | {kind} | {len(v) - len(full)} empty")
    return out


def _num(x):
    try:
        return kit.number(x)
    except ValueError:
        return None


def execute(folder, out, only=(), overwrite=False):
    """Runs the recipes in order -> (ok, what they printed)"""
    here, said = folder / "data/recipes", []
    try:
        todo = kit.order(here, only)                           # figures.py always: a table that changes may move a figure
    except SystemExit as e:
        return False, [str(e)]
    for p in todo:
        r = subprocess.run([sys.executable, str(p)], capture_output=True, text=True, env={**os.environ, "DATAKIT_ROOT": str(folder), "DATAKIT_OUT": str(out), "PYTHONDONTWRITEBYTECODE": "1", **({"DATAKIT_OVERWRITE": "1"} if overwrite else {})})
        said.append((r.stdout.strip() or p.name) + ("\n" + r.stderr.strip() if r.returncode else ""))
        if r.returncode:
            return False, said + [f"STOPPED in {p.name}. What comes after it was not redone"]
    return True, said


def run(a):
    folder = Path(a.folder).resolve()
    here = folder / "data/recipes"
    here.mkdir(parents=True, exist_ok=True)
    if not (here / "datakit.py").exists():
        shutil.copyfile(HERE / "datakit.py", here / "datakit.py")
        print("data/recipes/datakit.py copied, so that the folder can redo its data without the skill")
    elif (here / "datakit.py").read_bytes() != (HERE / "datakit.py").read_bytes():
        print("NOTE: the datakit.py of the folder isn't the one of the skill. It is kept, so that old figures stay as they were. Replace it only if a recipe needs it, and check that no figure moves")
    before = {r["id"]: r for r in table(folder / "data/figures.csv")}
    ok, said = execute(folder, folder / "data", a.only, a.overwrite)
    print("\n".join(said))
    if not ok:
        return 1
    for p in sorted((folder / "data/clean").glob("D*.csv")):
        if p.stem not in {x.stem for x in kit.order(here, a.only)}:
            continue
        print(f"\n== {p.stem}: rows for section 4 (step | what | why | rows | cells)")
        for s in log_of(folder, p.stem, "steps"):
            of = f"`{s['why']}`" if s["action"] == "read" else ", ".join(f"`{c}`" for c in s["columns"].split(", ") if c)
            what = " ".join(x for x in (s["action"], of) if x) + (f": {s['detail']}" if s["detail"] else "")
            print(f"| {s['step']} | {what} | {'the raw file' if s['action'] == 'read' else s['why']} | {s['rows_before']} → {s['rows_after']} | {s['cells_changed'] or '—'} |")
        print("columns for section 3 (name | content | empty)")
        print("\n".join(describe(p)))
    now = {r["id"]: r for r in table(folder / "data/figures.csv")}
    if now:
        print("\n== figures for section 6 (ID | figure | value | unit | n | how | uses)")
        for i, r in now.items():
            was = before.get(i)
            move = "" if not before else "   NEW" if not was else f"   MOVED: was {was['value']} (n={was['n']})" if (was["value"], was["n"]) != (r["value"], r["n"]) else ""
            print(f"| {i} | {r['figure']} | {r['value']} | {r['unit']} | {r['n']} | {r['how']} | {r['uses']} |{move}")
        for i in before.keys() - now.keys():
            print(f"GONE: {i} {before[i]['figure']} (was {before[i]['value']})")
    return 0


# ---------- check ----------

def check(a):
    folder = setroot(Path(a.folder).resolve())
    doc, rec = load(folder)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    m = manifest(a.work)
    src = sources(m)
    fail, look = [], []
    paths = {p for s in src for p in [s["path"], *s["copies"]]}
    fail += [f"section {n} is missing" for n in range(1, 9) if not section(doc, n)]
    ds = datasets(doc)
    for t, n in ((ds, 2), (decisions(doc), 5), (figures(doc), 6)):
        for r in t:
            if len(r) != COLS[n]:
                fail.append(f"{r[0]}: the row has {len(r)} columns, not {COLS[n]} (a loose | inside a cell?)")
        for x, k in Counter(r[0] for r in t).items():
            if k > 1:
                fail.append(f"{x} is repeated")
    ds = [r for r in ds if len(r) == COLS[2]]
    ids, cited = {r[0] for r in ds}, set()
    names = {p.stem.split("-")[0]: p.stem for p in (folder / "data/recipes").glob("D[0-9]*-*.py")}

    twice = [i for i, k in Counter(p.stem.split("-")[0] for p in (folder / "data/recipes").glob("D[0-9]*-*.py")).items() if k > 1]
    fail += [f"{i} has two recipes" for i in twice]

    # 1. can it be reproduced?
    with tempfile.TemporaryDirectory() as t:
        ok, said = execute(folder, Path(t))
        if not ok:
            fail.append("the recipes don't run: " + " / ".join([l for x in said[:-1][-1:] for l in x.splitlines()[-3:]] + said[-1:])[:900])
        else:
            for sub in ("clean", "log"):
                for p in sorted((Path(t) / sub).glob("D*.csv")):
                    q = folder / "data" / sub / p.name
                    if not q.exists() or q.read_bytes() != p.read_bytes():
                        fail.append(f"data/{sub}/{p.name} isn't what its recipe gives: " + ("run it again" if not q.exists() or sub == "log" else "edited by hand, or the raw file or the recipe changed. Find out which before running again"))
            p, q = Path(t) / "figures.csv", folder / "data/figures.csv"
            if p.exists() and (not q.exists() or p.read_bytes() != q.read_bytes()):
                fail.append("data/figures.csv isn't what figures.py gives: run it again, and look at which figures move")
    for p in sorted((folder / "data/clean").glob("*.csv")) if (folder / "data/clean").exists() else []:
        if p.stem not in names.values():
            fail.append(f"data/clean/{p.name} has no recipe, so nobody can repeat it")

    # 2. datasets, columns and steps
    dic, trans = per_dataset(doc, 3), per_dataset(doc, 4)
    for r in ds:
        i, files, clean, status = r[0], re.findall(r"`([^`]+)`", r[2]), re.findall(r"`([^`]+)`", r[7]), r[8].strip().lower()
        cited |= set(files)
        for f in files:
            if f not in paths and not (OURS.match(f) and (folder / f).exists()):
                fail.append(f"{i}: its raw file isn't in the folder: {f}")
        if not files and not MARK.search(r[2]):
            fail.append(f"{i}: no raw file in `backticks`")
        if not any(status.startswith(x) for x in STATUS):
            fail.append(f"{i}: unknown status '{r[8]}'")
        for n, what in ((3, "where it came from"), (4, "what a row is"), (5, "its period and coverage")):
            if r[n].strip() in NONE:
                fail.append(f"{i}: it doesn't say {what}. If nobody knows, write a mark and ask in section 7")
        if status not in CLEAN:
            continue
        name = names.get(i)
        if not name:
            fail.append(f"{i} is 'clean', but data/recipes/ has no {i}-....py")
            continue
        p, st = folder / "data/clean" / f"{name}.csv", log_of(folder, name, "steps")
        if clean != [f"data/clean/{name}.csv"]:
            fail.append(f"{i}: the clean file must be `data/clean/{name}.csv`")
        read = {re.sub(r" \[[^\]]*\]$", "", s["why"]) for s in st if s["action"] == "read"}
        for f in read - set(files) - {x for x in read if OURS.match(x)}:
            if not (f.startswith("data/extracted/") and files):
                fail.append(f"{i}: its recipe reads {f}, which section 2 doesn't name")
            elif f in paths:
                look.append(f"{i}: read from {f}. Compare the copy with its original once more, with its totals")
        cited |= read
        for f in set(files) - read:
            if not any(x.startswith("data/extracted/") for x in read):
                fail.append(f"{i}: section 2 names {f}, but its recipe doesn't read it")
        want = {"in": sum(int(s["rows_after"]) - int(s["rows_before"]) for s in st if s["action"] == "read"), "out": int(st[-1]["rows_after"]) if st else 0}
        got = [int(re.sub(r"\D", "", x)) for x in re.findall(r"\d[\d.,]*", r[6])]
        if got[:2] != [want["in"], want["out"]]:
            fail.append(f"{i}: 'Rows' must be {want['in']} → {want['out']}, not '{r[6]}'")
        data = table(p)
        head = [c for c in (data[0] if data else {}) if c not in ("raw_row", "raw_file")]
        told = {c[0]: c for c in columns(dic.get(i, ""))}
        for c in head:
            if c not in told:
                fail.append(f"{i}: section 3 doesn't describe the column {c}")
            elif len(told[c]) != COLS[3]:
                fail.append(f"{i}.{c}: the row has {len(told[c])} columns, not {COLS[3]}")
            elif any(x.strip() in NONE for x in (told[c][2], told[c][5])):
                fail.append(f"{i}.{c}: say what it means and where that comes from, or mark it as missing")
            elif any(x[c] == "" for x in data) and told[c][4].strip() in NONE:
                fail.append(f"{i}.{c}: it has empty cells, and section 3 doesn't say what they mean")
        for c in told.keys() - set(head) - {"raw_row", "raw_file"}:
            fail.append(f"{i}: section 3 describes {c}, which isn't in the clean table")
        here = {s[0]: s for s in steps(trans.get(i, ""))}
        for s in st:
            x = here.pop(s["step"], None)
            if not x or len(x) != COLS[4]:
                fail.append(f"{i}.{s['step']} ({s['action']}) isn't in section 4, or its row doesn't have {COLS[4]} columns")
                continue
            if [int(y) for y in re.findall(r"\d+", x[3])] != [int(s["rows_before"]), int(s["rows_after"])]:
                fail.append(f"{i}.{s['step']}: rows are {s['rows_before']} → {s['rows_after']}, not '{x[3]}'")
            if (re.sub(r"\D", "", x[4]) or "0") != (s["cells_changed"] or "0"):
                fail.append(f"{i}.{s['step']}: it changed {s['cells_changed'] or 'no'} cells, not '{x[4]}'")
            if "DOES NOT MATCH" in s["detail"] and not re.search(rf"\b{i}\b", section(doc, 5)):
                fail.append(f"{i}.{s['step']}: a control doesn't match and section 5 says nothing about {i}: {s['detail']}")
            if s["action"] == "remove rows" and s["detail"].startswith("0 "):
                look.append(f"{i}.{s['step']}: it removes nothing. Is the rule still needed, or did the file change how it writes it?")
            if "mixes Excel dates" in s["detail"]:
                look.append(f"{i}.{s['step']}: the column mixed Excel dates and text. Check that the days up to 12 weren't swapped with the month")
            if s["action"] == "match" and (z := re.search(r"(\d+) of (\d+) rows matched", s["detail"])) and z[1] != z[2]:
                look.append(f"{i}.{s['step']}: {z[0]}. Whatever is calculated with those columns leaves the rest out")
        for x in here:
            fail.append(f"{i}.{x} is in section 4 but not in the recipe")
        for c in head:
            hits = [k for k, x in enumerate(data, 2) if VALUE_PERSON.search(x[c])]
            if PERSON.search(c) or hits:
                look.append(f"{i}.{c}: personal data in a clean table?" + (f" e.g. line {hits[0]}" if hits else ""))
    for n, b in (("3", dic), ("4", trans)):
        fail += [f"section {n} has {x}, which isn't in section 2" for x in b if x not in ids]

    # 3. figures
    calc, told = {r["id"]: r for r in table(folder / "data/figures.csv")}, {r[0]: r for r in figures(doc) if len(r) == COLS[6]}
    for i, r in told.items():
        c = calc.get(i)
        if not c:
            fail.append(f"{i} isn't in data/recipes/figures.py, so it can't be repeated")
            continue
        if r[2].strip("*` ") != c["value"] or r[4].strip() not in ({c["n"]} if c["n"] else NONE):
            fail.append(f"{i}: figures.csv says {c['value']} (n={c['n'] or '—'}), and section 6 says {r[2]} (n={r[4]})")
        for x in set(re.findall(r"\bD\d{2,}\b", c["uses"])) - ids:
            fail.append(f"{i} uses {x}, which isn't in section 2")
        if r[7].strip() in NONE:
            look.append(f"{i}: no limits. What would a reader get wrong with this figure?")
    fail += [f"{i} is calculated but isn't in section 6" for i in calc if i not in told]
    known = ids | set(told) | {r[0] for r in decisions(doc)}
    for x in sorted(set(re.findall(r"\b[DNJ]\d{2,}\b", re.sub(r"`[^`]*`", "", "".join(section(doc, n) for n in range(1, 8))))) - known):
        fail.append(f"{x} is mentioned but doesn't exist")
    flat = {x for c in calc.values() for x in [c["value"], c["n"]]} | {x for r in ds for x in re.findall(r"\d+", r[6])}
    for l in section(doc, 1).splitlines()[1:]:
        bare = re.sub(r"`[^`]*`|\b[DNJT]\d+\b|\b(?:19|20)\d{2}(?:-\d\d)*\b", "", l)
        cites = re.findall(r"\bN\d{2,}\b", l)
        for x in re.findall(r"(?<![\w/.,-])(?:\d[\d.,]*\d|\d)(?![^\W_])", bare):        # not the 5 of DBO5, nor /100 mL
            if cites and not any(says(x, v) for i in cites if i in calc for v in (calc[i]["value"], calc[i]["n"])):
                look.append(f"section 1: '{x}' isn't the value of {', '.join(cites)}. Wrong figure, or another one without its N##? In: {l.strip()[:90]}")
            if x not in flat and not cites:
                look.append(f"section 1, a figure without its N##: '{x}' in: {l.strip()[:90]}")

    # 4. nothing left out
    for s in src:
        if s["ext"] in TABLES and not OTHERS.match(s["path"]) and not ({s["path"], *s["copies"]} & cited) and s["path"] not in doc:
            fail.append(f"a table nobody mentions: {s['path']}. A row in section 2, or a line in section 8 saying why it doesn't matter")
        if s["path"].startswith("data/extracted/") and s["path"] not in cited:
            look.append(f"{s['path']} isn't used by any recipe")
    logs = section(doc, 8)
    latest = (re.findall(r"^### .*?(?=^### |\Z)", logs, re.M | re.S) or [""])[0]
    if not latest:
        fail.append("section 8 has no dated entry")
    if rec:
        old = [compare({s["path"]: s["sha"] for s in src}, recorded(rec, "file")), compare(chain(folder), recorded(rec, "chain"))]
        for k in ("new", "changed", "removed"):
            fail += [f"{k} file missing from the latest log entry: {x}" for o in old for x in o[k] if x not in latest]
        now, was = rowmap(doc), recorded(rec, "row")
        moved = {i for i in recorded(rec, "value") if i in calc and h8(calc[i]["value"]) != recorded(rec, "value")[i]}
        if recorded(rec, "log").get("latest") == h8(latest.strip()) and (now != was or any(x for o in old for x in o.values()) or moved):
            fail.append("something changed since the last run, but section 8 has no new entry")
        fail += [f"{i} has another value than in the last run, and the latest log entry doesn't say from what to what" for i in sorted(moved) if i not in latest]
        for x in was:
            if re.fullmatch(r"[DNJ]\d{2,}", x) and x not in now and not any(re.search(rf"\b{x}\b", l) and re.search(r"(?i)elimin|borr|quit|retir|remov|delet", l) for l in logs.splitlines()):
                fail.append(f"{x} disappeared, and no line of the log says that it was removed and why")
    print(f"{len(ds)} datasets, {len(names)} recipes repeated, {len(calc)} figures recalculated")
    print("FAIL\n" + "\n".join(f"- {x}" for x in fail) if fail else "PASS")
    if look:
        print("REVIEW\n" + "\n".join(f"- {x}" for x in look))
    return 1 if fail else 0


def stamp(a):
    folder = Path(a.folder).resolve()
    m = manifest(a.work)
    doc, _ = load(folder)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    latest = (re.findall(r"^### .*?(?=^### |\Z)", section(doc, 8), re.M | re.S) or [""])[0]
    out = [f"date: {dt.date.today()}"] + [f"file {s['sha']} {s['path']}" for s in sources(m)]
    for kind, d in (("chain", chain(folder)), ("made", made(folder)), ("row", rowmap(doc)), ("value", {r["id"]: h8(r["value"]) for r in table(folder / "data/figures.csv")}), ("log", {"latest": h8(latest.strip())})):
        out += [f"{kind} {h} {x}" for x, h in d.items()]
    body = "\n".join(out).replace("-->", "-- >")
    (folder / REPORT).write_text(doc.rstrip() + "\n\n<!-- investigation-data record: written by the script, don't edit\n" + body + "\n-->\n", "utf-8")
    print(f"stamped: {len(sources(m))} files")
    return 0


if __name__ == "__main__":
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("prepare", prepare), ("inspect", inspect), ("run", run), ("check", check), ("stamp", stamp)):
        p = sub.add_parser(name)
        p.add_argument("folder")
        p.set_defaults(fn=fn)
        if name in ("prepare", "check", "stamp"):
            p.add_argument("--work", required=True)
        if name == "prepare":
            p.add_argument("--ocr", action="store_true")
        if name == "inspect":
            p.add_argument("file")
            p.add_argument("--sheet")
            p.add_argument("--header", type=int)
            p.add_argument("--delimiter")
        if name == "run":
            p.add_argument("only", nargs="*")
            p.add_argument("--overwrite", action="store_true", help="replace a clean table that was edited by hand, once the edit is a step of the recipe")
    a = ap.parse_args()
    sys.exit(a.fn(a))
