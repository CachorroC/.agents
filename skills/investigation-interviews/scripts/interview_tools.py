#!/usr/bin/env python3
"""Helper for the investigation-interviews skill. Reading the transcripts and deciding what they mean is yours; this reads, compares, locates and verifies.

  prepare <folder> --work <dir> [--ocr]   read every file, say what changed since the last run, split transcripts into turns with their time, list what the chain still asks
  find    --work <dir> "words" ...        where those words are said: file, time, paragraph and speaker
  check   <folder> --work <dir>           quotes, times, speakers, conditions, gaps, guides, contradictions, log
  stamp   <folder> --work <dir>           last step: record what this run covered

stamp writes only the hidden block at the end of INTERVIEWS.md. Nothing else writes in the folder.
folder_tools.py, beside this file, is the reader of investigation-context.
"""
import zipfile, argparse, bisect, datetime as dt, hashlib, json, re, signal, subprocess, sys, unicodedata
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import post_files as posts
import guide_files
from folder_tools import kind_of

REPORT = "INTERVIEWS.md"
CHAIN = {"plan.md", "investigation-plan.md", "context.md", "draft.md", "investigation-draft.md", "factcheck.md", "investigation-factcheck.md", "petitions.md", "investigation-petitions.md",
         "secop.md", "fieldwork.md", "species.md"}                    # they say what is missing; never what somebody said
RECORD = re.compile(r"\n*<!-- investigation-interviews record\b.*?-->\s*", re.S)
RECORD_ANY = re.compile(r"<!-- investigation-\w+ record\b.*?-->", re.S)
SOUND = ("mp3", "wav", "m4a", "aac", "ogg", "opus", "flac", "wma", "aiff", "mp4", "mov", "avi", "mkv", "webm", "m4v", "mts", "3gp")
QUOTE = re.compile(r"“([^”]+)”|«([^»]+)»")
MARK = re.compile(r"\[(?:FALTA|MISSING|POR CONFIRMAR|TO CONFIRM|POR DEFINIR|TO DEFINE)[^\]]*\]", re.I)
NONE = {"", "—", "-", "–"}
T = r"(?:\d{1,2}:)?\d{1,3}:\d{2}(?:[.,]\d{1,3})?"
BOXED = re.compile(rf"[\[(<{{]\s*(?:min\.?\s*)?({T})(?:\s*(?:-+>?|–|a)\s*{T})?\s*[\])>}}]")
BARE = re.compile(rf"({T})(?=\s|$)")
CUE = re.compile(rf"^({T})\s*-->\s*{T}")
NAME = r"[^\W\d_][\w.'’()\-]*(?: [\w.'’()\-]+){0,4}"
LABEL = re.compile(rf"\*{{0,2}}({NAME})\*{{0,2}}\s*(?:[\[(]?({T})[\])]?)?\s*:\*{{0,2}}(?:\s+|$)")
ALONE = re.compile(rf"^\*{{0,2}}({NAME})\*{{0,2}}\s+[\[(]?({T})[\])]?$")
ROLE = re.compile(r"(?i)^(?:entrevistad\w*|interview\w*|periodista|journalist|reporter\w*|moderador\w*|moderator|speaker|hablante|orador\w*|participante|participant|persona|person|p|e|r|h|m)\.?\s?\w{0,2}$")
OFF = re.compile(r"(?i)off[ -]the[ -]record|extraoficial|entre (?:nos\b|nosotros|usted y yo)|fuera de (?:grabaci[oó]n|micr[oó]fono|registro)|(?:apag|par)\w+ (?:la |el |eso|esa )?(?:grabadora|grabaci[oó]n|celular|tel[eé]fono)|"
                 r"no (?:me |lo |la |vaya a |quiero que )*(?:cit|publi[cq]|grab|nombr|pong|menc)\w*|sin (?:decir |poner |dar )?mi nombre|no ser (?:nombrad|citad|identificad|grabad)|que no salga|don'?t (?:quote|publish|use) |not for attribution|on background|turn (?:that|it) off")
INTERVIEW = re.compile(r"(?i)entrevista|interview|transcri|desgrab|grupo[ _-]?focal|focus[ _-]?group|testimonio")
NOTSO = re.compile(r"(?i)gu[ií]a|cuestionario|consentimiento|consent\b|guide|questionnaire|protocolo")
WANTS = re.compile(r"(?i)\[(?:POR REPORTEAR|TO REPORT|POR CONFIRMAR|TO CONFIRM|POR VERIFICAR|FALTA|MISSING)|\|\s*(?:evad\w+|evasiv\w+|refused|negad\w+|partial|parcial|no answer|sin respuesta|not asked|no se le ha preguntado|not answered|sin responder)\b")
HEADS = re.compile(r"(?i)gaps?\b|vac[ií]os?|conflict|contradic|silenc|pendient|before publishing|antes de publicar|interview|entrevista|points? of view|puntos? de vista|central (?:investigative )?question|pregunta central|hypothesis|hip[oó]tesis|"
                   r"chance to respond|r[eé]plica|to confirm|por confirmar|missing|falta|replies reveal|second look")
GAP = {"open": "open", "abierto": "open", "claimed": "claimed", "afirmado": "claimed", "corroborated": "corroborated", "corroborado": "corroborated", "disputed": "disputed", "en disputa": "disputed",
       "documented": "documented", "documentado": "documented", "dropped": "dropped", "descartado": "dropped"}
TERMS = {"on the record": "on", "con nombre": "on", "not for attribution": "background", "sin atribución": "background", "anonymous": "anonymous", "anónima": "anonymous", "anónimo": "anonymous", "off the record": "off"}
BASIS = {"saw", "did", "read", "heard", "opinion", "position", "vio", "hizo", "leyó", "oyó", "opinión", "postura"}
CLASH = {"open": "open", "abierta": "open", "explained": "explained", "explicada": "explained", "resolved": "resolved", "resuelta": "resolved"}


def h8(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()[:8]


def norm(s):
    s = "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", s).split())


