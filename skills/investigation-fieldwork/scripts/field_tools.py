#!/usr/bin/env python3
"""Helper for the investigation-fieldwork skill. Reading the notes and deciding what they mean is yours; this reads, compares, counts and verifies.

  prepare <folder> --work <dir> [--ocr]   read every file, say what changed since the last run, spot notes, read photo metadata and GPS tracks
  coords  "4°40'12.3\\"N 74°5'3\\"W" ...     any written coordinate -> decimal degrees
  export  <folder>                        write the tables of FIELDWORK.md as CSV in fieldwork/data/ and print the totals
  check   <folder> --work <dir>           IDs, coordinates, times, codes, quotes, photos, sheets, log and CSV
  stamp   <folder> --work <dir>           last step: record what this run covered

export writes only its three CSV files; stamp writes only the hidden block at the end of FIELDWORK.md. Nothing else writes in the folder.
folder_tools.py, beside this file, is the reader of investigation-context.
"""
import zipfile, argparse, csv, datetime as dt, hashlib, io, json, math, re, signal, statistics, subprocess, sys, unicodedata
import xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import post_files as posts
import guide_files
from folder_tools import kind_of

REPORT = "FIELDWORK.md"
DATA = "fieldwork/data"
CSVS = ("visits", "records", "photos")
CHAIN = {"plan.md", "investigation-plan.md", "context.md", "draft.md", "investigation-draft.md", "factcheck.md", "investigation-factcheck.md", "petitions.md", "investigation-petitions.md",
         "secop.md", "interviews.md", "species.md"}  # may ask for fieldwork, never field data. Two of them have an old and a new name
TODO = re.compile(r"(?i)(?:^|[^a-z])(?:pendientes?|tareas?|tasks?|to-?do)(?:[^a-z].*)?\.(?:md|txt)$")      # lists of tasks the user keeps by hand
ASKS = re.compile(r"(?i)\b(?:(?:trabajo|salida|verificaci[oó]n|visita) (?:de|en) (?:campo|terreno)|en (?:campo|terreno)|visita(?:r|s)?|recorrer|recorridos?|a pie|puntos? fijos?|"
                  r"georreferenci\w+|muestreos?|transectos?|conteos?|aforos?|medir|mediciones?|monitoreos?|encuestar|field\s?work|on (?:the ground|foot|site)|site visits?|visit|walk|transects?|measure|count)\b")
RECORD = re.compile(r"\n*<!-- investigation-fieldwork record\b.*?-->\s*", re.S)
PICS = ("jpg", "jpeg", "png", "webp", "heic", "heif", "tif", "tiff", "dng")
BOX = (-4.3, 13.6, -82.0, -66.8)                       # Colombia, with San Andrés: only to catch swapped columns and lost signs
FAR = 150                                              # metres from the site or the visit before asking
QUOTE = re.compile(r"“([^”]+)”|«([^»]+)»")
ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
MARK = re.compile(r"\[(?:FALTA|MISSING|POR CONFIRMAR|TO CONFIRM|NO APLICA|NOT APPLICABLE)[^\]]*\]", re.I)
HIDDEN = re.compile(r"\[(?:RESTRICTED|RESTRINGID[AO])\]", re.I)
NONE = {"", "—", "-", "–"}
DONE = {"done": "done", "hecha": "done", "partial": "partial", "parcial": "partial"}
HOW = {"counted", "estimated", "measured", "observed", "documented", "reported", "contado", "estimado", "medido", "observado", "documentado", "reportado"}
LEVEL = {"db", "dba", "db a", "c", "f", "ph", "ppm", "ppb", "ntu", "lux", "hpa", "msnm", "masl", "aqi", "ica", "score", "puntaje"}      # units that can't be added up
PRESENT = {"present", "presente"}
PAIR = re.compile(r"(?<![\d.,])(-?\d{1,2}[.,]\d{3,8})\s*°?\s*([NS]?)\s*[,;/ ]+\s*(-?\d{2,3}[.,]\d{3,8})\s*°?\s*([WOE]?)(?![\d.,])", re.I)
DMS = re.compile(r"(\d{1,3})\s*[°º]\s*(\d{1,2}(?:[.,]\d+)?)\s*['’′]\s*(?:(\d{1,2}(?:[.,]\d+)?)\s*(?:\"|”|″|''|’’))?\s*([NSWOE])", re.I)


def h8(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()[:8]


def norm(s):
    s = "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", s).split())


# ---------- coordinates ----------

def parse_coords(s):
    """[(lat, lon, note)] in decimal degrees, WGS84 assumed"""
    out, marks = [], [(m, (int(m[1]) + float(m[2].replace(",", ".")) / 60 + float((m[3] or "0").replace(",", ".")) / 3600)
                       * (-1 if m[4].upper() in "SWO" else 1)) for m in DMS.finditer(s)]
    for (a, x), (b, y) in zip(marks, marks[1:]):
        if a[4].upper() in "NS" and b[4].upper() in "WOE":
            out.append((round(x, 6), round(y, 6), "from degrees, minutes and seconds"))
    for m in PAIR.finditer(DMS.sub(" ", s)):
        x, y = (float(m[i].replace(",", ".")) for i in (1, 3))
        note = []
        if m[2].upper() == "S":
            x = -abs(x)
        if m[4].upper() in ("W", "O"):
            y = -abs(y)
        elif m[4].upper() != "E" and inside(x, -y):
            y, _ = -y, note.append("written without the minus sign or W; Colombia is west, so it was added")
        out.append((x, y, "; ".join(note)))
    for m in re.finditer(r"(?<![\d.,])(-?\d{2}[.,]\d{3,8})\s*[,;/ ]+\s*(\d{1,2}[.,]\d{3,8})(?![\d.,])", s):       # longitude first
        x, y = float(m[1].replace(",", ".")), float(m[2].replace(",", "."))
        if 66 < abs(x) < 82 and not any(abs(o[0] - y) < 1e-9 for o in out):
            out.append((y, -abs(x), "written longitude first; swapped"))
    if not out and re.search(r"(?<!\d)[45]\d{6}(?:[.,]\d+)?(?!\d)", s) and re.search(r"(?<!\d)[12]\d{6}(?:[.,]\d+)?(?!\d)", s):
        out.append((None, None, "looks like projected metres (MAGNA-SIRGAS, perhaps Origen Nacional EPSG:9377), not degrees: convert with a GIS tool, don't guess"))
    return out


