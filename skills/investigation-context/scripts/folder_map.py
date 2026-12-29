"""Keeps an investigation folder in the order of the folder map (see SKILL.md). Standard library only.

  tidy <folder>                                   read-only: folders missing, loose files, folders with another name
  move <folder> --moves <file.json> [--dry-run]   do the approved moves and correct the paths written in the guides

The JSON is a list of [from, to], relative to the folder: [["ley-99.pdf", "leyes_y_sentencias/"], ["fotos/", "media/fotos/"]].
A find of the web search that is discarded takes a third value, the reason: ["news_and_web_pages/search/W03-x.html", "news_and_web_pages/search/set_aside/", "repeats W01"].
A folder is merged into the destination, file by file. A file inside it can have its own line, which wins.
Nothing is deleted, overwritten or renamed, except folders and the proof that a petition was filed, which becomes constancia-<number> in its own folder. If one move can't be done, none is.
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tempfile, unicodedata
from collections import Counter
from pathlib import Path
from urllib.parse import quote

import guide_files as guides
import interview_files as interviews
import petition_files as petitions

PETITIONS, REPLIES = "derechos_de_peticion", "respuestas_de_entidades"
MAP = [PETITIONS, REPLIES, "media/fotos", "media/videos", "media/audios", "media/maps", "data/raw", "interviews/raw", "interviews/transcripts",
       "fieldwork", "news_and_web_pages", "news_and_web_pages/search", "documentos_tecnicos", "leyes_y_sentencias", "notas", "secop", "species"]
SEARCH = "news_and_web_pages/search/"             # what the web search of investigation-plan saved, until it is sorted
LOG, ASIDE = SEARCH + "SEARCH.md", SEARCH + "set_aside/"
TOP = {x.split("/")[0] for x in MAP}
GUIDES = {f"{x}.md" for x in ("plan context petitions requests interviews fieldwork secop species data draft factcheck post publish "
                              "investigation-plan investigation-draft investigation-petitions investigation-factcheck claude agents readme todo").split()}
MANUAL = "# How to work in this investigation"      # the AGENTS.md of investigation-plan: its paths are the map itself, not files that move
SKIP = {"node_modules", "__pycache__", "__MACOSX"}
OLD = {"media/fotos": "fotos foto fotografias photos imagenes", "media/videos": "videos video", "media/audios": "audios audio", "media/maps": "mapas maps",
       "notas": "notas propias|mis notas|notes", "interviews/transcripts": "transcripts transcripciones", PETITIONS: "derechos peticion|peticiones|petitions",
       REPLIES: "respuestas|respuestas entidades", "news_and_web_pages": "noticias prensa news", "leyes_y_sentencias": "leyes|normas|normatividad|leyes sentencias",
       "documentos_tecnicos": "documentos tecnicos|informes tecnicos", "secop/documentos": "contratos contracts", "data/raw": "datos datasets crudos", "species": "especies"}
IMAGE = set("jpg jpeg png gif webp bmp tif tiff heic svg raw cr2 nef dng".split())
VIDEO = set("mp4 mov avi mkv webm m4v mts 3gp".split())
SOUND = set("mp3 wav m4a aac ogg opus flac wma aiff".split())
TABLE = set("csv tsv xlsx xlsm xls ods json sqlite db parquet".split())
GEO = set("geojson kml kmz gpkg shp shx dbf prj cpg gpx".split())
# how each skill fingerprints its own guide in the hidden record: {script: [guide, expression that gives a dict or a list]}
PRINTS = {
    "investigation-fieldwork/scripts/field_tools.py": ["FIELDWORK.md", "{**t.rowmap(t.load(f)[0]), 'log': t.h8((t.re.findall(r'^### .*?(?=^### |\\Z)', t.section(t.load(f)[0], 8), t.re.M | t.re.S) or [''])[0].strip())}"],
    "investigation-interviews/scripts/interview_tools.py": ["INTERVIEWS.md", "{**t.rowmap(t.load(f)[0]), 'log': t.h8(t.entry(t.load(f)[0]))}"],
    "investigation-data/scripts/data_tools.py": ["DATA.md", "{**t.rowmap(t.load(f)[0]), 'log': t.h8((t.re.findall(r'^### .*?(?=^### |\\Z)', t.section(t.load(f)[0], 8), t.re.M | t.re.S) or [''])[0].strip())}"],
    "investigation-secop/scripts/secop_tools.py": ["SECOP.md", "{**{i: t.h8('|'.join(r)) for i, r in t.all_rows(t.load(f)[0]).items()}, 'log': t.h8(t.latest_log(t.load(f)[0]).strip())}"],
    "species-check/scripts/species_tools.py": ["SPECIES.md", "{**{i: t.h8('|'.join(r[0]) + t.card(t.RECORD.sub('', t.load(f)[0]), i)) for i, r in t.rows(t.load(f)[0]).items()}, 'log': t.h8(t.latest_log(t.load(f)[0]).strip())}"],
    "investigation-draft/scripts/draft_tools.py": ["DRAFT.md", "[t.text_sha(t.split_draft((f / 'DRAFT.md').read_text('utf-8'))[0])]"],
    "investigation-factcheck/scripts/factcheck_tools.py": ["DRAFT.md", "[t.h8(t.draft_text(f, None))]"],
    "investigation-publish/scripts/publish_tools.py": ["POST.md", "[x for x in t.snapshot(f) if not x.startswith(('file ', 'guide '))]"],
}
RECORD = re.compile(r"<!-- [\w-]+ record\b.*?-->", re.S)


def plain(s):
    s = "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))
    return " ".join(w for w in re.split(r"[\W_]+", s) if w and w not in ("de", "y", "la"))


SAME = {plain(x): x for x in MAP if "/" not in x} | {plain(x): x for x in TOP}
SAME = {plain(n): to for to, names in OLD.items() for n in (names.split("|") if "|" in names else names.split())} | SAME


def h8(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()[:8]


# ---------- tidy ----------

def guess(p):
    """(destination or '?', why)"""
    ext = p.suffix.lower().lstrip(".")
    if petitions.marker(p):
        return "?", f"petition {petitions.marker(p)} made by investigation-petitions-builder: {PETITIONS}/<INSTITUTION>/<petition>/"
    if re.search(r"(?i)constancia|radicad|acuse", p.name):
        return "?", "looks like a proof of filing or a reply: goes with its petition"
    if ext in IMAGE:
        return "media/fotos/", "image. Look at it: a finished map goes to media/maps/, a scanned document to its own kind"
    if ext in VIDEO:
        return "media/videos/", "video. If it is a recorded interview: interviews/raw/"
    if ext in SOUND:
        return "?", "audio: an interview goes to interviews/raw/, a soundscape or audio to publish to media/audios/"
    if ext in GEO:
        return "data/raw/", "map data"
    if ext in TABLE:
        return "data/raw/", "dataset. If it came with a reply, it goes with the reply"
    if ext in ("vtt", "srt"):
        return "interviews/transcripts/", "subtitles or transcript"
    if ext in ("html", "htm", "mhtml", "url", "webloc"):
        return "news_and_web_pages/", "saved web page"
    return "?", "open it to know what it is"


def files_in(d):
    return [Path(a) / f for a, _, fs in os.walk(d) for f in fs]


def institution(d):
    """(destination, why) if this folder of the root holds petitions made by the builder, or None"""
    made = [(p, petitions.marker(p)) for p in files_in(d) if p.suffix.lower() == ".docx" and petitions.marker(p)]
    if not made:
        return None
    others = [x.name for x in d.iterdir() if x.is_dir() and x.name != "anexos"]
    if len(made) == 1 and made[0][0].parent == d and not others:
        return f"{PETITIONS}/{d.name}/{made[0][1]}_{made[0][0].stem}/", "one petition"
    return "?", f"{len(made)} petitions" + (f" and the folders {', '.join(others)}" if others else "") + f": each petition to {PETITIONS}/{d.name}/<petition>/, each reply to {REPLIES}/{d.name}/<petition>/"


def finds(folder):
    """[(file, destination, why)] of the web search that are still to sort. The log has the suggestion of whoever found it"""
    log, out = {}, []
    if (folder / LOG).is_file():
        for l in (folder / LOG).read_text("utf-8-sig", "replace").splitlines():
            c = [x.strip() for x in l.strip().strip("|").split("|")]
            if re.fullmatch(r"W\d+", c[0]) and len(c) >= 12:
                log[c[1].strip("`")] = (c[10], f"{c[0]}, {c[9]}: {c[8]}")
    for p in sorted(files_in(folder / SEARCH)):
        rel = p.relative_to(folder).as_posix()
        if rel != LOG and not rel.startswith(ASIDE) and not p.name.startswith((".", "~$")):
            out.append((rel, *(log.get(rel) or (guess(p)[0], guess(p)[1] + ". It isn't in SEARCH.md"))))
    return out


def tidy(folder):
    missing = [x for x in MAP if not (folder / x).is_dir()]
    loose, dirs = [], []
    for p in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
        if p.name.startswith((".", "~$")) or p.is_symlink():
            continue
        if p.is_file():
            if p.name.lower() not in GUIDES:
                loose.append((p.name, *guess(p)))
        elif p.name not in TOP and p.name not in SKIP and not (p / "pyvenv.cfg").exists():
            to = SAME.get(plain(p.name))
            why = "the map's name for it" + (". Are any of them interviews? Those go to interviews/raw/" if to == "media/audios" else "")
            dirs.append((p.name + "/", *(institution(p) or ((to + "/", why) if to else ("?", f"not in the map, {len(files_in(p))} files: look inside")))))
    renames = []
    for r in petitions.rows(folder):
        if not petitions.UNFILED.match(r[6]):
            for f in re.findall(r"`([^`]+)`", r[8]):
                m = re.match(rf"({PETITIONS}/[^/]+/)(D\d+)(_[^/]+)/", f)
                if m and (folder / m[0]).is_dir():
                    renames.append((m[0], f"{m[1]}{r[0]}{m[3]}/", f"it was filed: {m[2]} is now {r[0]}"))
    web = finds(folder)
    print("MISSING FOLDERS: " + (", ".join(missing) or "none"))
    for title, xs in (("LOOSE FILES in the root", loose), ("FOLDERS that aren't in the map", dirs), ("PETITIONS already filed", list(dict.fromkeys(renames))), ("FOUND ON THE WEB, to sort", web)):
        print(f"{title}: {len(xs) or 'none'}")
        for a, b, why in xs:
            print(f"  {a} -> {b}  ({why})")
    print("IN ORDER" if not (loose or dirs or renames or web) else "Nothing was moved. '?' is for you to decide by opening the file")


# ---------- move ----------

def expand(folder, moves):
    """({old file: new file}, {old folder/: new folder/}, problems)"""
    files, dirs, bad = {}, {}, []
    clean = lambda s: re.sub(r"^\./", "", s.strip())
    for a, b in sorted(((clean(a), clean(b)) for a, b, *_ in moves), key=lambda x: x[0].count("/")):      # the most specific last, so it wins
        src = folder / a.rstrip("/")
        a = a.rstrip("/")
        if a == LOG or (folder / LOG).is_file() and LOG.startswith(a + "/"):
            bad.append(f"the log of the web search stays where it is; move the finds one by one: {a}")
            continue
        if not a or ".." in Path(a).parts + Path(b).parts or Path(a).is_absolute() or Path(b).is_absolute():
            bad.append(f"outside the folder: {a or '.'} -> {b}")
        elif src.is_symlink() or not src.exists():
            bad.append(f"{'it is a link' if src.is_symlink() else 'not found'}: {a}")
        elif b.split("/")[0] not in TOP:
            bad.append(f"not a folder of the map: {b}")
        elif src.is_dir():
            b = b.rstrip("/")
            if b == a or b.startswith(a + "/"):
                bad.append(f"a folder can't go inside itself: {a} -> {b}")
                continue
            dirs[a + "/"] = b + "/"
            for p in files_in(src):
                rel = p.relative_to(folder).as_posix()
                files[rel] = b + rel[len(a):]
            bad += [f"there is a link inside: {p.relative_to(folder)}" for p in src.rglob("*") if p.is_symlink()]
        else:
            if "/" not in a and a.lower() in GUIDES:
                bad.append(f"it belongs in the root: {a}")
            to = b + src.name if b.endswith("/") else b
            up = a.rsplit("/", 1)[0] + "/"
            proof = up.startswith(PETITIONS + "/") and up.count("/") == 3 and to.rsplit("/", 1)[0] + "/" == dirs.get(up, up) \
                and re.fullmatch(r"constancia-[\w.-]*\d{4}[\w.-]*", Path(to).stem) and Path(to).suffix == src.suffix
            if to.rsplit("/", 1)[-1] != src.name and not proof:
                bad.append(f"files aren't renamed; end the folder with '/': {a} -> {b}")
            files[a] = to
    files = {a: b for a, b in files.items() if a != b}
    for b, n in Counter(files.values()).items():
        if n > 1:
            bad.append(f"{n} files would become {b}")
        if os.path.lexists(folder / b):
            a = next(x for x in files if files[x] == b)
            bad.append(f"already exists: {b}" + (", identical to " if (folder / b).is_file() and h8((folder / a).read_bytes()) == h8((folder / b).read_bytes()) else ", and is different from ") + a)
        for up in Path(b).parents:
            if (folder / up).is_file():
                bad.append(f"{up} is a file, so it can't hold {b}")
    return files, dirs, bad


def rewriter(files, dirs):
    """Function that changes the old paths of a text into the new ones, in one pass. -> (text, how many)"""
    forms = lambda s: {s, unicodedata.normalize("NFC", s), unicodedata.normalize("NFD", s), quote(s)}
    new = {}
    for a, b in {**files, **dirs}.items():
        for x in forms(a):
            new[x] = quote(b) if x == quote(a) and x != a else b
    pat = re.compile(r"(?<![\w/.%-])(\./)?(" + "|".join(re.escape(x) for x in sorted(new, key=len, reverse=True)) + r")(?![\w%]|\.\w)") if new else None
    inner = re.compile(r"(?<![\w/.%-])(\./)?(" + "|".join(re.escape(x) for x in sorted((x for x in new if x.endswith("/")), key=len, reverse=True)) + r")(?=[\w%]|\.\w)") if dirs else None

    def line(l, code):
        """code: a line of a hidden record or of a script, where everything is a path"""
        n = 0

        def spot(m):
            before = l[:m.start()]
            return code or before.count("`") % 2 == 1 or before.endswith(("](", "| "))

        def whole(m):
            nonlocal n
            if "/" not in m[2] and not spot(m):      # a bare name in the prose may be anything, even part of a quote
                return m[0]
            n += 1
            return (m[1] or "") + new[m[2]]

        def part(m):                                 # a file of the folder that no longer exists, or 'fotos/videos' in a sentence
            nonlocal n
            if not spot(m):
                return m[0]
            n += 1
            return (m[1] or "") + new[m[2]]
        if pat:
            if inner:                                # both in one pass, or a new path would be changed again
                both = re.compile(f"(?:{pat.pattern})|(?:{inner.pattern})")

                def either(m):
                    k = 1 if m[2] else 3

                    class M:                         # the same match, with the groups of its half
                        start = staticmethod(m.start)
                        def __getitem__(self, i): return m[0] if i == 0 else m[k + i - 1]
                    return (whole if k == 1 else part)(M())
                return both.sub(either, l), n
            l = pat.sub(whole, l)
        return l, n

    def text(t, code=False):
        out, n, at = [], 0, 0
        spans = [(m.start(), m.end()) for m in RECORD.finditer(t)]
        for l in t.splitlines(True):
            x, k = line(l, code or any(a <= at < b for a, b in spans))
            at += len(l)
            out.append(x)
            n += k
        return "".join(out), n
    return text


def codes(folder, paths):
    """{(file, way of counting): code}. The codes by which one guide remembers the version of another"""
    out = {(n, "guide"): c for n, c in guides.codes(folder).items()}
    if interviews.report(folder):
        out[interviews.report(folder).name, "guide"] = interviews.code(folder)
    for p in paths:
        out[p.name, "chain"] = h8(re.sub(r"<!-- (?:investigation-\w+|species-check) record\b.*?-->", "", p.read_text("utf-8-sig", "replace"), flags=re.S))
        out[p.name, "raw"] = h8(p.read_bytes())
    return out


def prints(was, folder, changed):
    """{old fingerprint: new one} of the rows, lines and drafts where only a path changed, so that no skill takes them for edits by hand.
    `was` holds the guides as they were. Each skill calculates its own"""
    swap, failed = {}, []
    for p in changed:
        a, b = ((d / p.name).read_text("utf-8-sig").splitlines() for d in (was, folder)) if p.suffix == ".md" else ((), ())
        swap |= {h8(x.strip()): h8(y.strip()) for x, y in zip(a, b) if x != y}
    names = {p.name for p in changed}
    for script, (guide, say) in PRINTS.items():
        s = Path(__file__).resolve().parents[2] / script
        if guide not in names or not s.is_file():
            continue
        code = (f"import json, sys; from pathlib import Path; sys.path.insert(0, {str(s.parent)!r}); import {s.stem} as t; out = []\n"
                f"for f in map(Path, sys.argv[1:]):\n    out.append({say})\nprint(json.dumps(out, default=str))")
        r = subprocess.run([sys.executable, "-B", "-c", code, str(was), str(folder)], capture_output=True, text=True)
        try:
            a, b = json.loads(r.stdout.splitlines()[-1])
            if len(a) != len(b):
                raise ValueError
            pairs = list(zip(*(x.values() if isinstance(x, dict) else x for x in (a, b))))      # by position: a photo's row is named by its path
        except (ValueError, IndexError):
            failed.append(guide)
            continue
        for x, y in pairs:
            hx, hy = (re.findall(r"\b[0-9a-f]{8}\b", z) for z in (x, y))
            swap |= {i: j for i, j in zip(hx, hy) if i != j}
    if failed:
        print(f"FINGERPRINTS not refreshed: {', '.join(dict.fromkeys(failed))}. Its skill may say that rows were changed by hand; only their paths changed")
    return swap


def recode(p, old, new, record_only):
    """Put the new codes where the current ones were. A code that was already out of date stays, so that its skill still notices"""
    swap = {old[k]: new[k] for k in old if k in new and old[k] != new[k]}
    if not swap:
        return
    t = p.read_bytes().decode("utf-8")
    f = lambda s: re.sub(r"\b[0-9a-f]{8}\b", lambda m: swap.get(m[0], m[0]), s)
    x = RECORD.sub(lambda m: f(m[0]), t) if record_only else f(t)
    if x != t:
        p.write_bytes(x.encode("utf-8"))


def sorted_finds(text, files, why):
    """The status of the finds that were just moved. `text` already has the new paths"""
    new = {b: a for a, b in files.items()}
    out = []
    for l in text.splitlines(True):
        c = l.rstrip("\n").rstrip().removesuffix("|").split("|")
        f = c[2].strip(" `") if len(c) >= 13 and re.fullmatch(r" *W\d+ *", c[1]) else None
        if f in new:
            reason = re.sub(r"\s+", " ", why.get(new[f], "").replace("|", "/")).strip()
            c[12] = f" set aside: {reason} " if f.startswith(ASIDE) else " to sort " if f.startswith(SEARCH) else " sorted "
            l = "|".join(c) + "|\n"
        out.append(l)
    return "".join(out)


def ignored(folder, rels):
    r = subprocess.run(["git", "-C", str(folder), "check-ignore", "-z", "--stdin"], input="\0".join(rels).encode(), capture_output=True) if rels else None
    return set(r.stdout.decode().split("\0")) - {""} if r and r.returncode == 0 else set()


def move(folder, listing, dry):
    moves = json.loads(Path(listing).read_text("utf-8"))
    why = {re.sub(r"^\./", "", x[0].strip()): x[2] for x in moves if len(x) > 2}
    files, dirs, bad = expand(folder, moves)
    bad += [f"say why it is set aside, as a third value: {a}" for a, b in files.items() if b.startswith(ASIDE) and not why.get(a, "").strip()]
    if bad:
        sys.exit("NOTHING WAS MOVED. Correct the list:\n" + "\n".join("  - " + x for x in dict.fromkeys(bad)))
    root = [p for p in sorted(folder.iterdir()) if p.is_file() and not p.is_symlink() and p.name.lower() in GUIDES]
    root = [p for p in root if not (p.name.lower() == "agents.md" and MANUAL in p.read_text("utf-8-sig", "replace"))]
    recipes = sorted((folder / "data/recipes").glob("*.py"))
    log = [folder / LOG] if (folder / LOG).is_file() else []
    fix, changed = rewriter(files, dirs), {}
    for p in root + recipes + log:
        try:
            t, n = fix(p.read_bytes().decode("utf-8"), p in recipes)
        except UnicodeDecodeError:
            print(f"NOT UTF-8, so its paths weren't corrected: {p.name}")
            continue
        if n:
            changed[p] = (sorted_finds(t, files, why) if p in log else t, n)
    print(f"{'WOULD MOVE' if dry else 'MOVED'}: {len(files)} files")
    shown = {a: b for a, b in files.items() if not any(a.startswith(d) and b == e + a[len(d):] for d, e in dirs.items())}
    for a, b in {**dirs, **shown}.items():
        print(f"  {a} -> {b}")
    if not dry:
        old, hidden = codes(folder, root), ignored(folder, list(files))
        was = Path(tempfile.mkdtemp())
        for p in root:
            shutil.copy2(p, was)
        for a, b in files.items():
            (folder / b).parent.mkdir(parents=True, exist_ok=True)
            (folder / a).rename(folder / b)
        for d in dirs:
            for a, _, _ in os.walk(folder / d, topdown=False):
                try:
                    os.rmdir(a)                      # only works on an empty folder
                except OSError:
                    print(f"  still there, not empty: {Path(a).relative_to(folder)}/")
        for p, (t, _) in changed.items():
            p.write_bytes(t.encode("utf-8"))
        swap = prints(was, folder, [p for p in changed if p in root])
        shutil.rmtree(was)
        for p in root:
            recode(p, {k: k for k in swap}, swap, True)
        ctx = [p for p in root if p.name.lower() == "context.md"]
        rest = [p for p in root if p not in ctx]
        now = {k: v for k, v in codes(folder, root).items() if k[1] != "raw" and k[0].lower() != "context.md"}
        for p in root:
            recode(p, old, now, True)
        for p in ctx:                                # its header names the codes of the guides, the tracker's over the whole file
            recode(p, old, {k: v for k, v in codes(folder, root).items() if k[0].lower() != "context.md"}, False)
        now = {k: v for k, v in codes(folder, ctx).items() if k[0].lower() == "context.md"}
        for p in rest:
            recode(p, old, now, True)
        lost = sorted({files[x] for x in hidden} - ignored(folder, [files[x] for x in hidden]))
        if lost:                                     # git kept them out by the old name
            whole = {e for d, e in dirs.items() if all(x in hidden for x in files if x.startswith(d)) and {p.relative_to(folder).as_posix() for p in files_in(folder / e)} <= set(files.values())}
            esc = lambda s: re.sub(r"([\\*?\[\] ])", r"\\\1", s)
            lines = [f"/{esc(e)}" for e in sorted(whole)] + [f"/{esc(x)}" for x in lost if not any(x.startswith(e) for e in whole)]
            g = folder / ".gitignore"
            was = g.read_text("utf-8") if g.exists() else ""
            g.write_text(was + ("\n" if was and not was.endswith("\n") else "") + "\n".join(lines) + "\n", "utf-8")
            print(".gitignore: added, because git was ignoring them under the old name: " + ", ".join(lines))
    print(f"PATHS {'TO CORRECT' if dry else 'CORRECTED'}: " + (", ".join(f"{p.relative_to(folder).as_posix()} ({n})" for p, (_, n) in changed.items()) or "none"))
    if any(p in changed for p in recipes):
        print("The recipes changed: run python3 data/recipes/datakit.py in the folder, so that data/log/ names the new paths")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tidy").add_argument("folder")
    m = sub.add_parser("move")
    m.add_argument("folder"); m.add_argument("--moves", required=True); m.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    where = Path(a.folder).resolve()
    if not where.is_dir():
        sys.exit(f"Not a folder: {where}")
    tidy(where) if a.cmd == "tidy" else move(where, a.moves, a.dry_run)