def secs(t):
    p = [float(x.replace(",", ".")) for x in t.split(":")]
    return int(sum(x * 60 ** i for i, x in enumerate(reversed(p))))


def hms(s):
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


# ---------- transcripts ----------

def turns(text, ext=""):
    """[{par, t, who, text}]: pieces of speech in order. par is the paragraph shown in <work>/turns; t is None before the first mark of time"""
    lines = [re.sub(r"</?(?:[cibu]|v)(?:[ .][^>]*)?>", lambda m: (m[0][3:-1].strip() + ": ") if m[0].startswith("<v ") else "", l).strip() for l in text.splitlines()]
    subs = ext in ("srt", "vtt") or sum(bool(CUE.match(l)) for l in lines) > 2
    bare = sum(bool(BARE.match(l)) for l in lines) >= 3
    seen = Counter()
    for l in lines:
        k = LABEL.match(BOXED.sub("", l, 1).strip() if BOXED.match(l) else BARE.sub("", l, 1).strip() if bare and BARE.match(l) else l)
        if k:
            seen[k[1]] += 1 + bool(k[2])
        elif ALONE.match(l):
            seen[ALONE.match(l)[1]] += 2
    known = {x for x, n in seen.items() if n > 1 or ROLE.match(x)}
    out, par, t, who, gap = [], 0, None, "", True

    def put(s, new=False):
        nonlocal par, gap
        if not s.strip():
            return
        long = out and sum(len(x["text"].split()) for x in out[-40:] if x["par"] == par) > 70
        if new or gap and not subs or not out or subs and long or out[-1]["who"] != who:
            par += 1
        gap = False
        out.append({"par": par, "t": t, "who": who, "text": s.strip()})

    for l in lines:
        if not l:
            gap = True
            continue
        if re.fullmatch(r"\[p\. \d+\]", l) or l == "WEBVTT" or subs and re.fullmatch(r"\d+", l):
            continue
        if CUE.match(l):
            t = secs(CUE.match(l)[1])
            continue
        if l.startswith("|"):                                   # a transcript in a table: time | who | words, in any order
            c = [x.strip() for x in l.strip("|").split("|")]
            when = next((x for x in c if re.fullmatch(rf"[\[(]?{T}[\])]?", x)), None)
            rest = [x for x in c if x != when and x]
            if when and rest:
                t = secs(when.strip("[]()"))
                if len(rest) > 1 and re.fullmatch(NAME, rest[0].rstrip(":")):
                    who = rest.pop(0).rstrip(":")
                put(" ".join(rest), True)
                continue
        a = ALONE.match(l)
        if a and a[1] in known:
            who, t, gap = a[1], secs(a[2]), True
            continue
        new = False
        for _ in range(3):                                      # time and label at the start, in any order
            b = BOXED.match(l) or (BARE.match(l) if bare else None)
            k = LABEL.match(l)
            if b:
                t, l, new = secs(b[1]), l[b.end():].lstrip(" -–:"), not subs
            elif k and k[1] in known:
                who, l, new = k[1], l[k.end():], not subs or k[1] != who
                t = secs(k[2]) if k[2] else t
            else:
                break
        if l.strip("*: ") in known:
            who, gap = l.strip("*: "), True
            continue
        at = 0
        for b in BOXED.finditer(l):
            put(l[at:b.start()], new)
            new, t, at = False, secs(b[1]), b.end()
        put(l[at:], new)
    return out


def shown(ts):
    """The transcript as text, one paragraph per block, with the time wherever it is known"""
    out, last = [], None
    for x in ts:
        when = f"{{{hms(x['t'])}}} " if x["t"] is not None else ""
        if x["par"] != last:
            out.append(f"¶{x['par']} {when}{x['who'] + ': ' if x['who'] else ''}{x['text']}")
        else:
            out[-1] += (" " + when if x["t"] != prev else " ") + x["text"]
        last, prev = x["par"], x["t"]
    return "\n\n".join(out) + "\n"


class Said:
    """A transcript that can be searched word by word"""
    def __init__(self, ts):
        self.ts, self.starts, self.at, parts, n = ts, [], [], [], 1
        for i, x in enumerate(ts):
            w = norm(x["text"])
            if w:
                self.starts.append(n)
                self.at.append(i)
                parts.append(w)
                n += len(w) + 1
        self.flat = " " + " ".join(parts) + " "
        self.clock = any(x["t"] is not None for x in ts)

    def seg(self, pos):
        return self.at[bisect.bisect_right(self.starts, pos) - 1]

    def where(self, quote):
        """[(first piece, last piece)] for each place where the quote is said; cuts marked [...] must follow in order and close by"""
        bits = [w for w in map(norm, re.split(r"\[[^\]]*\]|\(?(?:\.\.\.|…)\)?", quote)) if w]
        out, i = [], 0
        while bits:
            p = self.flat.find(f" {bits[0]} ", i)
            if p < 0:
                break
            i, end, spans = p + 1, p + 1 + len(bits[0]), [(p + 1, p + len(bits[0]))]
            for b in bits[1:]:
                q = self.flat.find(f" {b} ", end - 1, end + 4000)
                if q < 0:
                    break
                end = q + 1 + len(b)
                spans.append((q + 1, q + len(b)))
            else:
                out.append([(self.seg(x), self.seg(y)) for x, y in spans])
        return out

    def until(self, i):
        """The time of the next mark after piece i"""
        t = self.ts[i]["t"]
        return next((x["t"] for x in self.ts[i + 1:] if x["t"] is not None and x["t"] != t), None)


FIELD = re.compile(r"(?:fuente|codigo|elabor|revis|aprob|proyect|respuesta|asunto|referencia|ref|nota|tabla|figura|foto|fecha|direccion|telefono|correo|radicado|expediente|anexo|objeto|version|pagina|articulo|paragrafo|"
                   r"source|code|date|subject|note|table|figure|page|address)\w*\b")      # what comes before a colon in a form or a letter, and isn't a voice