def inside(lat, lon):
    return BOX[0] <= lat <= BOX[1] and BOX[2] <= lon <= BOX[3]


def metres(a, b):
    p, q = math.radians(a[0]), math.radians(b[0])
    h = math.sin((q - p) / 2) ** 2 + math.cos(p) * math.cos(q) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 12742000 * math.asin(math.sqrt(h))


def point(a, b):
    try:
        return float(a), float(b)
    except ValueError:
        return None


# ---------- files ----------

def manifest(work):
    f = Path(work) / "manifest.json"
    if not f.exists():
        sys.exit("run prepare first (no manifest in --work)")
    return json.loads(f.read_text("utf-8"))


def ours(path):
    return path == REPORT or path in {f"{DATA}/{x}.csv" for x in CSVS}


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
    return [s for s in m["sources"] if not ours(s["path"]) and s["path"].lower() not in CHAIN and s["path"] not in skip]


def chain(folder):
    return {p.name: h8(RECORD_ANY.sub("", p.read_text("utf-8-sig"))) for p in sorted(folder.iterdir()) if p.is_file() and (p.name.lower() in CHAIN or p == data_guide(folder))}


RECORD_ANY = re.compile(r"<!-- investigation-\w+ record\b.*?-->", re.S)


def requests(folder):
    """{hash: (file, line)}: the lines of the chain and of the task lists that ask for something on site"""
    out = {}
    for p in sorted(folder.iterdir()):
        data = p == data_guide(folder)
        if not p.is_file() or not (data or p.name.lower() in CHAIN or TODO.search(p.name)):
            continue
        inside = False
        for l in (data_open(folder) if data else RECORD_ANY.sub("", p.read_text("utf-8-sig", "replace"))).splitlines():
            if l.startswith("#"):
                inside = bool(re.search(r"(?i)field ?(?:work|verification)|(?:trabajo|verificaci[oó]n) (?:de|en) (?:campo|terreno)", l))
            elif len(norm(l)) > 8 and (inside or ASKS.search(l)):
                out[h8(p.name.lower() + norm(l))] = (p.name, " ".join(l.split()))
    return out


def text_of(work, s):
    f = Path(work) / "text" / f"{s['id']}.txt"
    return f.read_text("utf-8") if f.exists() else ""


def media(folder, m):
    """path -> hash. Files inside a ZIP have no hash"""
    return {x: h8((folder / x).read_bytes()) if (folder / x).is_file() else "--------" for x, k in m["skipped"] if k == "media"}


def is_pic(x):
    return x.lower().rsplit(".", 1)[-1] in PICS


def exif(p):
    """(datetime, lat, lon) of a photo, HEIC included; None where the file doesn't say"""
    try:
        from PIL import Image
    except ImportError:
        return None, None, None
    try:
        raw = p.read_bytes()
        at = next((i for i in (raw.find(b"Exif\0\0II*\0"), raw.find(b"Exif\0\0MM\0*")) if i >= 0), None)
        x = Image.Exif()
        if at is not None:
            x.load(raw[at:])
        elif p.suffix.lower() in (".tif", ".tiff", ".dng", ".png", ".webp"):
            x = Image.open(io.BytesIO(raw)).getexif()
        when = x.get_ifd(0x8769).get(36867) or x.get(306)
        when = dt.datetime.strptime(str(when).strip("\0 "), "%Y:%m:%d %H:%M:%S") if when else None
    except Exception:
        return None, None, None
    try:
        g = x.get_ifd(0x8825)
        deg = lambda v, r: round((float(v[0]) + float(v[1]) / 60 + float(v[2]) / 3600) * (-1 if str(r).strip("\0 ") in "SW" else 1), 6)
        lat, lon = deg(g[2], g[1]), deg(g[4], g[3])
        if math.isnan(lat) or (lat == 0 and lon == 0):
            lat = lon = None
    except Exception:
        lat = lon = None
    return when, lat, lon


CLIPS = ("mp4", "mov", "m4v", "3gp", "mts", "avi", "mkv")


def is_clip(x):
    return x.lower().rsplit(".", 1)[-1] in CLIPS