def looks(s, ts, text):
    """Is this file a transcript? 'yes', 'maybe' or None"""
    who = Counter(x["who"] for i, x in enumerate(ts) if x["who"] and not FIELD.match(norm(x["who"])) and (not i or ts[i - 1]["par"] != x["par"]))
    if NOTSO.search(Path(s["path"]).name) or s["ext"] in ("csv", "tsv", "xlsx", "xls", "geojson", "gpx", "kml", "json", "py", "r", "ipynb"):
        return None
    if s["ext"] in ("srt", "vtt") or len(who) > 1 and sum(who.values()) >= 4 and (INTERVIEW.search(s["path"] + " " + text[:600]) or len({x["t"] for x in ts if x["t"] is not None}) >= 3):
        return "yes"
    return "maybe" if INTERVIEW.search(s["path"]) or len(who) > 1 and sum(who.values()) >= 4 else None


# ---------- files ----------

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


def data_open(folder):
    """What DATA.md leaves open: its decisions and doubts (section 5) and what is missing (section 7)"""
    t = guide_files.text(data_guide(folder))
    return guide_files.section(t, 5) + guide_files.section(t, 7)


def sources(m):
    skip = not_sources(Path(m["folder"]))
    return [s for s in m["sources"] if s["path"] != REPORT and s["path"].lower() not in CHAIN and s["path"] not in skip]


def text_of(work, s):
    f = Path(work) / "text" / f"{s['id']}.txt"
    return f.read_text("utf-8") if f.exists() else ""


def sound(folder, m):
    return {x: h8((folder / x).read_bytes()) if (folder / x).is_file() else "--------" for x, k in m["skipped"] if k == "media" and x.lower().rsplit(".", 1)[-1] in SOUND}


def chain(folder):
    return {p.name: h8(RECORD_ANY.sub("", p.read_text("utf-8-sig"))) for p in sorted(folder.iterdir()) if p.is_file() and (p.name.lower() in CHAIN or p == data_guide(folder))}


def leads(folder):
    """{hash: (file, line)}: what the chain says is missing, disputed or still to be asked"""
    out = {}
    for p in sorted(folder.iterdir()):
        data = p == data_guide(folder)
        if not p.is_file() or p.name.lower() not in CHAIN and not data:
            continue
        if data:
            for l in data_open(folder).splitlines():
                l = " ".join(l.split())
                if re.match(r"\| *J\d|[-*] \[ \]", l):
                    out[h8("data.md" + norm(l))] = (p.name, l)
            continue
        depth, skip = 0, False
        for l in RECORD_ANY.sub("", p.read_text("utf-8-sig", "replace")).splitlines():
            h = re.match(r"(#+) (.*)", l)
            if h:
                if not depth or len(h[1]) <= depth:
                    depth = len(h[1]) if HEADS.search(h[2]) else 0
                skip = bool(re.search(r"(?i)\blog\b|registro de actuali|bit[aá]cora", h[2]))
            elif not skip and len(norm(l)) > 12 and not re.fullmatch(r"[|\s:\-]+", l) and (depth or WANTS.search(l)):
                out[h8(p.name.lower() + norm(l))] = (p.name, " ".join(l.split()))
    return out


# ---------- INTERVIEWS.md ----------

def load(folder):
    f = Path(folder) / REPORT
    if not f.exists():
        return None, ""
    t = f.read_text("utf-8-sig")
    r = RECORD.search(t)
    return RECORD.sub("\n", t), r[0] if r else ""


def recorded(rec, kind):
    return {l.split(" ", 2)[2]: l.split(" ", 2)[1] for l in rec.splitlines() if re.match(rf"{kind} \S+ \S", l)}


def before(folder, rec):
    """The sources of the last run. An older version may have recorded DATA.md or its files as sources: they aren't gone, they never were"""
    skip = not_sources(folder)
    return {x: h for x, h in recorded(rec, "file").items() if x not in skip}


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


def section(doc, n):
    x = re.search(rf"^## {n}\b.*?(?=^## \d|\Z)", doc, re.M | re.S)
    return x[0] if x else ""


def rows(block, first):
    out = []
    for l in block.splitlines():
        if l.lstrip().startswith("|"):
            l = l.strip()
            c = [x.strip().replace("\\|", "|") for x in re.split(r"(?<!\\)\|", l[1:-1] if l.endswith("|") else l[1:])]
            x = re.fullmatch(first, c[0].strip("*` "))
            if x:
                out.append([x[0]] + c[1:])
    return out


def blocks(doc, n, key):
    """{ID: text} of the ### blocks of a section"""
    return {m[1]: m[0].strip() for m in re.finditer(rf"^### ({key})\b.*?(?=^###? |\Z)", section(doc, n), re.M | re.S)}


CODE = r"[A-ZÑ][A-ZÑ0-9_]{2,15}"


def gaps(doc):
    """ID | What is missing | Asked by | Who would know, and how | Interviews | Status | What is known now"""
    return rows(section(doc, 1), r"G\d{2,}")


def guides(doc):
    return blocks(doc, 2, r"E\d{2,}")


def held(doc):
    """ID | Who | Capacity and interest | Date | Length | Conditions | Interviewer | Transcript | Not asked or not answered"""
    return rows(section(doc, 3), r"E\d{2,}")


def themes(doc):
    """Code | Theme | Includes | Excludes | Gaps"""
    return rows(section(doc, 4), CODE)


def quotes(doc):
    """[theme, ID, Interview, Time, Quote, What it claims, Basis, Note]"""
    return [[k] + r for k, b in blocks(doc, 5, CODE).items() for r in rows(b, r"Q\d{3,}")]


def clashes(doc):
    return blocks(doc, 6, r"X\d{2,}")


def pending(doc):
    """[(line, ticked, ID or None, cancelled)]"""
    out = []
    for m in re.finditer(r"^\s*[-*] \[([ xX])\] (.+)$", section(doc, 2), re.M):
        e = re.match(r"\W*(E\d{2,})\b", m[2])
        out.append((m[2].strip(), m[1] != " ", e[1] if e else None, bool(re.search(r"(?i)\b(?:cancel|descartad)", m[2]))))
    return out


def rowmap(doc):
    out = {f"guide:{k}": h8(v) for k, v in guides(doc).items()} | {f"clash:{k}": h8(v) for k, v in clashes(doc).items()}
    out |= {f"task:{t[2]}": h8(t[0] + str(t[1])) for t in pending(doc) if t[2]}
    out |= {f"row:{r[0]}": h8("|".join(r)) for t in (gaps(doc), held(doc), themes(doc)) for r in t}
    return out | {f"row:{r[1]}": h8("|".join(r)) for r in quotes(doc)}


def entry(doc):
    return (re.findall(r"^### .*?(?=^### |\Z)", section(doc, 9), re.M | re.S) or [""])[0].strip()


# ---------- commands ----------

def prepare(a):
    folder, work = Path(a.folder).resolve(), Path(a.work).resolve()
    if work == folder or folder in work.parents:
        sys.exit("--work must be outside the investigation folder")
    r = subprocess.run([sys.executable, str(HERE / "folder_tools.py"), "scan", str(folder), "--work", str(work)] + (["--ocr"] if a.ocr else []), capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    m = manifest(work)
    src, (doc, rec), audio, ask, want = sources(m), load(folder), sound(folder, m), chain(folder), leads(folder)
    fresh, d = None, None
    if doc is None:
        print(f"MODE: first run ({REPORT} doesn't exist)")
    elif not rec:
        print(f"MODE: update, but {REPORT} has no record of what it covered. Compare it with every file below, and don't rewrite what it says")
    else:
        d = compare({s["path"]: s["sha"] for s in src} | audio, before(folder, rec) | recorded(rec, "sound"))
        c, hand = compare(ask, recorded(rec, "chain")), compare(rowmap(doc), recorded(rec, "row"))
        last = re.search(r"^date: (.+)$", rec, re.M)
        print(f"MODE: update (last run {last[1] if last else '?'})")
        for k in ("new", "changed", "removed"):
            for x in d[k]:
                print(f"{k.upper()}: {x}")
        for x, y in d["moved"]:
            print(f"MOVED: {x} -> {y} (update the path)")
        for k in ("new", "changed", "removed"):
            for x in c[k]:
                print(f"{k.upper()} IN THE CHAIN: {x} (does it open a gap, close one, or contradict a quote?)")
        for x in hand["changed"] + hand["new"] + hand["removed"]:
            kind, key = x.split(":", 1)
            what = "CHANGED" if x in hand["changed"] else "ADDED" if x in hand["new"] else "DELETED"
            print({"guide": f"GUIDE {what} BY HAND: {key}" + (" (answers written in it? treat them as raw notes)" if what == "CHANGED" else ""), "task": f"PENDING INTERVIEW {what} BY HAND: {key}",
                   "row": f"ROW {what} BY HAND: {key} (keep the user's version)", "clash": f"CONTRADICTION {what} BY HAND: {key} (keep the user's version)"}[kind])
        if not any(d.values()) and not any(c.values()) and not any(hand.values()) and all(t[2] for t in pending(doc)):
            print("NOTHING NEW in the folder or in the file")
        fresh = set(d["new"] + d["changed"])
    if doc:
        print("\nPENDING INTERVIEWS")
        have, done = guides(doc), {r[0] for r in held(doc)}
        for line, tick, e, off in pending(doc):
            print(f"- {line[:150]}  -> " + ("cancelled" if off else "NO ID AND NO GUIDE: the user added it, prepare it" if not e else "already coded: take it out of section 2" if e in done else
                  "TICKED WITHOUT A TRANSCRIPT: ask for it" if tick else "NO GUIDE: write it" if e not in have else "guide ready"))
        if not pending(doc):
            print("- none")
    (work / "turns").mkdir(exist_ok=True)
    cited = {f: r[0] for r in held(doc or "") for f in re.findall(r"`([^`]+)`", r[7] if len(r) > 7 else "")}
    print("\nTRANSCRIPTS. Read each one whole in turns/, where every paragraph carries its number, time and speaker")
    n, others, spoken, doubt = 0, [], [], []
    for s in src:
        text = text_of(work, s)
        ts = turns(text, s["ext"])
        kind = looks(s, ts, text) or ("yes" if s["path"] in cited else None)
        star = "* " if fresh is not None and s["path"] in fresh else ""
        if not kind:
            others.append(star + s["path"] + (f" -> text/{s['id']}.txt" if star else "") + (f" [{s['status']}]" if s["status"] != "ok" else ""))
            continue
        if kind == "maybe":
            doubt.append(f"{star}{s['path']} -> turns/{s['id']}.txt ({len(text.split())} words)")
            (work / "turns" / f"{s['id']}.txt").write_text(shown(ts), "utf-8")
            continue
        n += 1
        spoken.append(s["path"])
        (work / "turns" / f"{s['id']}.txt").write_text(shown(ts), "utf-8")
        clock = [x["t"] for x in ts if x["t"] is not None]
        who = Counter()
        for x in ts:
            who[x["who"] or "(no label)"] += len(x["text"].split())
        print(f"- {star}{s['path']} -> turns/{s['id']}.txt · {sum(who.values())} words" + (f" · {hms(min(clock))} to {hms(max(clock))}" if clock else " · NO TIMES: cite the paragraph, ¶n, and ask for the recording or a transcript with times")
              + (f" · {cited[s['path']]}" if s["path"] in cited else " · NOT CODED YET") + (f" · [{s['status']}]" if s["status"] != "ok" else ""))
        print("    voices: " + "; ".join(f"{k} ({v} words)" for k, v in who.most_common(10)))
        back = [hms(y) for x, y in zip(clock, clock[1:]) if y < x - 5]
        if back:
            print(f"    the clock goes back at {', '.join(back[:4])}: several recordings in one file, or a typing mistake. Say which part each time belongs to")
        for x in ts:
            if OFF.search(x["text"]):
                print(f"    CONDITIONS? ¶{x['par']}" + (f" {hms(x['t'])}" if x["t"] is not None else "") + f": {x['text'][:160]}")
    if not n:
        print("- none")
    if doubt:
        print("\nPROBABLY NOT TRANSCRIPTS: they have lines with a label and a colon, like many letters and forms. Look at the beginning of each one, and read whole only those where somebody speaks")
        print("\n".join(f"- {x}" for x in doubt))
    stems = [norm(Path(x).stem) for x in spoken]
    mute = [x for x in audio if not any(norm(Path(x).stem) in y or y in norm(Path(x).stem) for y in stems if y)]
    if mute:
        print("\nRECORDINGS WITH NO TRANSCRIPT OF THAT NAME: " + "; ".join(("* " if fresh is not None and x in fresh else "") + x for x in mute))
    if others:
        print("\nOTHER FILES (they may answer a gap or contradict a source): " + "; ".join(others))
    bad = [s["path"] for s in src if s["status"] != "ok"] + [f"{x} ({k})" for x, k in m["skipped"]
           if k not in ("media", "binary", "lockfile", "existing CONTEXT.md", "fact-check report", "software folder", "draft of the story", "petitions tracker", "petition not filed yet", "copy of an annex", posts.KIND)]
    if bad:
        print("\nNO TEXT YET (rerun with --ocr or look at the pages): " + "; ".join(bad))
    known = recorded(rec, "lead")
    show = {h: x for h, x in want.items() if h not in known}
    if want:
        print(f"\nWHAT THE CHAIN STILL ASKS ({len(want)} lines" + (f", {len(show)} new since the last run" if known else "") + "). Hints: read the files, and compare with section 1")
        for f in dict.fromkeys(f for f, _ in show.values()):
            ls = [l for g, l in show.values() if g == f]
            print(f"- {f}\n" + "\n".join(f"    {l[:260]}" for l in ls[:45]) + (f"\n    ... and {len(ls) - 45} more: read the file" if len(ls) > 45 else ""))
    if ask:
        print("\nALSO IN THE CHAIN: " + ", ".join(ask))
    return 0


def spot(ts, i):
    return hms(ts[i]["t"]) if ts[i]["t"] is not None else f"¶{ts[i]['par']}"


def find(a):
    m = manifest(a.work)
    for q in a.text:
        print(f"“{q}”")
        n = 0
        for s in sources(m):
            text = text_of(a.work, s)
            ts = turns(text, s["ext"])
            if (Path(a.work) / "turns" / f"{s['id']}.txt").exists():
                for x in Said(ts).where(q):
                    i = x[0][0]
                    n += 1
                    print(f"  {s['path']} · {spot(ts, i)} · ¶{ts[i]['par']} · {ts[i]['who'] or 'no label'}: {ts[i]['text'][:180]}")
            elif f" {norm(q)} " in f" {norm(text)} ":
                n += 1
                line = next((l for l in text.splitlines() if norm(q) in norm(l)), "")
                print(f"  {s['path']} (a document): {' '.join(line.split())[:180]}")
        if not n:
            print("  not said in those words. Try fewer words or another spelling")
    return 0


def check(a):
    folder = Path(a.folder).resolve()
    doc, rec = load(folder)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    m = manifest(a.work)
    src, audio = {s["path"]: s for s in sources(m)}, sound(folder, m)
    fail, look, cache = [], [], {}

    def said(f):
        if f not in cache:
            cache[f] = Said(turns(text_of(a.work, src[f]), src[f]["ext"]))
        return cache[f]

    for n in range(1, 10):
        if not section(doc, n):
            fail.append(f"section {n} is missing")
    gs, es, cs, qs, xs, gd, todo = gaps(doc), held(doc), themes(doc), quotes(doc), clashes(doc), guides(doc), pending(doc)
    for t, n, what, at in ((gs, 7, "gap", 0), (es, 9, "interview", 0), (cs, 5, "theme", 0), (qs, 8, "quote", 1)):
        for r in t:
            if len(r) != n:
                fail.append(f"{what} {r[at]}: the row has {len(r) - at} columns, not {n - at} (a loose | inside a cell?)")
        for x, k in Counter(r[at] for r in t).items():
            if k > 1:
                fail.append(f"{what} {x} is repeated" + (". Each quote has one theme; name the others under 'Note' as `also: CODE`" if what == "quote" else ""))
    stray = set(re.findall(r"^\|\s*(Q\d{3,})", section(doc, 5), re.M)) - {q[1] for q in qs}
    if stray:
        fail.append(f"{', '.join(sorted(stray))}: not under a ### with a theme code")
    gs, es, cs, qs = [r for r in gs if len(r) == 7], [r for r in es if len(r) == 9], [r for r in cs if len(r) == 5], [r for r in qs if len(r) == 8]
    gid, eid, cid, by = {g[0] for g in gs}, {e[0]: e for e in es}, {c[0] for c in cs}, {q[1]: q for q in qs}
    tasks = {t[2] for t in todo if t[2]}

    # interviews
    terms, files, labels = {}, {}, {}
    for e in es:
        i = e[0]
        fs = re.findall(r"`([^`]+)`", e[7])
        files[i] = [f for f in fs if f in src]
        for f in fs:
            if f not in src and f not in audio:
                fail.append(f"{i}: its transcript isn't in the folder: {f}")
        if not fs and not MARK.search(e[7]):
            fail.append(f"{i}: no transcript in `backticks`")
        terms[i] = next((v for k, v in TERMS.items() if e[5].lower().startswith(k)), None)
        if not terms[i] and not MARK.search(e[5]):
            fail.append(f"{i}: conditions must start with on the record, not for attribution, anonymous or off the record, or be marked as missing")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", e[3]) and not MARK.search(e[3]):
            fail.append(f"{i}: date '{e[3]}' isn't YYYY-MM-DD nor a mark")
        labels[i] = {norm(x) for x in re.split(r"[;,]", e[6].replace("`", "")) if x.strip() not in NONE}
        voices = {norm(x["who"]) for f in files[i] for x in said(f).ts if x["who"]}
        for x in labels[i] - voices if voices else ():
            if not MARK.search(e[6]):
                fail.append(f"{i}: the interviewer's label '{x}' isn't in the transcript. Its voices: {', '.join(sorted(voices))}")
        if len(voices) > 1 and not labels[i] and not MARK.search(e[6]):
            fail.append(f"{i}: say which label is the interviewer, so that a question isn't quoted as an answer")
        if i in gd or i in tasks:
            fail.append(f"{i} is already coded, so its guide and its line leave section 2. A second interview with the same person has a new ID")
        if terms[i] in ("anonymous", "background", "off") and any(len(x) > 3 and re.search(rf"\b{re.escape(x)}\b", norm(re.sub(r"`[^`]*`", "", doc))) for x in voices - labels[i] if not ROLE.match(x)):
            fail.append(f"{i} is protected, but the label it has in the transcript appears in {REPORT}")
        bits = {w for x in voices - labels[i] if not ROLE.match(x) for w in x.split() if len(w) > 3}
        plain = norm(re.sub(r"`[^`]*`", "", doc))
        if terms[i] != "on" and (hit := sorted(w for w in bits if re.search(rf"\b{re.escape(w)}\b", plain))):
            look.append(f"{i}: '{', '.join(hit)}' is part of its label in the transcript and appears in {REPORT}. " + ("Does it give the person away?" if terms[i] else "Its conditions aren't known, so use the role"))

    # quotes
    spans = {f: [] for i in files for f in files[i]}
    for th, q, e, when, words, claim, basis, note in qs:
        i = re.match(r"E\d{2,}", e)
        i = i[0] if i else e
        if th not in cid:
            fail.append(f"{q}: theme {th} isn't in section 4")
        for c in re.findall(rf"(?:also|también): ?({CODE}(?:, ?{CODE})*)", note):
            for x in re.split(r", ?", c):
                if x not in cid:
                    fail.append(f"{q}: 'also' names {x}, which isn't a theme")
        if i not in eid:
            fail.append(f"{q}: interview {e} isn't in section 3")
            continue
        if terms.get(i) == "off":
            fail.append(f"{q}: {i} is off the record, so nothing from it is quoted here")
        if basis.lower() not in BASIS:
            fail.append(f"{q}: basis '{basis}' must be saw, did, read, heard, opinion or position")
        if claim.strip() in NONE:
            fail.append(f"{q}: say what it claims, in one line")
        text = ["".join(x) for x in QUOTE.findall(words)]
        if len(text) != 1:
            fail.append(f"{q}: one quote per row, in “ ”")
            continue
        hits = [(f, h) for f in files[i] for h in said(f).where(text[0])]
        if not hits:
            (look if any(src[f]["status"] != "ok" for f in files[i]) or MARK.search(eid[i][7]) else fail).append(f"{q}: these words aren't in {', '.join(files[i]) or 'any transcript'}: “{text[0][:90]}”")
            continue
        mine = lambda f, h: not any(norm(said(f).ts[k]["who"]) in labels[i] for x, y in h for k in range(x, y + 1))
        good = [(f, h) for f, h in hits if mine(f, h)]
        if not good:
            fail.append(f"{q}: those words, or part of them, are the interviewer's, not the source's")
            continue
        clock, par, ok = re.search(T, when), re.search(r"¶\s*(\d+)", when), False
        for f, h in good:
            z, k = said(f), h[0][0]
            t = z.ts[k]["t"]
            if t is None:
                ok = ok or bool(par and int(par[1]) == z.ts[k]["par"])
            elif clock:
                end = z.until(k)
                c = secs(clock[0])
                ok = ok or t <= c and (end is None or c < end or end < t)
        if not ok:
            fail.append(f"{q}: time '{when}' isn't where it is said: " + " or ".join(dict.fromkeys(spot(said(f).ts, h[0][0]) for f, h in good)))
        for f, h in good[:1]:
            z = said(f)
            spans[f] += h
            if len({z.ts[k]["who"] for x, y in h for k in (x, y)}) > 1:
                look.append(f"{q}: it joins words of two different voices")
            p = z.ts[h[0][0]]["par"]
            if any(OFF.search(x["text"]) for x in z.ts if p - 3 <= x["par"] <= p + 3):
                look.append(f"{q}: near something that sounds like a condition (“don't publish this”). Read around {spot(z.ts, h[0][0])} before keeping it")
        if len(good) > 1 and len(norm(text[0]).split()) < 4:
            look.append(f"{q}: “{text[0]}” is said {len(good)} times. Quote a few more words")
        if terms.get(i) == "on" and re.search(r"(?i)E\d{2,}\s*·", e) is None and len({x["who"] for f in files[i] for x in said(f).ts if x["who"] and norm(x["who"]) not in labels[i]}) > 1:
            look.append(f"{q}: {i} has several voices. Say whose words these are: `{i} · <voice>`")
    for i in eid:
        if terms.get(i) == "off" or not files[i]:
            continue
        if not any(q[2].startswith(i) for q in qs):
            look.append(f"{i} has no quotes. Nothing useful, or not coded?")
            continue
        for f in files[i]:
            z = said(f)
            hit = {z.ts[k]["par"] for x, y in spans[f] for k in range(x, y + 1)}
            size, total, run, start, best = Counter(), 0, 0, None, (0, None, None)
            for x in z.ts:
                if norm(x["who"]) not in labels[i]:
                    size[x["par"]] += len(x["text"].split())
            total = sum(size.values())
            for p in sorted(size):
                if p in hit:
                    run, start = 0, None
                else:
                    run, start = run + size[p], start or p
                    best = max(best, (run, start, p), key=lambda b: b[0])
            if best[0] >= 250 and best[0] * 5 >= total:
                at = lambda p: spot(z.ts, next(k for k, x in enumerate(z.ts) if x["par"] == p))
                look.append(f"{i}: {best[0]} words in a row without a quote, ¶{best[1]} ({at(best[1])}) to ¶{best[2]} ({at(best[2])}) of {f}. Read them again, or be sure that they don't bear on any gap")
    log = section(doc, 9)
    for f, s in src.items():
        t = text_of(a.work, s)
        if looks(s, turns(t, s["ext"]), t) == "yes" and not any(f in files[i] for i in files) and f not in log:
            fail.append(f"transcript not coded and not explained in the log: {f}")
    for c in cid - {q[0] for q in qs}:
        look.append(f"theme {c} has no quotes. Expected and never mentioned? Say so in its synthesis, or drop it")
    for c in cs:
        for g in re.findall(r"G\d{2,}", c[4]):
            if g not in gid:
                fail.append(f"theme {c[0]} names {g}, which isn't a gap")

    # gaps
    def refs(who, t):
        for x in set(re.findall(r"\bQ\d{3,}\b", t)) - set(by):
            fail.append(f"{who}: {x} doesn't exist")
        for x in set(re.findall(r"\bX\d{2,}\b", t)) - set(xs):
            fail.append(f"{who}: {x} isn't in section 6")
        for x in set(re.findall(r"\bG\d{2,}\b", t)) - gid:
            fail.append(f"{who}: {x} isn't in section 1")
        for x in set(re.findall(r"\bE\d{2,}\b", t)) - set(eid) - tasks:
            fail.append(f"{who}: {x} is neither in section 2 nor in section 3")
    docs = lambda t: [x for x in re.findall(r"`([^`]+)`", t) if x in src and not any(x in files[i] for i in files)]
    for g in gs:
        st = GAP.get(g[5].strip().lower())
        refs(g[0], " ".join(g[1:]))
        who = {by[x][2][:3] for x in re.findall(r"Q\d{3,}", g[6]) if x in by}
        if not st:
            fail.append(f"{g[0]}: unknown status '{g[5]}'")
        elif st == "claimed" and not who:
            fail.append(f"{g[0]}: claimed, but by nobody. Cite the quote (Q###)")
        elif st == "corroborated" and len(who) < 2 and not (who and docs(g[6])):
            fail.append(f"{g[0]}: corroborated needs two different interviews, or one and a document of the folder in `backticks`")
        elif st == "disputed" and not re.search(r"\bX\d{2,}", g[6]):
            fail.append(f"{g[0]}: disputed, but it doesn't name the contradiction (X##)")
        elif st == "documented" and not docs(g[6]):
            fail.append(f"{g[0]}: documented needs the document, in `backticks`. A transcript isn't one")
        if g[2].strip() in NONE:
            fail.append(f"{g[0]}: say which file asks for it")
        if st in ("open", "claimed", "disputed") and not set(re.findall(r"E\d{2,}", g[4])) & tasks and not re.search(r"[^\W\d_]{4,}", g[4]):
            look.append(f"{g[0]} is {g[5]} and no pending interview asks about it. Name another route under 'Interviews' (petition, visit, document) or add it to a guide")

    # guides
    for line, tick, e, off in todo:
        if not off and not e:
            fail.append(f"pending interview without an ID or a guide: {line[:90]}")
        elif not off and e not in gd and e not in eid:
            look.append(f"{e} is pending and has no guide yet")
    for e, t in gd.items():
        if e not in tasks:
            fail.append(f"{e} has a guide but no line at the top of section 2")
        refs(e, t)
        ask = [r for r in rows(t, r"\d{1,2}") if len(r) >= 3]
        if not ask:
            fail.append(f"{e}: its guide has no table of numbered questions")
        if len(ask) > 14:
            look.append(f"{e}: {len(ask)} questions. More than an interview can hold: leave the ones only this person can answer")
        for r in ask:
            if not re.search(r"G\d{2,}|X\d{2,}|—", r[2]):
                fail.append(f"{e}, question {r[0]}: say which gap or contradiction it serves (— for the ones that open or close)")
            if r[1].count("?") > 1:
                look.append(f"{e}, question {r[0]}: two questions in one, so the easy half gets the answer")
            if re.search(r"(?i)¿\s*(?:no|acaso|verdad|cierto|(?:usted )?no (?:cree|le parece)|est[aá] de acuerdo)\b|(?:don't|isn't|wouldn't) (?:you|it)\b|,\s*(?:verdad|cierto|no|right)\s*\?", r[1]):
                look.append(f"{e}, question {r[0]}: it suggests the answer")
        for x in re.findall(r"`([^`]+)`", t):
            if re.search(r"\.\w{2,4}$", x) and x not in src and x not in audio and not (folder / x).is_file() and x.lower() not in CHAIN and x not in not_sources(folder):
                fail.append(f"{e}: its guide brings a file that isn't in the folder: {x}")
        for i in eid:
            if terms.get(i) in ("anonymous", "background", "off") and re.search(rf"\b{i}\b", t):
                look.append(f"{e}: its guide mentions {i}, which is protected. Could the question reveal who talked?")

    # contradictions
    for x, t in xs.items():
        st = CLASH.get(re.split(r"\s·\s", t.splitlines()[0])[-1].strip().lower())
        if not st:
            fail.append(f"{x}: its title must end in open, explained or resolved")
        refs(x, t)
        v = rows(t, r"[A-H]")
        if len(v) < 2:
            fail.append(f"{x}: it needs a table with at least two versions, A and B")
        for r in v:
            if len(r) != 4:
                fail.append(f"{x}, version {r[0]}: 4 columns: Version, Who says it, Where, Words")
                continue
            q, fs, words = re.findall(r"Q\d{3,}", r[2]), re.findall(r"`([^`]+)`", r[2]), ["".join(y) for y in QUOTE.findall(r[3])]
            if not q and not fs and not MARK.search(r[2]):
                fail.append(f"{x}, version {r[0]}: cite a quote (Q###) or a `file` with its page")
            if not words:
                fail.append(f"{x}, version {r[0]}: give the words, in “ ”")
            for y in q:
                if y in by and not any(norm(w) in norm(by[y][4]) for w in words):
                    fail.append(f"{x}, version {r[0]}: those aren't the words of {y}")
                if y in by and by[y][3] not in r[2]:
                    fail.append(f"{x}, version {r[0]}: give the time of {y}, {by[y][3]}")
            for f in fs:
                if f not in src:
                    fail.append(f"{x}, version {r[0]}: " + (f"{f} isn't evidence. Cite the file it comes from" if f.lower() in CHAIN or f == REPORT or f in not_sources(folder) else f"not in the folder: {f}"))
                elif not q:
                    flat = f" {norm(text_of(a.work, src[f]))} "
                    for w in words:
                        bits = [b for b in map(norm, re.split(r"\[[^\]]*\]|…|\.\.\.", w)) if b]
                        if not all(f" {b} " in flat for b in bits):
                            (look if src[f]["status"] != "ok" else fail).append(f"{x}, version {r[0]}: these words aren't in {f}: “{w[:80]}”")
    for l in section(doc, 7).splitlines()[1:]:
        if len(l.split()) > 12 and not re.search(r"\b[QXE]\d{2,}|`|\[calc", l) and not l.startswith(("#", "|")):
            look.append(f"section 7, a statement without its quote or file: {l.strip()[:100]}")
    refs("section 7", section(doc, 7))
    refs("section 8", section(doc, 8))

    # log
    if rec:
        old = compare({p: s["sha"] for p, s in src.items()} | audio, before(folder, rec) | recorded(rec, "sound"))
        old2, latest = compare(chain(folder), recorded(rec, "chain")), entry(doc)
        for k in ("new", "changed", "removed"):
            fail += [f"{k} file missing from the latest log entry: {x}" for x in old[k] + old2[k] if x not in latest]
        now, was = rowmap(doc), recorded(rec, "row")
        if recorded(rec, "log").get("latest") == h8(latest) and (any(old.values()) or any(old2.values()) or now != was):
            fail.append("something changed since the last run, but section 9 has no new entry")
        told = set(re.findall(r"\b[A-Z][A-ZÑ_]*\d*\b", latest))
        for k, i, j in re.findall(r"\b([GEQX])(\d+)\s*(?:-|–|a|to)\s*[GEQX](\d+)\b", latest):
            told |= {f"{k}{n:0{len(i)}d}" for n in range(int(i), int(j) + 1)}
        ids = {k.split(":", 1)[1] for k in now}
        for key in was:
            kind, x = key.split(":", 1)
            if x not in ids and not any(re.search(rf"\b{x}\b", l) and re.search(r"(?i)elimin|borr|quit|retir|remov|delet|fusion|merg", l) for l in log.splitlines()):
                fail.append(f"{x} disappeared, and no line of the log says that it was removed and why")
            elif key in now and now[key] != was[key] and x not in told:
                look.append(f"{x} changed since the last run and the latest log entry doesn't say so")
    for x in dict.fromkeys(re.findall(r"(?i)(?:\bc\.?\s?c\.?|c[eé]dula)[^\n\d]{0,25}\d[\d.]{6,}|(?<![\d.])3\d{2}[ -]?\d{3}[ -]?\d{4}(?!\d)|[\w.+-]+@[\w-]+\.\w+", doc)):
        look.append(f"personal data? '{x.strip()}'")
    print(f"{len(gs)} gaps, {len(gd)} guides, {len(es)} interviews coded, {len(cs)} themes, {len(qs)} quotes, {len(xs)} contradictions")
    print("FAIL\n" + "\n".join(f"- {x}" for x in dict.fromkeys(fail)) if fail else "PASS")
    if look:
        print("REVIEW\n" + "\n".join(f"- {x}" for x in dict.fromkeys(look)))
    return 1 if fail else 0


def empty_zip(p):
    try:
        with zipfile.ZipFile(p) as z:
            return not any(not n.endswith("/") for n in z.namelist())
    except (OSError, zipfile.BadZipFile):
        return False


def stamp(a):
    folder = Path(a.folder).resolve()
    m, (doc, _) = manifest(a.work), load(folder)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    on_disk = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    known = {s["path"] for s in m["sources"]} | {c for s in m["sources"] for c in s["copies"]} | {x for x, _ in m["skipped"]}
    known |= {x.split("!/")[0] for x in known} | {x for x in on_disk - known if x.lower().endswith(".zip") and empty_zip(folder / x)}     # a ZIP is known by what it has inside
    shut = tuple(x for x in known if x.endswith("/"))
    late = [x for x in on_disk - known if x != REPORT and kind_of(Path(x).name) != "junk" and not x.startswith(shut) and Path(x).name.lower() not in CHAIN and x not in not_sources(folder) and not any(q.startswith(".") for q in Path(x).parts)]
    if late:
        sys.exit("these files appeared after prepare; run it again so they are read: " + "; ".join(sorted(late)[:10]))
    out = [f"file {s['sha']} {s['path']}" for s in sources(m)] + [f"sound {h} {x}" for x, h in sound(folder, m).items()] + [f"chain {h} {x}" for x, h in chain(folder).items()] + \
        [f"lead {h} {h}" for h in leads(folder)] + [f"row {h} {k}" for k, h in rowmap(doc).items()] + [f"log {h8(entry(doc))} latest"]
    (folder / REPORT).write_text(f"{doc.rstrip()}\n\n<!-- investigation-interviews record: what the last run covered. Don't edit; the next run uses it.\ndate: {a.today}\n" + "\n".join(out) + "\n-->\n", "utf-8")
    print(f"recorded {len(sources(m))} files and {len(sound(folder, m))} recordings in {REPORT}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    bogota = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).date()
    for c in ("prepare", "find", "check", "stamp"):
        p = sub.add_parser(c)
        p.add_argument("--work", required=True)
        if c == "find":
            p.add_argument("text", nargs="+")
            continue
        p.add_argument("folder")
        p.add_argument("--today", type=dt.date.fromisoformat, default=bogota)
        if c == "prepare":
            p.add_argument("--ocr", action="store_true")
    a = ap.parse_args()
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    sys.exit({"prepare": prepare, "find": find, "check": check, "stamp": stamp}[a.cmd](a))