def clip(p):
    """The same for a video. Its clock is in UTC, and marks the beginning or the end of the clip, depending on the phone"""
    try:
        t = json.loads(subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_entries", "format_tags", str(p)], capture_output=True, timeout=20).stdout)["format"]["tags"]
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return None, None, None
    when = lat = lon = None
    try:
        when = dt.datetime.fromisoformat(t["creation_time"].replace("Z", "+00:00")).astimezone(dt.timezone(dt.timedelta(hours=-5))).replace(tzinfo=None, microsecond=0)
        when = when if when.year > 1990 else None
    except (KeyError, ValueError):
        pass
    g = re.match(r"([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)", t.get("location") or t.get("com.apple.quicktime.location.ISO6709") or "")
    if g and (float(g[1]) or float(g[2])):
        lat, lon = float(g[1]), float(g[2])
    return when, lat, lon


def photo_facts(folder, pics):
    here = [x for x in pics if (is_pic(x) or is_clip(x)) and (folder / x).is_file()]
    with ThreadPoolExecutor(4) as pool:
        got = dict(zip(here, pool.map(lambda x: (exif if is_pic(x) else clip)(folder / x), here)))
    return {x: got.get(x, (None, None, None)) for x in pics if is_pic(x) or is_clip(x)}


def track(s):
    """Waypoints and extent of a GPX or KML"""
    pts, n, first, last = [], 0, None, None
    tag = lambda e: e.tag.split("}")[-1]
    local = lambda t: (dt.datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(dt.timezone(dt.timedelta(hours=-5)))).strftime("%Y-%m-%d %H:%M") if t else ""
    for e in ET.parse(s["file"]).getroot().iter():
        kid = {tag(c): (c.text or "").strip() for c in e}
        if tag(e) == "wpt":
            pts.append((kid.get("name", ""), e.get("lat"), e.get("lon"), local(kid.get("time")), kid.get("desc") or kid.get("cmt") or ""))
        elif tag(e) == "trkpt":
            n, first, last = n + 1, first or local(kid.get("time")), local(kid.get("time")) or last
        elif tag(e) == "Placemark":
            c = next((c.text.strip().split() for c in e.iter() if tag(c) == "coordinates" and c.text), [])
            if len(c) == 1:
                lon, lat = c[0].split(",")[:2]
                pts.append((kid.get("name", ""), lat, lon, "", kid.get("description", "")))
    return pts, n, first, last


# ---------- FIELDWORK.md ----------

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


def sites(doc):
    """ID | Site | Latitude | Longitude | Coordinates from | Why it matters | Access and safety"""
    return rows(section(doc, 2), r"L\d{2,}")


def codes(doc):
    """Code | What is recorded | Includes | Excludes | Unit or scale"""
    return rows(section(doc, 3), r"[A-ZÑ][A-ZÑ0-9_]{1,11}")


def visits(doc):
    """ID | Site | Date | Start | End | Status | Latitude | Longitude | Accuracy | Covered | Observers | Not recorded | Source"""
    return rows(section(doc, 5), r"V\d{2,}")


def records(doc):
    """ID | Visit | Code | Value | Unit | How | Latitude | Longitude | Photos | As noted | Cleaning | Source"""
    return rows(section(doc, 5), r"R\d{3,}")


def photos(doc):
    """File | Visit | Taken | Latitude | Longitude | Point | Shows | Restrictions"""
    return rows(section(doc, 5), r"[^|]+\.\w{3,4}")


def sheets(doc):
    return {m[1]: m[0].strip() for m in re.finditer(r"^### (V\d{2,})\b.*?(?=^###? |\Z)", section(doc, 4), re.M | re.S)}


def pending(doc):
    """[(line, ticked, visit or None, date or None, cancelled)]"""
    out = []
    for m in re.finditer(r"^\s*[-*] \[([ xX])\] (.+)$", section(doc, 1), re.M):
        v, d = re.match(r"\W*(V\d{2,})\b", m[2]), ISO.search(m[2])
        out.append((m[2].strip(), m[1] != " ", v[1] if v else None, d[0] if d else None, bool(re.search(r"(?i)\bcancel", m[2]))))
    return out


def rowmap(doc):
    """Every line a person may edit by hand -> hash, to notice it next time"""
    out = {f"sheet:{k}": h8(v) for k, v in sheets(doc).items()}
    out |= {f"task:{t[2]}": h8(t[0] + str(t[1])) for t in pending(doc) if t[2]}
    for t in (sites(doc), codes(doc), visits(doc), records(doc), photos(doc)):
        out |= {f"row:{r[0]}": h8("|".join(r)) for r in t}
    return out


def value(s):
    """(min, max) of a written value; None if it isn't a number"""
    s = s.strip().replace("≥", ">=")
    n = r"(-?\d+(?:\.\d+)?)"
    m = re.fullmatch(n, s)
    if m:
        return float(m[1]), float(m[1])
    m = re.fullmatch(n + r"\s*[-–]\s*" + n, s)
    if m:
        return float(m[1]), float(m[2])
    m = re.fullmatch(r"<=?\s*" + n, s)                     # below the detection limit, or "fewer than"
    if m:
        return 0.0, float(m[1])
    m = re.fullmatch(r">=?\s*" + n, s)
    return (float(m[1]), None) if m else None


def tidy(x):
    return "" if x is None else f"{x:.6f}".rstrip("0").rstrip(".")


def adds_up(unit):
    """Bags, kWh or people can be added. mg/L, dB, °C, pH, % or a scale of levels can't"""
    u = unit.lower()
    return not ("/" in u or "%" in u or "°" in u or re.search(r"\b(?:per|por)\b|\[no sum", u) or norm(u) in LEVEL)


# ---------- CSV ----------

HEAD = {
    "en": {"visits": "visit,site_id,site,date,start,end,status,latitude,longitude,accuracy_m,covered,observers,not_recorded,source",
           "records": "record,visit,site_id,site,date,code,what,value,value_min,value_max,unit,how,latitude,longitude,coordinates_from,photos,as_noted,cleaning,source",
           "photos": "file,visit,site_id,date,taken,latitude,longitude,point,shows,restrictions"},
    "es": {"visits": "visita,sitio_id,sitio,fecha,inicio,fin,estado,latitud,longitud,precision_m,cubierto,observadores,no_registrado,fuente",
           "records": "registro,visita,sitio_id,sitio,fecha,codigo,que_es,valor,valor_min,valor_max,unidad,como,latitud,longitud,coordenadas_de,fotos,nota_original,limpieza,fuente",
           "photos": "archivo,visita,sitio_id,fecha,tomada,latitud,longitud,punto,muestra,restricciones"}}


def spanish(doc):
    return bool(re.search(r"(?i)pendiente", section(doc, 1).split("\n")[0]))


def tables(doc):
    """name -> CSV text. A blank is always 'not known'; restricted coordinates never leave FIELDWORK.md's notes"""
    es = spanish(doc)
    name, vs, what = {s[0]: s[1] for s in sites(doc)}, {v[0]: v for v in visits(doc) if len(v) == 13}, {c[0]: c[1] for c in codes(doc) if len(c) > 1}
    clean = lambda x: "" if x.strip() in NONE or MARK.fullmatch(x.strip()) or HIDDEN.search(x) else x.replace("`", "").strip()
    xy = lambda a, b: (clean(a), clean(b)) if point(clean(a), clean(b)) else ("", "")
    out = {k: [] for k in CSVS}
    for v in vs.values():
        out["visits"].append([v[0], v[1], name.get(v[1], ""), *map(clean, v[2:6]), *xy(v[6], v[7]), *map(clean, v[8:13])])
    for r in records(doc):
        if len(r) != 12:
            continue
        v, n = vs.get(r[1]), value(r[3])
        lat, lon = xy(r[6], r[7])
        at = ("registro" if es else "record") if lat else ""
        if HIDDEN.search(r[6] + r[7]):
            at = "restringida" if es else "restricted"
        elif not lat and v:
            lat, lon = xy(v[6], v[7])
            at = ("visita" if es else "visit") if lat else ""
        q = QUOTE.search(r[9])
        out["records"].append([r[0], r[1], v[1] if v else "", name.get(v[1], "") if v else "", clean(v[2]) if v else "", r[2], what.get(r[2], ""), clean(r[3]),
                               tidy(n[0]) if n else "", tidy(n[1]) if n else "", clean(r[4]), clean(r[5]), lat, lon, at, clean(r[8]),
                               (q[1] or q[2]) if q else clean(r[9]), clean(r[10]), clean(r[11])])
    for p in photos(doc):
        if len(p) == 8:
            v = vs.get(p[1])
            out["photos"].append([p[0], clean(p[1]), v[1] if v else "", clean(v[2]) if v else "", clean(p[2]), *xy(p[3], p[4]), *map(clean, p[5:8])])
    done = {}
    for k in CSVS:
        f = io.StringIO()
        w = csv.writer(f, lineterminator="\n")
        w.writerow(HEAD["es" if es else "en"][k].split(","))
        w.writerows(out[k])
        done[k] = f.getvalue()
    return done


def effort(s):
    """'200 m, south side' -> (2, '100 m'). The first of length, area, time that is stated exactly once; None if there isn't one"""
    s = re.sub(r"(?i)(?:radius|radio|depth|profundidad|width|ancho|height|altura)\s*(?:of|de)?\s*\d+(?:[.,]\d+)?\s*k?m\b|\d+(?:[.,]\d+)?\s*k?m\s*(?:of |de )?(?:radius|radio|depth|profundidad|wide|ancho|width|height|altura|alto)\b", " ", s)
    for name, units in (("100 m", {"km": 10, "m": .01}), ("ha", {"ha": 1, "m2": .0001, "m²": .0001}), ("hour", {"min": 1 / 60, "h": 1, "horas": 1, "hours": 1, "hora": 1, "hour": 1})):
        x = re.findall(rf"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*({'|'.join(sorted(units, key=len, reverse=True))})(?!\w)", s)
        if x:
            q = float(x[0][0].replace(",", ".")) * units[x[0][1]] if len(x) == 1 else 0
            if not q:
                return None
            for small, k in {"100 m": (("10 m", 10),), "ha": (("100 m2", 100),), "hour": (("10 min", 6),)}[name]:      # never scale up what was seen
                if q < 1:
                    q, name = q * k, small
            return (q, name) if q >= .999 else None
    return None


def export(a):
    folder = Path(a.folder).resolve()
    doc, _ = load(folder)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    if not visits(doc):
        print("no visits with data yet, so no CSV")
        return 0
    (folder / DATA).mkdir(parents=True, exist_ok=True)
    for k, t in tables(doc).items():
        (folder / DATA / f"{k}.csv").write_text(t, "utf-8-sig")
        print(f"{DATA}/{k}.csv: {t.count(chr(10)) - 1} rows")
    units, sums = {c[0]: c[4] for c in codes(doc) if len(c) == 5}, defaultdict(list)
    for r in records(doc):
        if len(r) == 12:
            sums[(r[2], r[1], r[5].strip().lower())].append(value(r[3]) or r[3])
    print("\nFIGURES by code, visit and how they were obtained (n = records). Use these, don't add by hand. Counted, estimated and reported aren't added together, and visits that covered a different extent or time can't be compared as they are")
    for (c, v, how), x in sorted(sums.items()):
        nums, words, u = [y for y in x if isinstance(y, tuple)], [y for y in x if isinstance(y, str)], units.get(c, "")
        far, rate, say = effort(next((r[9] for r in visits(doc) if r[0] == v and len(r) == 13), "")), "", []
        if nums and adds_up(u):
            lo, hi, open_ = sum(y[0] for y in nums), sum(y[1] or y[0] for y in nums), any(y[1] is None for y in nums)
            say = [(f"at least {tidy(lo)}" if open_ else tidy(lo) if lo == hi else f"{tidy(lo)}-{tidy(hi)}") + f" {u}"]
            if far and not open_:
                rate = f" = {tidy(round(lo / far[0], 1))}" + ("" if lo == hi else f"-{tidy(round(hi / far[0], 1))}") + f" per {far[1]}"
        elif nums:
            exact = [y[0] for y in nums if y[0] == y[1]]
            say = [f"min {tidy(min(exact))}, median {tidy(statistics.median(exact))}, max {tidy(max(exact))}" + (f" {u}" if not any(w in u.split("/") for w in words) else "") + " (not added up)"] if exact else []
            if len(exact) < len(nums):
                say.append(f"{len(nums) - len(exact)} ranges or values below or above a limit, left out: say how you treat them")
        if words:
            say.append("not a number: " + ", ".join(words))
        print(f"- {c} · {v} · {how}: {'; '.join(say)} (n={len(x)}){rate}")
    for v in visits(doc):
        if len(v) == 13 and v[11].strip() not in NONE:
            print(f"- {v[0]}: NOT RECORDED {v[11]} (this isn't zero)")
    return 0


# ---------- prepare ----------

def prepare(a):
    folder, work = Path(a.folder).resolve(), Path(a.work).resolve()
    if work == folder or folder in work.parents:
        sys.exit("--work must be outside the investigation folder")
    r = subprocess.run([sys.executable, str(HERE / "folder_tools.py"), "scan", str(folder), "--work", str(work)] + (["--ocr"] if a.ocr else []),
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    m = manifest(work)
    src, (doc, rec), pics, asks = sources(m), load(folder), media(folder, m), chain(folder)
    d, fresh = None, None
    if doc is None:
        print(f"MODE: first run ({REPORT} doesn't exist)")
    elif not rec:
        print(f"MODE: update, but {REPORT} has no record of what it covered. Compare it with every file below, and don't rewrite what it says")
    else:
        d = compare({s["path"]: s["sha"] for s in src} | pics, before(folder, rec) | recorded(rec, "media"))
        c, hand = compare(asks, recorded(rec, "chain")), compare(rowmap(doc), recorded(rec, "row"))
        loose = [t for t in pending(doc) if not t[2]]
        last = re.search(r"^date: (.+)$", rec, re.M)
        print(f"MODE: update (last run {last[1] if last else '?'})")
        for k, label in (("new", "NEW"), ("changed", "CHANGED"), ("removed", "REMOVED")):
            shots = [x for x in d[k] if x in pics]
            for x in d[k]:
                if x not in pics:
                    print(f"{label}: {x}")
            if shots:
                print(f"{label} MEDIA ({len(shots)}): {'; '.join(shots[:12])}" + (f" ... all in {work}/photos.csv" if len(shots) > 12 else ""))
        for x, y in d["moved"]:
            print(f"MOVED: {x} -> {y} (update the path)")
        for k in ("new", "changed", "removed"):
            for x in c[k]:
                print(f"{k.upper()} IN THE CHAIN: {x} (does it ask for new fieldwork, or drop some?)")
        for x in hand["changed"] + hand["new"] + hand["removed"]:
            kind, key = x.split(":", 1)
            what = "CHANGED" if x in hand["changed"] else "ADDED" if x in hand["new"] else "DELETED"
            print({"sheet": f"SHEET {what} BY HAND: {key}" + (" (filled in? treat it as raw notes)" if what == "CHANGED" else ""),
                   "task": f"PENDING TASK {what} BY HAND: {key}", "row": f"ROW {what} BY HAND: {key} (keep the user's version)"}[kind])
        if not any(d.values()) and not any(c.values()) and not any(hand.values()) and not loose:
            print("NOTHING NEW in the folder or in the file. Dates may still have passed: see PENDING")
        fresh = set(d["new"] + d["changed"])
        for k in CSVS:
            f, was = folder / DATA / f"{k}.csv", recorded(rec, "csv").get(k)
            if was and f.exists() and h8(f.read_bytes()) != was:
                print(f"CSV EDITED BY HAND: {DATA}/{k}.csv. Bring the edit into section 5 before export overwrites it")
    if doc:
        print("\nPENDING")
        have, vs = sheets(doc), {v[0] for v in visits(doc)}
        was = recorded(rec, "row")
        edited = {v for v, t in have.items() if was.get(f"sheet:{v}", h8(t)) != h8(t)}
        for line, tick, v, day, off in pending(doc):
            say = "cancelled" if off else "NO ID AND NO SHEET: new task, prepare it" if not v else "has data: take it out of section 1" if v in vs and v not in have else \
                "its sheet was changed by hand: read it" if v in edited else \
                "TICKED WITHOUT DATA: ask for the notes" if tick else "NO SHEET: write it" if v not in have else \
                f"DATE PASSED ({day}): was it done?" if day and day < str(a.today) else "ready"
            print(f"- {line[:140]}  -> {say}")
        if not pending(doc):
            print("- none")
    st = [s for s in map(lambda s: (s[0], s[1], point(s[2], s[3])) if len(s) == 7 else None, sites(doc or "")) if s and s[2]]
    near = lambda q: min(((metres(q, s[2]), s[0]) for s in st), default=None)
    print(f"\nFILES ({len(src)}). The signs are hints: open every {'one marked *' if fresh is not None else 'file'}")
    plain = []
    for s in src:
        t = text_of(work, s)
        star = "* " if fresh is not None and s["path"] in fresh else ""
        pts = parse_coords(t) if s["ext"] not in ("gpx", "kml") else []
        sign = [f"{len(pts)} coordinates"] * bool(pts)
        ids = sorted(set(re.findall(r"\bV\d{2,}\b", t)))
        sign += [f"mentions {', '.join(ids[:6])}"] * bool(ids)
        if re.search(r"(?i)notas? de campo|field ?notes?|diario de campo|visita (?:a|al|de campo)|salida de campo|recorrido|bit[aá]cora", s["path"] + " " + t):
            sign.append("reads like fieldwork")
        sign += [x for x in s.get("notes", []) if "LOOK AT THEM" in x]
        if s["status"] != "ok" or sign:
            print(f"- {star}{s['path']} -> text/{s['id']}.txt" + (f" [{s['status']}]" if s["status"] != "ok" else "") + (f" ({'; '.join(sign)})" if sign else ""))
        else:
            plain.append(star + s["path"])
        if s["ext"] in ("gpx", "kml"):
            try:
                w, n, x, y = track(s)
                print(f"    track: {n} points" + (f", {x} to {y} (converted from UTC to Bogotá time)" if x else "") if n else "    no track")
                for p in w[:60]:
                    q = point(p[1], p[2])
                    print(f"    waypoint {p[0] or '(no name)'}: {p[1]}, {p[2]} {p[3]} {p[4]}".rstrip() + (f" · {near(q)[0]:.0f} m from {near(q)[1]}" if q and near(q) else ""))
            except Exception as e:
                print(f"    could not be parsed ({type(e).__name__}): read the text")
    if plain:
        print("- no sign of field data (they may still ask for a visit or name a place): " + "; ".join(plain))
    facts = photo_facts(folder, pics)
    if pics:
        with open(work / "photos.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow("file,new,taken,latitude,longitude,nearest_site,metres".split(","))
            days = defaultdict(list)
            for x in pics:
                when, lat, lon = facts.get(x, (None, None, None))
                n = near((lat, lon)) if lat is not None else None
                w.writerow([x, "yes" if fresh is None or x in fresh else "", when or "", lat or "", lon or "", n[1] if n else "", round(n[0]) if n else ""])
                if is_pic(x) or is_clip(x):
                    days[str(when.date()) if when else "no date in the file"].append((when, lat, lon, x, n))
        print(f"\nMEDIA ({len(pics)}). Time and GPS as the camera wrote them, one row per file in {work}/photos.csv")
        for k, x in sorted(days.items()):
            gps = [y for y in x if y[1] is not None]
            when = sorted(y[0] for y in x if y[0])
            close = sorted({y[4][1] for y in gps if y[4] and y[4][0] <= FAR})
            print(f"- {k}: {sum(is_pic(y[3]) for y in x)} photos, {sum(is_clip(y[3]) for y in x)} videos" + (f", {when[0]:%H:%M} to {when[-1]:%H:%M}" if when else "") + f", {len(gps)} with GPS"
                  + (f", near {', '.join(close)}" if close else "") + (f": {'; '.join(y[3] for y in x[:5])}" if not when else ""))
        rest = [x for x in pics if not is_pic(x) and not is_clip(x)]
        if rest:
            print("- audio and others: " + "; ".join(rest[:20]))
    bad = [s["path"] for s in src if s["status"] != "ok"] + [f"{x} ({k})" for x, k in m["skipped"]
           if k not in ("media", "binary", "lockfile", "existing CONTEXT.md", "fact-check report", "software folder", "draft of the story", "petitions tracker", "petition not filed yet", "copy of an annex", posts.KIND)]
    if bad:
        print("\nNO TEXT YET (rerun with --ocr or look at the pages): " + "; ".join(bad))
    want, known = requests(folder), recorded(rec, "ask")
    if want:
        show = {h: x for h, x in want.items() if h not in known}
        print(f"\nLINES THAT MAY ASK FOR FIELDWORK ({len(want)}" + (f", {len(show)} new since the last run" if known else "") + "). Compare them with section 1. They are hints: the files can ask in other words")
        for f in dict.fromkeys(f for f, _ in show.values()):
            ls = [l for g, l in show.values() if g == f]
            print(f"- {f}\n" + "\n".join(f"    {'* ' if known else ''}{l[:240]}" for l in ls[:30]) + (f"\n    ... and {len(ls) - 30} more" if len(ls) > 30 else ""))
    if asks:
        print("\nALSO IN THE CHAIN: " + ", ".join(asks))
    return 0


def coords(a):
    for s in a.text:
        found = parse_coords(s)
        for lat, lon, note in found:
            print(f"{s} -> " + (f"{lat}, {lon}" + ("" if inside(lat, lon) else "  OUTSIDE COLOMBIA: check it, unless the investigation goes there") if lat is not None else "?") + (f"  ({note})" if note else ""))
        if not found:
            print(f"{s} -> not recognised")
    return 0


# ---------- check ----------

def check(a):
    folder = Path(a.folder).resolve()
    doc, rec = load(folder)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    m = manifest(a.work)
    src, pics = sources(m), media(folder, m)
    flat = {s["path"]: norm(text_of(a.work, s)) for s in src}
    blind = {s["path"] for s in src if s["status"] != "ok"}
    fail, look = [], []
    for n in range(1, 9):
        if not section(doc, n):
            fail.append(f"section {n} is missing")
    ls, cs, vs, rs, ps = sites(doc), codes(doc), visits(doc), records(doc), photos(doc)
    for t, n, what in ((ls, 7, "site"), (cs, 5, "code"), (vs, 13, "visit"), (rs, 12, "record"), (ps, 8, "photo")):
        for r in t:
            if len(r) != n:
                fail.append(f"{what} {r[0]}: the row has {len(r)} columns, not {n} (a loose | inside a cell?)")
        for x in sorted({r[0] for r in t if [y[0] for y in t].count(r[0]) > 1}):
            fail.append(f"{what} {x} is repeated")
    ls, cs, vs, rs, ps = ([r for r in t if len(r) == n] for t, n in ((ls, 7), (cs, 5), (vs, 13), (rs, 12), (ps, 8)))
    at, unit = {}, {c[0]: c[4] for c in cs}

    def place(who, x, y):
        """A valid point, or None when it is declared missing"""
        if HIDDEN.search(x + y) or x.strip() in NONE and y.strip() in NONE:
            return None
        q = point(x, y)
        if not q:
            if not MARK.search(x + y):
                fail.append(f"{who}: '{x}, {y}' isn't decimal degrees with a point, nor a mark")
        elif not inside(*q) and any(inside(*z) for z in ((q[1], q[0]), (q[0], -q[1]), (-q[0], q[1]), (q[1], -q[0]))) or abs(q[0]) > 90 or abs(q[1]) > 180:
            fail.append(f"{who}: {x}, {y} is outside Colombia (swapped, or a missing minus sign?)")
        else:
            if min(len(z.partition(".")[2]) for z in (x, y)) < 4:
                look.append(f"{who}: {x}, {y} has fewer than 4 decimals, so it can be off by more than 10 m. Is that all the notes give?")
            if not inside(*q):
                look.append(f"{who}: {x}, {y} is outside Colombia. Does the investigation go there?")
            return q

    for s in ls:
        at[s[0]] = place(s[0], s[2], s[3])
        if not at[s[0]] and not MARK.search(s[2] + s[3]) and not HIDDEN.search(s[2] + s[3]):
            fail.append(f"{s[0]}: no coordinates and no mark")
        if at[s[0]] and s[4].strip() in NONE:
            fail.append(f"{s[0]}: say where its coordinates come from")
    if not cs:
        fail.append("section 3 has no codes")
    have, spots, facts = {v[0]: v for v in vs}, {}, photo_facts(folder, [x for x in pics])
    names = {Path(x).name for x in pics}
    clock = lambda s: dt.time.fromisoformat(s) if re.fullmatch(r"\d{2}:\d{2}", s.strip()) else None

    def origin(who, cell):
        files = re.findall(r"`([^`]+)`", cell)
        for f in files:
            if ours(f):
                fail.append(f"{who}: {f} can't be a source, it is made here. Save the raw notes in fieldwork/notes/ and cite them")
            elif f in not_sources(folder):
                fail.append(f"{who}: {f} isn't evidence, investigation-data made it. Cite the raw file it comes from")
            elif f not in flat and f not in pics and not any(f in s["copies"] for s in src):
                fail.append(f"{who}: its source isn't in the folder: {f}")
        if not files and not MARK.search(cell):         # a removed file is declared as missing
            fail.append(f"{who}: no source file in `backticks`")
        return files

    for v in vs:
        i = v[0]
        if v[1] not in at:
            fail.append(f"{i}: site {v[1]} isn't in section 2")
        try:
            day = dt.date.fromisoformat(v[2].strip())
            if day > a.today:
                fail.append(f"{i}: {day} is in the future, but it has data")
        except ValueError:
            day = None
            if not MARK.search(v[2]):
                fail.append(f"{i}: date '{v[2]}' isn't YYYY-MM-DD nor a mark")
        t0, t1 = clock(v[3]), clock(v[4])
        for x, t in ((v[3], t0), (v[4], t1)):
            if not t and not MARK.search(x) and x.strip() not in NONE:
                fail.append(f"{i}: time '{x}' isn't HH:MM nor a mark")
        if t0 and t1 and t1 < t0:
            fail.append(f"{i}: it ends before it starts")
        if v[5].strip().lower() not in DONE:
            fail.append(f"{i}: unknown status '{v[5]}'")
        spots[i] = place(i, v[6], v[7])
        if spots[i] and at.get(v[1]) and metres(spots[i], at[v[1]]) > FAR:
            look.append(f"{i}: recorded {metres(spots[i], at[v[1]]):.0f} m from {v[1]}. Another place, or a wrong point? Nothing to do if the site is that large")
        if v[9].strip() in NONE:
            look.append(f"{i}: it doesn't say what was covered (length, area, time, people or homes), so its figures can't be compared")
        origin(i, v[12])
        seen, missing = {r[2] for r in rs if r[1] == i}, set(re.findall(r"[A-ZÑ][A-ZÑ0-9_]{1,11}", v[11]))
        for c in unit:
            if c not in seen and c not in missing:
                fail.append(f"{i}: {c} has no record and isn't under 'Not recorded'. Zero only if the notes say so")
            if c in seen and c in missing:
                fail.append(f"{i}: {c} is recorded and also under 'Not recorded'")
        for c in missing - set(unit):
            fail.append(f"{i}: 'Not recorded' names {c}, which isn't a code")
        if day and v[0] in sheets(doc):
            fail.append(f"{i}: it has data, so its sheet comes out of section 4 (the raw notes stay in their file)")
    pts = defaultdict(set)
    for i, q in spots.items():
        if q:
            pts[q].add(have[i][1])
    for q, x in pts.items():
        if len(x) > 1:
            look.append(f"{', '.join(sorted(x))} have visits with exactly the same point {q}. Copied from one to the other?")
    seen = defaultdict(list)
    for r in rs:
        i = r[0]
        if r[1] not in have:
            fail.append(f"{i}: visit {r[1]} isn't in the Visits table")
        if r[2] not in unit:
            fail.append(f"{i}: code {r[2]} isn't in section 3")
        n, scale = value(r[3]), [x.strip().lower() for x in unit.get(r[2], "").split("/")] if "/" in unit.get(r[2], "") else []
        if not n and r[3].strip().lower() not in PRESENT and r[3].strip().lower() not in scale:
            fail.append(f"{i}: value '{r[3]}' isn't a number, a range, >n, 'present', or a level of {r[2]}")
        if n and n[1] is not None and n[1] < n[0]:
            fail.append(f"{i}: the range is upside down")
        whole = re.sub(r"\[no sum[^\]]*\]", "", unit.get(r[2], ""))
        same = "".join(r[4].lower().split()) == "".join(whole.lower().split())          # mg/L and µg/m3 keep their signs
        if n and not same and not (scale and (r[3].strip() in scale or n == (0, 0))):
            fail.append(f"{i}: unit '{r[4]}', but {r[2]} is recorded in '{whole.strip()}'")
        if r[5].strip().lower() not in HOW:
            fail.append(f"{i}: 'how' must be counted, estimated, measured, observed, documented or reported")
        q = place(i, r[6], r[7])
        if q and spots.get(r[1]) and metres(q, spots[r[1]]) > 1000:
            look.append(f"{i}: {metres(q, spots[r[1]]):.0f} m from the point of {r[1]}")
        for x in re.findall(r"`([^`]+)`", r[8]):
            if x not in pics and Path(x).name not in names:
                fail.append(f"{i}: photo not in the folder: {x}")
            if HIDDEN.search(r[6] + r[7]) and any(z[0].endswith(x) and point(z[3], z[4]) for z in ps):
                fail.append(f"{i}: its place is restricted, but the Photos table gives the coordinates of {x}")
        files, said = origin(i, r[11]), ["".join(x) for x in QUOTE.findall(r[9])]
        if not said:
            fail.append(f"{i}: 'As noted' needs the words of the notes, in “ ”")
        for z in said if files else []:
            bits = [w for w in map(norm, re.split(r"\[[^\]]*\]|\(?(?:\.\.\.|…)\)?", z)) if w]
            rx = r"\b" + r"\b.{0,200}?\b".join(map(re.escape, bits)) + r"\b"          # whole words, in order: "2 bolsas" isn't in "12 bolsas"
            if not bits or not any(re.search(rx, flat[f]) for f in files if f in flat):
                (look if any(f in blind or f in pics for f in files) else fail).append(f"{i}: these words aren't in {', '.join(files) or 'any source'}: “{z[:80]}”")
        digits = {float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", " ".join(said))}
        if n and said and r[10].strip() in NONE and not (n == (0, 0) and re.search(r"(?i)\b(?:no|ning[uú]n\w*|sin|cero|nada|none|zero|not|any)\b", " ".join(said))) and not all(x is None or abs(x) in digits or x == 0 and "<" in r[3] for x in n):
            look.append(f"{i}: {r[3]} isn't written as a figure in “{said[0][:60]}”. Say in 'Cleaning' how you got it")
        seen[(r[1], r[2], r[3], norm(r[9]), r[6], r[7], r[11])].append(i)
    for x in seen.values():
        if len(x) > 1:
            look.append(f"{', '.join(x)} say the same thing. The same item twice?")
    listed = set()
    for p in ps:
        hit = [x for x in pics if x == p[0] or Path(x).name == p[0]]
        listed.update(hit)
        if not hit:
            fail.append(f"photo not in the folder: {p[0]}")
        elif p[0] not in pics:
            fail.append(f"photo {p[0]}: give its full path, {hit[0]}")
        if p[1] not in have and not MARK.search(p[1]):
            fail.append(f"photo {p[0]}: visit '{p[1]}' isn't in the Visits table, nor a mark")
        q, (when, lat, lon) = place(p[0], p[3], p[4]), facts.get(hit[0], (None,) * 3) if hit else (None,) * 3
        v = have.get(p[1])
        if q and lat is not None and metres(q, (lat, lon)) > 20:
            fail.append(f"photo {p[0]}: its point isn't the one in the file ({lat}, {lon})")
        if lat is not None and v and spots.get(p[1]) and metres((lat, lon), spots[p[1]]) > 1000:
            look.append(f"photo {p[0]}: taken {metres((lat, lon), spots[p[1]]):.0f} m from {p[1]}. Another visit?")
        if when and v and ISO.fullmatch(v[2].strip()) and str(when.date()) != v[2].strip():
            look.append(f"photo {p[0]}: the camera says {when:%Y-%m-%d %H:%M} and {p[1]} was on {v[2]}. Another visit, or a camera with the wrong date?")
    logs = section(doc, 8)
    loose = [x for x in pics if x not in listed and is_pic(x) and x not in logs]
    if loose:
        look.append(f"{len(loose)} photos are neither in the Photos table nor named in the log: {'; '.join(loose[:8])}")
    have_sheet = sheets(doc)
    for line, tick, v, day, off in pending(doc):
        if off:
            continue
        if not v:
            fail.append(f"pending task without an ID or a sheet: {line[:90]}")
        elif v in have:
            fail.append(f"{v} has data and is still pending")
        elif v not in have_sheet:
            fail.append(f"{v} is pending and has no sheet in section 4")
    tasks = {t[2] for t in pending(doc)}
    for v, t in have_sheet.items():
        if v not in tasks:
            fail.append(f"{v} has a sheet but isn't in section 1")
        site = re.search(r"\bL\d{2,}\b", t.splitlines()[0])
        if not site or site[0] not in at:
            fail.append(f"{v}: the title of its sheet must name a site of section 2")
        for c in unit:
            if not re.search(rf"\b{c}\b", t):
                fail.append(f"{v}: its sheet doesn't ask for {c}")
    if vs:
        for k, t in tables(doc).items():
            f = folder / DATA / f"{k}.csv"
            if not f.exists() or f.read_text("utf-8-sig") != t:
                fail.append(f"{DATA}/{k}.csv doesn't match section 5: run export")
        for l in section(doc, 6).splitlines()[1:]:
            if re.search(r"\d", re.sub(r"\b[VLR]\d+\b|`[^`]*`", "", l)) and not re.search(r"\[calc|\b[VR]\d{2,}\b|`", l) and not l.startswith("|"):
                look.append(f"section 6, a figure without its record or [calc]: {l.strip()[:90]}")
    if rec:
        old = compare({s["path"]: s["sha"] for s in src} | pics, before(folder, rec) | recorded(rec, "media"))
        old2 = compare(chain(folder), recorded(rec, "chain"))
        latest = (re.findall(r"^### .*?(?=^### |\Z)", section(doc, 8), re.M | re.S) or [""])[0]
        for k in ("new", "changed", "removed"):
            fail += [f"{k} file missing from the latest log entry: {x}" for x in old[k] + old2[k] if x not in latest and x not in listed]
        ids = {*at, *unit, *have, *(r[0] for r in rs), *tasks}
        now, was = rowmap(doc), recorded(rec, "row")
        if recorded(rec, "log").get("latest") == h8(latest.strip()) and (any(old.values()) or any(old2.values()) or any(now.get(k) != h for k, h in was.items()) or set(now) - set(was)):
            fail.append("something changed since the last run, but section 8 has no new entry")
        told = set(re.findall(r"\b[A-Z]+\d*\b", latest))
        for k, i, j in re.findall(r"\b([RVL])(\d+)\s*(?:-|–|a|to)\s*[RVL](\d+)\b", latest):        # R013-R021
            told |= {f"{k}{n:0{len(i)}d}" for n in range(int(i), int(j) + 1)}
        for key in was:
            kind, x = key.split(":", 1)
            if x not in ids and x not in listed and not any(re.search(rf"\b{re.escape(x)}\b", l) and re.search(r"(?i)elimin|borr|quit|remov|delet", l) for l in logs.splitlines()):
                fail.append(f"{x} disappeared, and no line of the log says that it was removed and why")
            elif kind == "row" and key in now and now[key] != was[key] and x not in told and Path(x).name not in latest:
                look.append(f"{x} changed since the last run and the latest log entry doesn't say so")
    else:
        used = doc
        for s in src:
            if s["path"] not in used and re.search(r"(?i)notas? de campo|field ?notes?|visita de campo|salida de campo", s["path"] + " " + text_of(a.work, s)[:3000]):
                look.append(f"reads like fieldwork and isn't mentioned: {s['path']}")
    for x in dict.fromkeys(re.findall(r"(?i)(?:c\.?\s?c\.?|c[eé]dula)[^\n\d]{0,25}\d[\d.]{6,}|(?<![\d.])3\d{2}[ -]?\d{3}[ -]?\d{4}(?!\d)", doc)):
        look.append(f"personal data? '{x.strip()}'")
    print(f"{len(ls)} sites, {len(vs)} visits with data, {len(rs)} records, {len(ps)} photos, {len(have_sheet)} sheets ready")
    print("FAIL\n" + "\n".join(f"- {x}" for x in fail) if fail else "PASS")
    if look:
        print("REVIEW\n" + "\n".join(f"- {x}" for x in look))
    return 1 if fail else 0


def empty_zip(p):
    try:
        with zipfile.ZipFile(p) as z:
            return not any(not n.endswith("/") for n in z.namelist())
    except (OSError, zipfile.BadZipFile):
        return False


def stamp(a):
    folder = Path(a.folder).resolve()
    m = manifest(a.work)
    doc, _ = load(folder)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    on_disk = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}
    known = {s["path"] for s in m["sources"]} | {c for s in m["sources"] for c in s["copies"]} | {x for x, _ in m["skipped"]}
    known |= {x.split("!/")[0] for x in known} | {x for x in on_disk - known if x.lower().endswith(".zip") and empty_zip(folder / x)}     # a ZIP is known by what it has inside
    shut = tuple(x for x in known if x.endswith("/"))             # node_modules and the like: listed as one entry
    late = [x for x in on_disk - known if not ours(x) and kind_of(Path(x).name) != "junk" and not x.startswith(shut) and Path(x).name.lower() not in CHAIN and x not in not_sources(folder) and not any(q.startswith(".") for q in Path(x).parts)]
    if late:
        sys.exit("these files appeared after prepare; run it again so they are read: " + "; ".join(sorted(late)[:10]))
    out = [f"file {s['sha']} {s['path']}" for s in sources(m)] + [f"media {h} {x}" for x, h in media(folder, m).items()] + \
        [f"chain {h} {x}" for x, h in chain(folder).items()] + [f"ask {h} {h}" for h in requests(folder)] + [f"row {h} {k}" for k, h in rowmap(doc).items()] + \
        [f"csv {h8((folder / DATA / (k + '.csv')).read_bytes())} {k}" for k in CSVS if (folder / DATA / f"{k}.csv").exists()]
    out.append(f"log {h8((re.findall(r'^### .*?(?=^### |' + chr(92) + 'Z)', section(doc, 8), re.M | re.S) or [''])[0].strip())} latest")
    (folder / REPORT).write_text(f"{doc.rstrip()}\n\n<!-- investigation-fieldwork record: what the last run covered. Don't edit; the next run uses it.\n"
                                 f"date: {a.today}\n" + "\n".join(out) + "\n-->\n", "utf-8")
    print(f"recorded {len(sources(m))} files and {len(media(folder, m))} media in {REPORT}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    bogota = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).date()
    for c in ("prepare", "coords", "export", "check", "stamp"):
        p = sub.add_parser(c)
        if c == "coords":
            p.add_argument("text", nargs="+")
            continue
        p.add_argument("folder")
        p.add_argument("--today", type=dt.date.fromisoformat, default=bogota)
        if c != "export":
            p.add_argument("--work", required=True)
        if c == "prepare":
            p.add_argument("--ocr", action="store_true")
    a = argparse.Namespace(cmd="coords", text=sys.argv[2:]) if sys.argv[1:2] == ["coords"] and sys.argv[2:] not in ([], ["-h"]) else ap.parse_args()   # "-74.08" isn't an option
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    sys.exit({"prepare": prepare, "coords": coords, "export": export, "check": check, "stamp": stamp}[a.cmd](a))
