#!/usr/bin/env python3
"""Helper for the species-check skill. Reading and judging is yours; this extracts, queries, compares and verifies.

  prepare <folder> --work <dir> [--ocr]     read every file and PLAN.md, find species names, say what changed since the last run
  common  NAME ...                          species that a common name may refer to (candidates, never an answer)
  lookup  <folder> (--name N ... | --list FILE | --recheck) [--department D --elevation M]
                                            ask the lists for plants and animals, save what they say in <folder>/species/, show the comparison
                                            a name that is both a plant and an animal: --name "animal: Liriope"
  tables  <folder> [--lang es|en] [--outside FILE]
                                            sections 2, 3 and 6 of SPECIES.md, filled in from the saved copies and what SPECIES.md already says.
                                            --outside: names that don't belong in PLAN.md, one per line
  check   <folder> --work <dir>             wording, links, codes, IDs, counts and log of SPECIES.md
  stamp   <folder> --work <dir>             last step: record what this run covered

lookup writes only in <folder>/species/. stamp writes only the hidden block at the end of SPECIES.md.
folder_tools.py, beside this file, is the reader of investigation-context.
"""
import argparse, datetime as dt, hashlib, http.client, json, re, signal, subprocess, sys, threading, time, unicodedata, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import chain_files as chains
import desk_files as desk
import guide_files
REPORT = "SPECIES.md"
OWN = {"plan.md", "draft.md", "investigation-plan.md", "investigation-draft.md", "context.md", "factcheck.md", "investigation-factcheck.md", "petitions.md", "requests.md", "investigation-petitions.md",
       "interviews.md", "fieldwork.md", "secop.md", "data.md", "post.md", "publish.md", REPORT.lower()}      # guides and drafts, never the source of a list of species
RECORD = re.compile(r"\n*<!-- species-check record\b.*?-->\s*", re.S)
API = "https://api.gbif.org/v1/"
HEADERS = {"Accept": "application/json", "User-Agent": "species-check"}
MARK = re.compile(r"\[(?:POR CONFIRMAR|FALTA)[^\]]*\]", re.I)

# key -> (GBIF dataset, scope). Checked on 2026-12-26; references/sources.md says what each one is and where it misleads
SOURCES = {
    "CATALOGO": ("5c0b1470-8884-4914-ae76-70a7c81d6d08", "Colombia"),
    "KEW": ("f382f0ce-323a-4091-bb9f-add557f3a9a2", "world, by country"),
    "RES0067": ("cf2486de-2844-44c1-b1db-7805bcf7534f", "Colombia, legal"),
    "PLAN": ("fe8a949e-ea81-4a58-8871-e50032e11415", "Colombia"),
    "GRIIS": ("168568e7-eb5f-4ef6-8c59-f73ceaf57e91", "Colombia"),
    "HUMBOLDT": ("dc7695df-3c05-41ca-bde1-f2fd1ef73ead", "Colombia"),
    "JBB": ("729f5b8c-4185-47f3-932e-81ac968e617f", "Bogotá"),
    "HUMEDALES": ("3f6f525c-97a4-41d4-890d-e934ff3dc65c", "Bogotá wetlands"),
    "GISD": ("b351a324-77c4-41c9-a909-f30f77268bc4", "world"),
    "ACO": ("6c9c4b08-4cec-4160-a708-7f16060d7db0", "Colombia, birds"),
    "MAMIFEROS": ("e8b9ed9b-f715-4eac-ae24-772fbf40d7ae", "Colombia, mammals"),
    "PECES": ("7e3a2242-46d6-4b90-b80c-42c5d27ed93b", "Colombia, freshwater fishes"),
    "ODONATA": ("26733296-44fa-4839-8473-18dc1df704a5", "Colombia, dragonflies"),
    "FAUNAINV": ("90e4f0e7-aff0-46c4-8c19-c772be546d9f", "Colombia"),
    "RES0126": ("09174029-d182-442c-a12f-8013aee328d7", "Colombia, legal"),
    "IUCN": ("19491596-35ae-4a91-9a98-85cf505f1bd3", "world")}
PLANTS = {"CATALOGO", "KEW", "HUMBOLDT", "JBB", "HUMEDALES"}
FISH = {None, "Actinopterygii", "Elasmobranchii", "Holocephali", "Cephalaspidomorphi", "Petromyzonti", "Myxini", "Dipneusti", "Sarcopterygii"}      # GBIF gives no class to the bony fishes
ONLY = {"ACO": lambda r: r.get("class") == "Aves", "MAMIFEROS": lambda r: r.get("class") == "Mammalia", "PECES": lambda r: r.get("phylum") == "Chordata" and r.get("class") in FISH,
        "ODONATA": lambda r: r.get("order") == "Odonata", "FAUNAINV": lambda r: True}
GROUPS = {"Plantae": "plant", "Animalia": "animal"}
KINGDOMS = {"plant": "Plantae", "animal": "Animalia"}
GROUP_ES = {"plant": "planta", "animal": "animal", "other": "otro"}
BY_DATASET = {d: k for k, (d, _) in SOURCES.items()}
KEEP = {"Rango de distribución altitudinal", "Región biogeográfica", "Distribución global", "Estatus en Colombia", "Origen", "Potencial de establecimiento e invasión Lista Flora Exótica",
        "Invasividad Resolución 207 MADS", "Evaluación del riesgo", "Reporte de invasión", "Estado de cada taxón"}      # of the free descriptions, the ones that bear on status

CODES = {  # code: (English, Spanish)
    "native": ("native", "nativa"), "introduced": ("introduced", "introducida"), "disputed": ("disputed", "en disputa"), "unresolved": ("unresolved", "sin resolver"),
    "recorded": ("recorded in this area", "registrada en esta zona"), "outside": ("native, not recorded in this area", "nativa, sin registro en esta zona"), "not native": ("not native", "no nativa"),
    "declared": ("declared invasive", "declarada invasora"), "listed": ("listed as invasive, not declared", "señalada como invasora, no declarada"),
    "split": ("sources disagree, not declared", "las fuentes difieren, no declarada"), "potential": ("potential, not declared", "potencial, no declarada"),
    "elsewhere": ("only reported elsewhere, not declared", "solo reportada en otros lugares, no declarada"), "none": ("no report found, not declared", "sin reportes, no declarada")}
HEAD = {"en": ("| ID | Name in the list | Accepted name | Group | In PLAN.md | Where it is listed | Origin in Colombia | In this area | Invasive | Threatened | Copy |", "| Source | What it says | Record |", "| Source | Citation | Scope | Consulted |"),
        "es": ("| ID | Nombre en la lista | Nombre aceptado | Grupo | En PLAN.md | Dónde aparece | Origen en Colombia | En esta zona | Invasora | Amenazada | Copia |", "| Fuente | Qué dice | Registro |", "| Fuente | Cita | Alcance | Consulta |")}
COLS = ("id", "names", "accepted", "group", "plan", "where", "origin", "area", "invasive", "threat", "copy")
COLS_1 = ("id", "names", "accepted", "where", "origin", "area", "invasive", "copy")      # until 2026-12-29: only plants, without the plan
FORMAT = "format: 2"


# the script's own words in Spanish. What a source says is never translated
KEY_ES = {"Colombia": "en Colombia", "areas": "países o regiones", "native to": "nativa de", "genus in Colombia": "el género en Colombia"}
WORD_ES = {"not listed": "no figura", "native": "nativa", "introduced": "introducida", "no distribution given": "sin distribución", "not given": "sin dato", "none native": "ninguna especie nativa",
           "has native species": "tiene especies nativas", "not checked": "sin comprobar"}
SCOPE_ES = {"world, by country": "mundo, por país", "Colombia, legal": "Colombia, legal", "Bogotá wetlands": "humedales de Bogotá", "world": "mundo", "Colombia, birds": "Colombia, aves", "Colombia, mammals": "Colombia, mamíferos",
            "Colombia, freshwater fishes": "Colombia, peces de agua dulce", "Colombia, dragonflies": "Colombia, libélulas"}
NOTE_ES = [(r"spelling: the list says (“.*”), read as (.*)", r"ortografía: la lista dice \1, se leyó como \2"), (r"cultivar(.*) left out: the lists work by species", r"cultivar\1 omitido: las fuentes trabajan por especie"),
           (r"identification marked as doubtful", "identificación marcada como dudosa"), (r"no species with this name in GBIF", "no hay una especie con este nombre en GBIF"),
           (r"no Colombian list has it: .*", "ninguna lista colombiana la tiene: el origen se apoya solo en el área nativa que da Kew, y ninguna evaluó si invade"),
           (r"the name is used in more than one kingdom: .*", "el nombre existe en más de un reino: hay que decir si es planta o animal"),
           (r"several species share this name: (.*?)\. Look.*", r"varias especies comparten este nombre: \1"), (r"(\w+) is a (\w+), not a species", r"\1 es un grupo (\2), no una especie"),
           (r"no Colombian list says.*", "ninguna lista colombiana consultada dice si es nativa: hay que leer una fuente a mano"),
           (r"(\w+) has another species with the name (.*): left out", r"\1 tiene otra planta con el nombre \2: se dejó por fuera"), (r"(\w+) (.*): checked as the species (.*)", r"\2 (\1): se consultó como la especie \3"),
           (r"(\d+) synonyms; the first 80 were searched", r"\1 sinónimos; se buscaron los primeros 80")]


def spanish(note):
    for a, b in NOTE_ES:
        if re.search(a, note):
            return re.sub(a, b, note)
    return note


class Offline(Exception):
    pass


# ---------- text ----------

def h8(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()[:8]


def plain(s):
    s = "".join(c for c in unicodedata.normalize("NFKD", (s or "").lower()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", s.replace("×", " ")).split())


def load(folder):
    f = Path(folder) / REPORT
    if not f.exists():
        return None, ""
    t = f.read_text("utf-8-sig")
    r = RECORD.search(t)
    return RECORD.sub("\n", t), r[0] if r else ""


def recorded(rec, kind):
    return {chains.now(l.split(" ", 2)[2]): l.split(" ", 2)[1] for l in rec.splitlines() if re.match(rf"{kind} \S+ \S", l) and not (kind == "file" and desk.is_desk(l.split(" ", 2)[2]))}      # an older version recorded README.md and the like: they aren't gone, they never were sources


def section(doc, n):
    x = re.search(rf"^## {n}\b.*?(?=^## \d|\Z)", doc, re.M | re.S)
    return x[0] if x else ""


def rows(doc):
    out = {}
    for l in section(doc, 2).splitlines():
        c = [x.strip().replace("\\|", "|") for x in re.split(r"(?<!\\)\|", l.strip().strip("|"))]
        if re.fullmatch(r"\W*SP\d{2,}\W*", c[0]):
            out.setdefault(c[0].strip("*` "), []).append(c)
    return out


def cells(c):
    """A row by the name of its columns, in the old or the new format. None if it has another number of columns"""
    k = {11: COLS, 8: COLS_1}.get(len(c))
    return dict.fromkeys(COLS) | dict(zip(k, c)) if k else None


def split(names):
    return [x for x in re.split(r"\s*;\s*", names.replace("*", "").strip()) if x]


def plan_file(folder):
    return next((p for p in Path(folder).iterdir() if p.name.lower() == "plan.md" and p.is_file()), None)


def plan_code(cell):
    """yes | named | out | none"""
    t = plain(cell or "")
    return "named" if re.match(r"(?:yes|si) (?:named|nombrad[ao])\b", t) else "yes" if re.match(r"(?:yes|si)\b", t) else "out" if t.startswith(("not in plan", "fuera del plan")) else \
        "none" if t.startswith(("no plan md", "sin plan md")) else None


def named_in(plan, names):
    """Sections of the plan that write one of these names"""
    out = []
    for b in re.split(r"(?m)^(?=## )", plan):
        if any(f" {plain(n)} " in f" {plain(b)} " for n in names if plain(n)):
            h = re.match(r"## (\d+)", b)
            out.append(h[1] if h else "0")
    return out


def card(doc, i):
    x = re.search(rf"^### {i}\b.*?(?=^### |^## |\Z)", section(doc, 3), re.M | re.S)
    return x[0] if x else ""


def code_of(cell):
    """The code of a cell, whatever the language. The cell may go on after it: 'en disputa: ...'"""
    t = plain(MARK.sub("", cell))
    hits = [(len(plain(w)), k) for k, ws in CODES.items() for w in ws if t.startswith(plain(w))]
    return max(hits)[1] if hits else None


# ---------- GBIF ----------

LINE = threading.local()


def fetch(u):
    """(HTTP status, body). Keeps the connection open: a folder can need two thousand questions"""
    if urllib.request.getproxies():
        with urllib.request.urlopen(urllib.request.Request(u, headers=HEADERS), timeout=60) as r:
            return r.status, r.read()
    x = urllib.parse.urlsplit(u)
    for again in (True, False):
        c = getattr(LINE, "c", None)
        fresh = c is None
        if fresh:
            c = LINE.c = http.client.HTTPSConnection(x.netloc, timeout=60)
        try:
            c.request("GET", x.path + ("?" + x.query if x.query else ""), headers=HEADERS)
            r = c.getresponse()
            b = r.read()
        except (OSError, http.client.HTTPException) as e:
            c.close()
            LINE.c = None
            if again and not fresh:      # the server closed an idle connection
                continue
            raise OSError(str(e) or type(e).__name__)
        if r.status in (301, 302, 303, 307, 308):
            with urllib.request.urlopen(urllib.request.Request(u, headers=HEADERS), timeout=60) as r:
                return r.status, r.read()
        if r.status >= 400:
            raise urllib.error.HTTPError(u, r.status, r.reason, r.headers, None)
        return r.status, b


def get(path, q=None, tries=4):
    u = API + path + ("?" + urllib.parse.urlencode(q, doseq=True) if q else "")
    for n in range(tries):
        try:
            code, b = fetch(u)
            return json.loads(b) if b.strip() or code != 204 else {}      # 204: it has nothing about this one
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {}
            if e.code in (403, 407):
                raise Offline(f"HTTP {e.code}")
            err = f"HTTP {e.code}"
        except (OSError, ValueError) as e:
            err = str(e)
        if n < tries - 1:
            time.sleep(2 ** n)
    raise Offline(err)


def authors(s):
    return {x for x in plain(re.sub(r"\b(?:ex|et|al|f|in)\b\.?", " ", s or "")).split() if len(x) > 2 and not x.isdigit()}


def tidy(name):
    """(name to search, what was taken off or doubted)"""
    notes, n = [], " ".join(name.replace("_", " ").split())
    if re.search(r"\b(?:cf|aff)\.?\s", n):
        notes.append("identification marked as doubtful (cf./aff.)")
        n = re.sub(r"\b(?:cf|aff)\.?\s", "", n)
    cv = re.search(r"\s*(?:['‘’\"“”][^'‘’\"“”]+['‘’\"“”]|\bcv\.?\s.+|\bvar\.\s+[A-Z].*)$", n)
    if cv:
        notes.append(f"cultivar{cv[0].rstrip()} left out: the lists work by species")
        n = n[:cv.start()].strip()
    n = re.sub(r"\s+(?:spp?|sp\. ?\d*|especies?)\.?$", "", n)
    n = re.sub(r"\s+[xX]\s+", " × ", n)
    w = n.split()
    if w and (n.isupper() or w[0][:1].islower()):
        n = " ".join([w[0].capitalize()] + [x.lower() for x in w[1:]])
    return n, notes


def match(name, kingdom=None):
    return get("species/match", {"name": name, "verbose": "true"} | ({"kingdom": kingdom} if kingdom else {}))


def sure(m):
    return m.get("matchType") in ("EXACT", "FUZZY")


def resolve(name, group=None):
    """(match, kingdoms where the name exists). Without a kingdom GBIF answers NONE to a name that is a plant and an animal"""
    m = match(name, KINGDOMS.get(group))
    if len(name.split()) == 1 and m.get("rank") != "GENUS":      # 'Liriope' alone: GBIF gives up, and the genera are among the alternatives
        gen = {x["kingdom"]: x for x in reversed(m.get("alternatives", [])) if x.get("canonicalName") == name and x.get("rank") == "GENUS" and x.get("status") == "ACCEPTED"}
        if gen:
            return next(iter(gen.values())), sorted(gen)
    if group:
        return m, []
    same = lambda x: x.get("canonicalName") == name and x.get("rank") == m.get("rank") and x.get("status") == "ACCEPTED" and x.get("matchType", "EXACT") == "EXACT"
    if sure(m):
        return m, sorted({m.get("kingdom")} | {x.get("kingdom") for x in m.get("alternatives", []) if same(x)} - {None})
    if m.get("canonicalName") == name.split()[0] and m.get("rank") == "GENUS":
        return m, []
    hits = [x for x in (match(name, k) for k in KINGDOMS.values()) if sure(x) or (x.get("rank") == "GENUS" and x.get("canonicalName") == name.split()[0])]
    return (hits[0], [x["kingdom"] for x in hits]) if hits else (m, [])


def wording(key, v):
    """What the original record says, in its own words. GBIF's interpreted fields drop 'Nativa | Cultivada', 'Invasora' and isInvasive, so don't use them"""
    out, ext = {}, {k.split("/")[-1]: x for k, x in v.get("extensions", {}).items()}
    short = lambda e: {k.split("/")[-1]: x for k, x in e.items()}
    dist = [short(e) for e in ext.get("Distribution", [])]
    if key == "KEW":
        area = lambda e: (e.get("locality") or e.get("locationID", "")) + ("" if not e.get("threatStatus") and not e.get("occurrenceStatus") else f" ({e.get('threatStatus') or e.get('occurrenceStatus')})")
        col = [e for e in dist if e.get("locationID") == "TDWG:CLM"]
        home = [area(e) for e in dist if not e.get("establishmentMeans")]
        out["Colombia"] = " / ".join((e.get("establishmentMeans") or "native") + (f" ({e.get('threatStatus') or e.get('occurrenceStatus')})" if e.get("threatStatus") or e.get("occurrenceStatus") else "") for e in col) or ("not listed" if dist else "no distribution given")
        out["areas"] = len(dist)
        out["native to"] = v.get("http://rs.tdwg.org/dwc/terms/taxonRemarks") or ", ".join(home[:12]) or "not given"
    else:
        for k in ("establishmentMeans", "degreeOfEstablishment", "occurrenceStatus", "locality"):
            x = list(dict.fromkeys(e[k] for e in dist if e.get(k)))
            if x:
                out[k] = " / ".join(x)
        inv = [short(e).get("isInvasive") for e in ext.get("SpeciesProfile", [])]
        if key == "ACO":
            inv = [x for x in inv if x != "FALSO"]      # it is there by default for every bird
        if key == "RES0126":
            out["threatStatus"] = " / ".join(dict.fromkeys(e["threatStatus"] for e in dist if e.get("threatStatus")))
        if any(inv):
            out["isInvasive"] = " / ".join(x for x in inv if x)
        for e in map(short, ext.get("Description", [])):
            if e.get("type") in KEEP and e.get("description"):
                out[e["type"]] = e["description"]
        r = v.get("http://rs.tdwg.org/dwc/terms/taxonRemarks")
        if r and key in ("JBB", "RES0067", "HUMEDALES", "RES0126"):
            out["taxonRemarks"] = r.split(" | Nombres comunes tomados")[0]
    return out


def prefix(name):
    """'animal: Liriope' -> ('animal', 'Liriope')"""
    x = re.match(r"(?i)\s*(plant|planta|animal)\s*:\s*(.+)", name)
    return (x[1].lower()[:5].replace("anima", "animal"), x[2].strip()) if x else (None, name)


def ask(name, group=None, place=None):
    """Everything the lists say about one name"""
    clean, notes = tidy(name)
    m, reigns = resolve(clean, group)
    r = {"name": name, "searched": clean, "notes": notes, "match": m.get("matchType", "NONE"), "matched": m.get("scientificName"), "rank": m.get("rank"), "backbone": m.get("usageKey"),
         "group": GROUPS.get(m.get("kingdom"), "other" if m.get("kingdom") else None), "phylum": m.get("phylum"), "class": m.get("class"), "order": m.get("order"), "records": []}
    if len(reigns) > 1:
        r["notes"].append(f"the name is used in more than one kingdom: {', '.join(reigns)}. Look it up again as 'plant: {name}' or 'animal: {name}'")
        r["matched"] = r["group"] = None
        return r
    if m.get("matchType") == "FUZZY":
        r["notes"].append(f"spelling: the list says “{clean}”, read as {m.get('canonicalName')}")
    if m.get("matchType") in (None, "NONE", "HIGHERRANK") and len(clean.split()) > 1:
        twins = list(dict.fromkeys(x["scientificName"] for x in m.get("alternatives", []) if x.get("canonicalName") == clean and x.get("rank") in ("SPECIES", "SUBSPECIES")))
        r["notes"].append(f"several species share this name: {'; '.join(twins)}. Look it up again with its author" if len(twins) > 1 else "no species with this name in GBIF")
    genus = len(clean.replace("×", "").split()) < 2
    if genus or (m.get("matchType") in ("HIGHERRANK",) and m.get("rank") == "GENUS"):
        g = clean.split()[0] if genus else m["canonicalName"]
        r["genus_only"] = g
        if m.get("rank") not in ("GENUS", None):
            r["notes"].append(f"{g} is a {m['rank'].lower()}, not a species")
        for t in [] if r["group"] == "animal" else get("species", {"datasetKey": SOURCES["KEW"][0], "name": g, "limit": 20}).get("results", []):
            if t.get("rank") == "GENUS" and t.get("taxonomicStatus") == "ACCEPTED":
                d = [x for x in get(f"species/{t['key']}/distributions", {"limit": 500}).get("results", [])]
                col = [x for x in d if x.get("locationId") == "TDWG:CLM"]
                r["genus_in_colombia"] = "not checked" if not d else "none native" if not any(not x.get("establishmentMeans") for x in col) else "has native species"
                r["records"].append({"source": "KEW", "as": t["scientificName"], "status": "ACCEPTED", "url": f"https://www.gbif.org/species/{t['key']}",
                                     "says": {"genus in Colombia": r["genus_in_colombia"], "native to": t.get("remarks") or "not given"}})
        for t in get("species", {"datasetKey": SOURCES["RES0067"][0], "name": g, "limit": 20}).get("results", []):
            if t.get("remarks"):                      # the other genera there are only the parents of a species
                r["records"].append({"source": "RES0067", "as": t["scientificName"], "status": "ACCEPTED", "url": f"https://www.gbif.org/species/{t['key']}", "says": {"taxonRemarks": t["remarks"]}})
        return r
    if m.get("matchType") in (None, "NONE", "HIGHERRANK"):
        r["matched"] = None
        return r                                      # not a plant that GBIF knows: nothing to compare
    # every name of the same plant: a list may keep it under an old one
    base = m.get("canonicalName") or clean
    animal = r["group"] == "animal"
    whole = animal and m.get("rank") == "SUBSPECIES"      # a dog isn't a wolf: the lists treat them apart
    if m.get("rank") not in ("SPECIES", None) and m.get("species") and not whole:
        r["notes"].append(f"{m['rank'].lower()} {base}: checked as the species {m['species']}")
        base = m["species"]
    # name -> authors that make it this plant. The accepted names of GBIF are ours by their key
    names, ours = {base: authors(m.get("scientificName", "").replace(base, ""))}, {m.get("acceptedUsageKey"), m.get("usageKey"), None if whole else m.get("speciesKey")} - {None}
    if m.get("species") and not whole:
        names.setdefault(m["species"], set())
    kew = lambda x: get("species", {"datasetKey": SOURCES["KEW"][0], "name": x, "limit": 20}).get("results", [])
    found = [] if animal else [t for n in list(names) for t in kew(n) if t.get("taxonomicStatus") != "MISAPPLIED" and t.get("rank") == "SPECIES"]
    hit = next((t for t in found if t.get("nubKey") in ours), None) or next((t for t in found if t.get("taxonomicStatus") == "ACCEPTED"), found[0] if found else None)
    if hit:
        acc = get(f"species/{hit['acceptedKey']}") if hit.get("acceptedKey") else hit
        r["accepted"], r["accepted_by"] = acc.get("scientificName"), "KEW"
        r["synonym"] = acc.get("canonicalName") != base
        names[acc["canonicalName"]] = authors(acc.get("authorship"))
        ours.add(acc.get("nubKey"))
        for s in get(f"species/{acc['key']}/synonyms", {"limit": 300}).get("results", []):
            if s.get("rank") == "SPECIES" and s.get("canonicalName"):
                names.setdefault(s["canonicalName"], set()).update(authors(s.get("authorship")))
    elif animal:
        acc = get(f"species/{m.get('acceptedUsageKey') or m['usageKey']}")
        r["accepted"], r["accepted_by"], r["synonym"] = acc.get("scientificName"), "GBIF", acc.get("canonicalName") != base
        names[acc["canonicalName"]] = names.get(acc["canonicalName"], set()) | authors(acc.get("authorship"))
        for s in get(f"species/{acc['key']}/synonyms", {"limit": 300}).get("results", []):
            if s.get("rank") == acc.get("rank") and s.get("canonicalName") or whole and s.get("rank") == "SPECIES":
                names.setdefault(s["canonicalName"], set()).update(authors(s.get("authorship")))
                ours.add(s["key"])
    else:
        r["accepted"] = m.get("species") and next((t.get("scientificName") for t in [get(f"species/{m['speciesKey']}")] if t), None) if m.get("speciesKey") else m.get("scientificName")
        r["accepted_by"] = "GBIF"
    seen, queue = set(), list(names)[:80]
    if len(names) > 80:
        r["notes"].append(f"{len(names)} synonyms; the first 80 were searched")
    for n in queue:
        for t in get("species", {"name": n, "limit": 100, "datasetKey": [d for k, (d, _) in SOURCES.items() if k != "IUCN" and applies(k, r)]}).get("results", []):
            k = BY_DATASET.get(t.get("datasetKey"))
            if not k or t["key"] in seen or t.get("taxonomicStatus") == "MISAPPLIED" or t.get("rank") in ("GENUS", "FAMILY"):
                continue
            a = authors(t.get("authorship"))
            same = t.get("nubKey") in ours or not a or not names[n] or a & names[n]
            if not same:                              # another plant that was given the same name
                if k != "KEW":
                    r["notes"].append(f"{k} has another species with the name {t['scientificName']}: left out")
                seen.add(t["key"])
                continue
            seen.add(t["key"])
            if k == "KEW" and t.get("taxonomicStatus") != "ACCEPTED":
                continue                              # a synonym has no distribution there: the accepted name has it
            if k == "RES0067" and not t.get("remarks"):
                continue
            says = wording(k, get(f"species/{t['key']}/verbatim"))
            old = t.get("taxonomicStatus", "") not in ("ACCEPTED", "DOUBTFUL", "")
            if old and not says and t.get("acceptedKey") and t["acceptedKey"] not in seen:
                x = get(f"species/{t['acceptedKey']}")      # the list keeps the data under the name it accepts
                if x.get("canonicalName") and "sedis" not in x["canonicalName"]:
                    seen.add(x["key"])
                    names.setdefault(x["canonicalName"], authors(x.get("authorship")))
                    t, says = x, wording(k, get(f"species/{x['key']}/verbatim"))
            r["records"].append({"source": k, "as": t["scientificName"], "status": t.get("taxonomicStatus"), "url": f"https://www.gbif.org/species/{t['key']}", "says": says})
    full = {x["source"] for x in r["records"] if x["says"]}      # an old name without data adds nothing if the same list has the data elsewhere
    r["records"] = [x for x in r["records"] if x["says"] or x["source"] not in full]
    red = next((x for x in (get(f"species/{k}/iucnRedListCategory") for k in dict.fromkeys([m.get("acceptedUsageKey"), m.get("usageKey")]) if k) if x.get("usageKey") and x.get("code") not in (None, "NE")), None)
    if red:
        r["records"].append({"source": "IUCN", "as": red["scientificName"], "status": red.get("taxonomicStatus"), "url": f"https://www.gbif.org/species/{red['usageKey']}", "says": {"category": f"{red['code']} ({red['category']})"}})
    if animal:
        if place:
            r["seen"], r["occurrences"] = sightings(m.get("acceptedUsageKey") or m["usageKey"], place)
        if origin(r) == "unresolved":
            r["notes"].append("no Colombian list says whether it is native: read a source by hand")
    elif {x["source"] for x in r["records"]} <= {"KEW", "GISD", "IUCN", "RES0126"} and origin(r) == "introduced":
        r["notes"].append("no Colombian list has it: the origin rests only on the native range that Kew gives, and none of them assessed whether it invades")
    r["notes"] = list(dict.fromkeys(r["notes"]))
    r["records"].sort(key=lambda x: (list(SOURCES).index(x["source"]), x["as"]))
    r["names_searched"] = queue
    return r


def applies(k, r):
    """Does this list deal with this kind of species? If not, its silence says nothing"""
    g = r.get("group")
    return g != "animal" if k in PLANTS else g == "animal" and ONLY[k](r) if k in ONLY else True


WILD = ["HUMAN_OBSERVATION", "MACHINE_OBSERVATION", "OBSERVATION", "PRESERVED_SPECIMEN", "MATERIAL_SAMPLE", "MATERIAL_CITATION", "OCCURRENCE"]      # neither fossils nor animals in captivity


def gadm(dep):
    """GBIF's codes of the department. Bogotá goes with Cundinamarca, as in the Catálogo"""
    out = []
    for q in [dep] + (["Bogotá"] if plain(dep) == "cundinamarca" else []):
        got = [x["id"] for x in get("geocode/gadm/search", {"gadmGid": "COL", "q": q, "limit": 20}).get("results", []) if re.fullmatch(r"COL\.\d+_\d+", x["id"]) and plain(x["name"]).startswith(plain(q))]
        out.append(got[:1])
    return {"department": sum(out, []), "city": out[1] if len(out) > 1 else []}


def sightings(key, place):
    """('near' | 'department' | 'none' | 'not checked', details). The counts grow every day, so only the word is compared between runs"""
    e, g = place["elevation"], place["gadm"]
    if not g["department"]:
        return "not checked", {}
    q = lambda **k: {"taxonKey": key, "occurrenceStatus": "PRESENT", "basisOfRecord": WILD} | k
    count = lambda **k: get("occurrence/search", q(**k) | {"limit": 0}).get("count", 0)
    dep = count(gadmGid=g["department"])
    near = count(gadmGid=g["department"], elevation=f"{e - 300},{e + 300}") if dep else 0
    city = count(gadmGid=g["city"]) if dep and g["city"] and 2300 <= e <= 2900 else 0      # few records give the elevation, and the city is at 2600 m
    url = "https://www.gbif.org/occurrence/search?" + urllib.parse.urlencode({"taxon_key": key, "gadm_gid": g["department"]}, doseq=True)
    return "near" if near or city else "department" if dep else "none", {"department": dep, "near": max(near, city), "url": url}


# ---------- comparing ----------

def votes(r):
    """{source: native | introduced} as far as each record states it. Silence isn't a vote"""
    out = {}
    for x in r["records"]:
        k, s = x["source"], x["says"]
        e = plain(s.get("establishmentMeans", ""))
        v = None
        if k == "KEW" and "Colombia" in s:
            c = s["Colombia"].lower()
            v = "native" if c.startswith("native") else "introduced" if c.startswith("introduced") else None
        elif k in ("CATALOGO", "HUMEDALES", "JBB", "GRIIS"):
            v = "native" if re.search(r"\bnativ[ae]?\b|endemi", e) else "introduced" if re.search(r"cultivad|naturaliz|adventici|introdu|alien|exotic", e) else None
        elif k == "PLAN":
            v = "native" if "trasplantad" in e else "introduced" if "introducid" in e else None      # 'Trasplantada' is a Colombian species moved out of its range
        elif k == "HUMBOLDT":
            o = plain(s.get("Origen", ""))
            v = "native" if "nativ" in o else "introduced" if "exotic" in o else None
        elif k == "RES0067" and s:
            v = "introduced"
        elif k == "ACO":
            z = plain(s.get("Estado de cada taxón", "")) + " " + e
            v = "introduced" if re.search(r"exotic|introducid", z) else "native" if re.search(r"resident|endemic|migrator|migrant", z) else None      # not 'Errática' nor 'Hipotética'
        elif k in ("MAMIFEROS", "PECES", "ODONATA"):
            v = "native"      # they leave out the introduced ones: no Mus, Rattus, Cyprinus, Oncorhynchus (checked 2026-12-29)
        if v:
            out.setdefault(k, v)
    return out


def origin(r):
    if r.get("genus_only"):
        return "introduced" if r.get("genus_in_colombia") == "none native" else "unresolved"
    v = set(votes(r).values())
    if len(v) > 1:
        return "disputed"
    if v:
        return v.pop()
    # Kew knows where it is native and doesn't have it in Colombia at all, not even as introduced
    k = next((x["says"] for x in r["records"] if x["source"] == "KEW" and x["says"].get("Colombia") == "not listed"), None)
    return "introduced" if k else "unresolved"


def signals(r):
    """{source: declared | listed | potential | elsewhere | not invasive}"""
    out = {}
    for x in r["records"]:
        k, s = x["source"], x["says"]
        if k == "RES0067":
            out[k] = "declared"
        elif k == "GRIIS" and s.get("isInvasive"):
            out[k] = "listed" if plain(s["isInvasive"]).startswith("invasive") else "not invasive"
        elif k == "PLAN" and s.get("degreeOfEstablishment"):
            d = plain(s["degreeOfEstablishment"])
            out[k] = "potential" if "potencial" in d else "listed" if "invasora" in d else "not invasive"
        elif k == "HUMBOLDT" and s.get("Potencial de establecimiento e invasión Lista Flora Exótica"):
            out[k] = "potential"
        elif k == "JBB":
            t = plain(s.get("taxonRemarks", ""))
            out[k] = "potential" if "evaluado en el pais" in t or "colonizador agresivo" in t else "elsewhere" if "otras regiones" in t else None
        elif k == "HUMEDALES" and s.get("Reporte de invasión"):
            t = plain(s["Reporte de invasión"])
            out[k] = "potential" if "potencial" in t else "listed" if "invasora" in t else "potential"
        elif k == "GISD":
            out[k] = "elsewhere"
        elif k == "ACO" and s.get("isInvasive"):
            out[k] = "listed"
        elif k == "FAUNAINV":
            out[k] = "potential"      # its title says 'invasora' and its description 'con potencial invasor'
    return {k: v for k, v in out.items() if v}


def invasive(r):
    if r.get("genus_only"):
        return "declared" if any(x["source"] == "RES0067" for x in r["records"]) else "unresolved"
    if not r["records"]:
        return "unresolved"
    s = set(signals(r).values())
    if "declared" in s:
        return "declared"
    if "listed" in s:
        return "split" if "not invasive" in s else "listed"
    return next((x for x in ("potential", "elsewhere") if x in s), "none")


def threatened(r, es=False):
    """The national and the world category, never merged"""
    if r.get("genus_only") or not r.get("accepted"):
        return CODES["unresolved"][es]
    says = {x["source"]: x["says"] for x in r["records"]}
    n, w = says.get("RES0126", {}).get("threatStatus"), says.get("IUCN", {}).get("category", "").split(" ")[0]
    return (f"{n} {'nacional (Res. 0126 de 2024)' if es else 'national (Res. 0126 of 2024)'}" if n else "no figura en la lista nacional" if es else "not on the national list") + "; " + \
        (f"{w} {'UICN' if es else 'IUCN'}" if w else "sin evaluar por la UICN" if es else "not assessed by IUCN")


def area(r, dep, elev):
    """Is a native species recorded in the place? For plants the Catálogo says so, by department and elevation; for animals, the records in GBIF"""
    o = origin(r)
    if o != "native":
        return "not native" if o == "introduced" else "unresolved", ""
    if r.get("group") == "animal":
        n = r.get("occurrences") or {}
        return {"near": "recorded", "none": "outside"}.get(r.get("seen"), "unresolved"), f"GBIF records in {dep}: {n['department']}, near {elev} m: {n['near']}" if n else "records not checked"
    c = next((x["says"] for x in r["records"] if x["source"] == "CATALOGO" and x["says"].get("locality")), None)
    if not c or not dep:
        return "unresolved", "the Catálogo gives no departments"
    here = plain(dep) in plain(c["locality"]) or (plain(dep) == "cundinamarca" and "bogota" in plain(c["locality"]))
    z = re.findall(r"\d+", c.get("Rango de distribución altitudinal", ""))
    fits = None if len(z) < 2 or elev is None else int(z[0]) <= elev <= int(z[1])
    why = f"{dep}: {'yes' if here else 'no'}; " + (f"{z[0]}-{z[1]} m {'includes' if fits else 'does not include'} {elev} m" if fits is not None else "elevation not given")
    return ("outside" if not here or fits is False else "recorded" if fits else "unresolved"), why


def copies(folder):
    return sorted((Path(folder) / "species").glob("????-??-??.json")) if (Path(folder) / "species").is_dir() else []


def latest(folder):
    """{name as listed: (record, file, whole copy)}, taking each name from its newest copy"""
    out = {}
    for f in copies(folder):
        d = json.loads(f.read_text("utf-8"))
        for n, r in d["names"].items():
            out[n] = (r, f"species/{f.name}", d)
    return out


def core(r):
    return json.dumps([r.get("accepted"), r["records"], r.get("genus_in_colombia"), r.get("seen")], sort_keys=True, ensure_ascii=False)


def say(x, es=False):
    own = x["source"] == "KEW" and es
    return "; ".join(f"{KEY_ES.get(k, k) if own else k}: {WORD_ES.get(v, v) if own else v}" for k, v in x["says"].items()) or ("el nombre está, sin más datos" if es else "the name is there, without status")


def show(r, dep, elev):
    print(f"\n## {r['name']}  ->  {r.get('accepted') or r.get('matched') or 'NOT FOUND'}" + (" (the list uses another name)" if r.get("synonym") else ""))
    w = area(r, dep, elev)
    print(f"GROUP {r.get('group') or '?'} | ORIGIN {origin(r)} | AREA {w[0]}{f' ({w[1]})' if w[1] else ''} | INVASIVE {invasive(r)} | THREATENED {threatened(r)}")
    for x in r["records"]:
        print(f"- {x['source']} [{x['as']}]: {say(x)[:420]}\n    {x['url']}")
    if not r.get("genus_only"):
        print("- nothing in: " + (", ".join(k for k in SOURCES if applies(k, r) and k not in {x["source"] for x in r["records"]}) or "none missing"))
    for n in r["notes"]:
        print(f"  NOTE {n}")


def lookup(a):
    folder = Path(a.folder).resolve()
    if not folder.is_dir():
        sys.exit(f"Not a folder: {folder}")
    old = latest(folder)
    names = list(a.name or [])
    if a.list:
        names += [l.strip(" -*•\t\r") for l in Path(a.list).read_text("utf-8-sig").splitlines()]
    if a.recheck:
        names += list(old)
    asked = [prefix(" ".join(n.split())) for n in names if n.strip() and not n.startswith("#")]
    forced = {n: g for g, n in asked if g} | {n: r["forced"] for n, (r, *_) in old.items() if r.get("forced") and not any(m == n and g for g, m in asked)}
    names = list(dict.fromkeys(n for _, n in asked))
    if not names:
        sys.exit("no names to look up")
    if old and not a.department_given:                # the place of the last run holds
        p = next(reversed(old.values()))[2]["place"]
        a.department, a.elevation = p["department"], p["elevation"]
    place = {"department": a.department, "elevation": a.elevation}
    # a long list that was cut goes on from here: what was saved today isn't asked again
    today = {} if a.recheck else {n: old[n][0] for n in names if n in old and old[n][1] == f"species/{a.today}.json" and "group" in old[n][0] and old[n][2]["place"] == place and old[n][0].get("forced") == forced.get(n)}
    got, new, todo, f = dict(today), {}, [n for n in names if n not in today], folder / "species" / f"{a.today}.json"
    try:
        with ThreadPoolExecutor(6) as p:
            if todo:
                meta, where = dict(p.map(lambda k: (k, describe(k)), SOURCES)), place | {"gadm": gadm(a.department)}
            for i in range(0, len(todo), 25):
                part = dict(zip(todo[i:i + 25], p.map(lambda n: ask(n, forced.get(n), where), todo[i:i + 25])))
                for n in part:
                    if forced.get(n):
                        part[n]["forced"] = forced[n]
                got |= part
                fresh = {n: r for n, r in part.items() if n not in old or "group" not in old[n][0] or core(old[n][0]) != core(r)}
                if fresh:
                    new |= fresh
                    f.parent.mkdir(exist_ok=True)
                    was = json.loads(f.read_text("utf-8"))["names"] if f.exists() else {}
                    f.write_text(json.dumps({"retrieved": str(a.today), "from": "GBIF API, original records (verbatim)", "place": place, "sources": meta, "names": was | fresh}, ensure_ascii=False, indent=1), "utf-8")
                if len(todo) > 25:
                    print(f"{min(i + 25, len(todo))} of {len(todo)} looked up", file=sys.stderr, flush=True)
    except Offline as e:
        q = lambda n: urllib.parse.quote(tidy(n)[0])
        left = [n for n in names if n not in got]
        print(f"NO ACCESS to GBIF from here ({e}). " + (f"{len(got)} names were saved; run the same command again for the other {len(left)}." if got else "Nothing was saved.") + " Follow 'Without access to GBIF' in references/sources.md. Pages to open:")
        for n in left:
            print(f"- {n}: https://www.gbif.org/species/search?q={q(n)} ; https://powo.science.kew.org/results?q={q(n)}")
        return 2
    for n in names:
        show(got[n], a.department, a.elevation)
    print()
    for n in names:
        if n in old and n in new:
            print(f"CHANGED since {old[n][1]}: {n}: " + ("; ".join(diff(old[n][0], got[n])) or "only the group and the format of the copy"))
    if today:
        print(f"ALREADY SAVED today, not asked again: {len(today)}")
    if len(new) + len(today) < len(names):
        print(f"NO CHANGE: {len(names) - len(new) - len(today)} of {len(names)} names say the same as the last copy")
    if new:
        print(f"SAVED species/{f.name}")
    c = lambda fn, ks: ", ".join(f"{sum(fn(r) == k for r in got.values())} {k}" for k in ks if any(fn(r) == k for r in got.values()))
    print(f"\n{len(names)} names | origin: {c(origin, ('native', 'introduced', 'disputed', 'unresolved'))} | invasive: {c(invasive, ('declared', 'listed', 'split', 'potential', 'elsewhere', 'none', 'unresolved'))}")
    same = {}
    for n, r in got.items():
        same.setdefault(r.get("accepted") or n, []).append(n)
    for k, v in same.items():
        if len(v) > 1:
            print(f"SAME SPECIES under several names: {k}: {'; '.join(v)}. One row, counted once")
    return 0


def describe(k):
    d = get(f"dataset/{SOURCES[k][0]}")
    return {"title": d.get("title"), "citation": (d.get("citation") or {}).get("text"), "doi": d.get("doi"), "published": (d.get("pubDate") or "")[:10], "scope": SOURCES[k][1]}


def diff(a, b):
    f = lambda r: {(x["source"], x["as"]): say(x) for x in r["records"]}
    x, y = f(a), f(b)
    return ([f"accepted name {a.get('accepted')} -> {b.get('accepted')}"] if a.get("accepted") != b.get("accepted") else []) + \
        ([f"records in the area {a.get('seen')} -> {b.get('seen')}"] if a.get("seen") and a.get("seen") != b.get("seen") else []) + [f"{k[0]} no longer has {k[1]}" for k in x if k not in y] + [f"{k[0]} new: {y[k]}" for k in y if k not in x] + [f"{k[0]}: “{x[k]}” -> “{y[k]}”" for k in x if k in y and x[k] != y[k]]


def common(a):
    for n in a.names:
        got = {}
        try:
            for t in [t for k in (6, 1) for t in get("species/search", {"q": n, "qField": "VERNACULAR", "limit": 40, "highertaxonKey": k, "datasetKey": "d7dddbf4-2cf0-4f39-9b2a-bb099caae36c"}).get("results", [])]:
                v = [x["vernacularName"] for x in t.get("vernacularNames", []) if plain(n) in plain(x["vernacularName"])]
                got.setdefault(f"{t.get('canonicalName')} [{GROUPS.get(t.get('kingdom'), 'other')}]", v[:3])
        except Offline as e:
            print(f"NO ACCESS to GBIF ({e}). Search the common name with the word Bogotá on the web")
            return 2
        print(f"\n{n}: {len(got)} candidates" + ("" if got else ". Search the web for the name used in Bogotá"))
        for k, v in got.items():
            print(f"- {k}" + (f" ({', '.join(v)})" if v else ""))
    print("\nA common name isn't an identification. Settle it with a document, a label or a photo; if not, it stays unresolved")
    return 0


# ---------- folder ----------

def manifest(work):
    f = Path(work) / "manifest.json"
    if not f.exists():
        sys.exit("run prepare first (no manifest in --work)")
    return json.loads(f.read_text("utf-8"))


def evidence(folder, m):
    made = guide_files.made(folder)
    return [s for s in m["sources"] if s["path"].lower() not in OWN and s["path"] not in made and not re.fullmatch(r"species/\d{4}-\d\d-\d\d\.json", s["path"])]


def media(folder, m):
    return {x: h8((folder / x).read_bytes()) if (folder / x).is_file() else "--------" for x, k in m["skipped"] if k == "media"}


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


PAIR = re.compile(r"(?<![\w.])([A-ZÁÉÍÓÚ][a-záéíóúë]{2,}|[A-Z]{3,})[ \t]+(?:[xX×][ \t]+)?([a-zë-]{4,}|[A-Z-]{4,})(?![\w])")
LIVING = re.compile(r"\bfauna\b|\banimal(?:es|s)?\b|\baves?\b|\bbirds?\b|\bmam[ií]feros?\b|\banfibios?\b|\breptil(?:es)?\b|\bpe(?:z|ces)\b|\binsectos?\b|\babejas?\b|\babejorros?\b|\bmariposas?\b|\bcolibr[ií](?:es)?\b|polinizador|\btinguas?\b|\bespecies?\b|material vegetal|siembra|plantaci[oó]n|vivero|jardiner[ií]a|cobertura vegetal|ornamental|\bnativas?\b|\bmateras?\b|\bplants?\b|\bspecies\b", re.I)
WORDS = set("para como este esta estos estas ella ellos cada todo toda todos todas entre sobre desde hasta segun cuando donde seran sera debe deben artículo articulo parágrafo paragrafo clausula".split())


def names_in(text):
    """Pairs of words that look like the name of a species"""
    c = {}
    for x in PAIR.finditer(text):
        g, s = x[1].capitalize(), x[2].lower()
        if g.lower() not in WORDS and s not in WORDS and not s.endswith("-") and x[1].isupper() == x[2].isupper():
            c[f"{g} {s}"] = c.get(f"{g} {s}", 0) + 1
    return c


def everyday(texts):
    """(words written in lower case, words that follow one of them). 'Top left' is made of both; a Latin name isn't: its second word only follows a genus"""
    low, after = set(), {}
    for t in texts:
        w = re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*|[^\w\s]", t)
        low.update(x for x in w if x.islower())
        for a, b in zip(w, w[1:]):
            if a.islower() and len(a) > 1 and b.islower() and len(after.setdefault(b, set())) < 3:
                after[b].add(a)
    return low, after


def ordinary(name, low, after):
    g, s = name.lower().split()[:2]
    return g != s and g in low and bool(after.get(s, set()) - {g})      # 'apis mellifera' in lower case is still a species


def plan_state(folder):
    """(text of PLAN.md, its hash)"""
    p = plan_file(folder)
    b = p.read_bytes() if p else b""
    return b.decode("utf-8-sig", "replace"), h8(b) if p else "none"


def prepare(a):
    folder, work = Path(a.folder).resolve(), Path(a.work).resolve()
    if work == folder or folder in work.parents:
        sys.exit("--work must be outside the folder")
    chains.rename(folder)
    r = subprocess.run([sys.executable, str(HERE / "folder_tools.py"), "scan", str(folder), "--work", str(work)] + (["--ocr"] if a.ocr else []), capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    m = manifest(work)
    src, (doc, rec), pics = evidence(folder, m), load(folder), media(folder, m)
    fresh, (plan, state) = set(), plan_state(folder)
    if doc is not None and any(len(rr[0]) == 8 for rr in rows(doc).values()):
        print(f"OLD FORMAT: {REPORT} has no animals and doesn't say what belongs in PLAN.md. Follow 'From the old format' in step 7 of SKILL.md")
    if doc is None:
        print(f"MODE: first run ({REPORT} doesn't exist)")
    elif not rec:
        print(f"MODE: update, but {REPORT} has no record of what it covered. Compare it with every file below, and edit it in place")
    else:
        d = compare({s["path"]: s["sha"] for s in src} | pics, recorded(rec, "file") | recorded(rec, "media"))
        last = re.search(r"^date: (.+)$", rec, re.M)
        print(f"MODE: update (last run {last[1] if last else '?'}). Edit {REPORT} in place; don't rewrite it")
        if not any(d.values()):
            print("NOTHING NEW in the folder. The lists may have changed: run lookup --recheck")
        seen = recorded(rec, "plan").get("PLAN.md")
        if seen and seen != state:
            print("PLAN.md CHANGED since the last run: review the column 'In PLAN.md' of every row")
        fresh = set(d["new"] + d["changed"])
        for k in ("new", "changed", "removed"):
            for x in d[k]:
                print(f"{k.upper()}: {x}" + ("" if k == "new" else " (cited in " + (", ".join(i for i, rr in rows(doc).items() if f"`{x}`" in " ".join(rr[0])) or "none") + ")"))
        for x, y in d["moved"]:
            print(f"MOVED: {x} -> {y}")
        was = recorded(rec, "row")
        hand = [i for i, rr in rows(doc).items() if i in was and was[i] != h8("|".join(rr[0]) + card(doc, i))]
        if hand:
            print("EDITED BY HAND since the last run (keep it): " + ", ".join(hand))
    have = latest(folder)
    known = {plain(tidy(n)[0]) for n in have} | {plain(" ".join(x.split()[:2])) for r, *_ in have.values() for x in r.get("names_searched", [])}
    texts = {s["path"]: (Path(work) / "text" / f"{s['id']}.txt") for s in src}
    texts = {p: f.read_text("utf-8") if f.exists() else "" for p, f in texts.items()}
    cand = {}
    for p, t in texts.items():
        for n in names_in(t):
            cand.setdefault(n, []).append(p)
    for n in names_in(plan):
        cand.setdefault(n, []).append("PLAN.md")
    low, after = everyday([*texts.values(), plan])
    cand = {n: ps for n, ps in cand.items() if not ordinary(n, low, after)}
    ok, note = {}, ""
    try:
        def test(n):
            x = match(n)
            if x.get("matchType") == "HIGHERRANK":      # two authors gave this name to different species
                return n, any(y.get("canonicalName") == n and y.get("rank") == "SPECIES" for y in x.get("alternatives", []))
            return n, sure(x) and x.get("rank") in ("SPECIES", "SUBSPECIES", "VARIETY") and x.get("confidence", 0) >= (80 if x["matchType"] == "EXACT" else 90)

        def genus(g):
            x = match(g)
            return g, x.get("rank") == "GENUS" and (sure(x) or x.get("canonicalName") == g) or any(y.get("canonicalName") == g and y.get("rank") == "GENUS" for y in x.get("alternatives", []))
        many = sorted(cand, key=lambda n: ("PLAN.md" not in cand[n], -len(cand[n])))
        # one bad genus rules out the rest of its pairs without asking
        with ThreadPoolExecutor(12) as p:
            heads = list(dict.fromkeys(n.split()[0] for n in many))
            gen = dict(p.map(genus, heads[:2500]))
            pairs = [n for n in many if gen.get(n.split()[0])]
            ok = dict(p.map(test, pairs[:800]))
            if len(heads) > 2500 or len(pairs) > 800:
                note = f"NOT ALL CHECKED: {max(0, len(heads) - 2500)} possible genera and {max(0, len(pairs) - 800)} possible names were left out. Look for more species when you read the files"
            # 'Canis lupus familiaris' isn't 'Canis lupus'
            tri = {}
            for q, s in [*texts.items(), ("PLAN.md", plan)]:
                for x in re.finditer(r"\b([A-Z][a-z]{2,} [a-z-]{4,}) ([a-z-]{4,})\b", s):
                    if ok.get(x[1]) and x[2] not in WORDS:
                        tri.setdefault(x[0], set()).add(q)
            sub = lambda n: (n, (lambda x: x.get("matchType") == "EXACT" and x.get("rank") == "SUBSPECIES" and x.get("canonicalName") == n)(match(n)))
            for n, yes in p.map(sub, sorted(tri)[:200]):
                if yes:
                    ok[n], cand[n] = True, sorted(tri[n])
    except Offline as e:
        note = f"NO ACCESS to GBIF ({e}): these pairs of words weren't confirmed as species"
        ok = {n: True for n in cand}
    found = {}
    for n, ps in cand.items():
        if ok.get(n):
            for p in ps:
                found.setdefault(p, []).append(n)
    print(f"\nFILES ({len(src)}). Names are found by their form: read whole the files with plants or animals, because genus-only, abbreviated and common names aren't detected\n{note}".rstrip())
    quiet = []
    for s in src:
        p, n = s["path"], len(LIVING.findall(texts[s["path"]]))
        if not found.get(p) and n < 2 and s["status"] == "ok":
            quiet.append(p)
            continue
        print(f"- {'* ' if p in fresh else ''}{p}  -> text/{s['id']}.txt" + (f" [{s['status']}]" if s["status"] != "ok" else "") + (f"  ({n} words about plants or animals)" if n else ""))
        if found.get(p):
            print("    names: " + "; ".join(sorted(found[p])))
    if quiet:
        print("- no plants or animals: " + "; ".join(quiet))
    if state == "none":
        print("\nNO PLAN.md: write 'no PLAN.md' in that column, and a card for every species")
    else:
        print("\nNAMED IN PLAN.md: " + ("; ".join(sorted(found.get("PLAN.md", []))) or "no scientific names") + ". Read the plan whole: it also names species by their common name, and covers others by group, focus or place")
    if have:
        left = sorted({n for ns in found.values() for n in ns if plain(n) not in known})
        print("\nIN THE FILES BUT NEVER LOOKED UP: " + ("; ".join(left) or "none"))
        d = min(f.stem for f in copies(folder))
        print(f"COPIES: {len(have)} names, " + ", ".join(f"species/{f.name}" for f in copies(folder)))
    if not note.startswith("NO ACCESS"):              # without GBIF these are pairs of words, not names
        (work / "names.json").write_text(json.dumps({n: cand[n] for n in sorted(cand) if ok.get(n)}, ensure_ascii=False), "utf-8")
    if pics:
        print("\nMEDIA (labels and photos may name species): " + "; ".join(pics))
    return 0


# ---------- SPECIES.md ----------

def ordered(folder, doc):
    """[(ID, names in the list, record, file, copy)], one per species, keeping the IDs already given"""
    have, group = latest(folder), {}
    for n, (r, f, d) in have.items():
        group.setdefault(r.get("accepted") or n, []).append((n, r, f, d))
    ids = {}
    for i, rr in (rows(doc) if doc else {}).items():
        for n in group:
            if any(plain(x[0]) in [plain(y) for y in re.split(r"\s*;\s*", rr[0][1].replace("*", ""))] for x in group[n]):
                ids.setdefault(n, i)
    top = max([int(i[2:]) for i in (rows(doc) if doc else {})] + [0])
    out = []
    parked = section(doc or "", 4)
    for n, g in group.items():
        if n not in ids and any(x[0] in parked for x in g):
            print(f"in section 4, so without a row: {'; '.join(x[0] for x in g)}", file=sys.stderr)
            continue
        if n not in ids:
            top += 1
            ids[n] = f"SP{top:02d}"
        out.append((ids[n], [x[0] for x in g], *g[-1][1:]))
    one = {}                                          # a misspelling that no list knows can share the row of the good name
    for x in out:
        y = one.get(x[0])
        one[x[0]] = x if not y else (x[0], y[1] + x[1], *(x if x[2].get("accepted") else y)[2:])
    return sorted(one.values(), key=lambda x: int(x[0][2:]))


def source_row(x, r, L):
    esc = lambda s: str(s).replace("|", "\\|")
    return f"| {x['source']} | {esc(say(x, L))}" + (f" ({'como' if L else 'as'} *{esc(x['as'])}*)" if r.get("synonym") and plain(x["as"]) != plain(r["accepted"]) else "") + f" | [{'registro' if L else 'record'}]({x['url']}) |"


def missing(r, L):
    miss = [k for k in SOURCES if applies(k, r) and k not in {x["source"] for x in r["records"]}]
    return f"{'Sin registro en' if L else 'Not in'}: {', '.join(miss)}." if miss and not r.get("genus_only") else ""


def renew(k, r, L):
    """A card that was already written, with what the sources say now. Nothing else in it changes"""
    out, last = k.rstrip().splitlines(), None
    for x in r["records"]:
        new = source_row(x, r, L)
        at = next((n for n, l in enumerate(out) if f"({x['url']})" in l and l.startswith("|")), None)
        if at is None:
            last = max((n for n, l in enumerate(out) if l.startswith("|")), default=len(out) - 1)
            out.insert(last + 1, new)
        elif plain(say(x, L)) not in plain(out[at]):
            out[at] = new
    m = missing(r, L)
    at = next((n for n, l in enumerate(out) if re.match(r"(?:Sin registro en|Not in): ", l)), None)
    if at is not None:
        out[at] = m
    elif m:
        out += ["", m]
    return "\n".join(out)


def tables(a):
    folder = Path(a.folder).resolve()
    L, doc = a.lang == "es", load(folder)[0]
    esc = lambda s: str(s).replace("|", "\\|")
    got = ordered(folder, doc)
    if not got:
        sys.exit("no copies in species/: run lookup first")
    plan, state = plan_state(folder)
    aside = {plain(prefix(l.strip(" -*•\t\r"))[1]) for l in Path(a.outside).read_text("utf-8-sig").splitlines()} - {""} if a.outside else set()
    was, h, made = {i: cells(rr[0]) for i, rr in (rows(doc) if doc else {}).items()}, HEAD[a.lang], []
    line = lambda t: "|" + "---|" * (t.count("|") - 1)
    for i, ns, r, f, d in got:
        o, k = was.get(i), card(doc, i) if doc else ""
        w = lambda c: CODES[c][L]
        new = {"id": i, "names": "; ".join(ns), "accepted": "*" + r["accepted"] + "*" if r.get("accepted") else "—", "group": (GROUP_ES if L else {}).get(r.get("group"), r.get("group") or CODES["unresolved"][L]),
               "where": f"[FALTA: {'archivo' if L else 'file'}]", "origin": w(origin(r)), "area": w(area(r, **d2(d))[0]), "invasive": w(invasive(r)), "threat": threatened(r, L), "copy": f"`{f}`"}
        at = named_in(plan, latin(ns, r))
        say_at = f"{'sí: nombrada' if L else 'yes: named'}, " + (("encabezado" if L else "header") if at[:1] == ["0"] else f"{'sección' if L else 'section'} {at[0]}") if at else ""
        new["plan"] = ("sin PLAN.md" if L else "no PLAN.md") if state == "none" else say_at or ("**FUERA DEL PLAN**" if L else "**NOT IN PLAN**") if at or {plain(n) for n in ns} & aside else f"[FALTA: {'¿lo cubre el plan? motivo y sección' if L else 'does the plan cover it? reason and section'}]"
        if o:                                         # what was written stays, unless the copies say something else and nobody explained it
            keep = [c for c in ("where", "accepted") if o[c]] + [c for c in ("origin", "area", "invasive") if o[c] and (JUDGED.search(k) or code_of(o[c]) == code_of(new[c]))]
            if plan_code(o["plan"]) in ("yes", "named", "out") and state != "none" and not (at and plan_code(o["plan"]) == "out"):
                keep.append("plan")
            if o["threat"] and JUDGED.search(k):
                keep.append("threat")
            new |= {c: o[c] for c in keep}
            new["names"] = "; ".join({plain(n): n for n in ns + split(o["names"])}[k] for k in dict.fromkeys(plain(n) for n in split(o["names"]) + ns))
        made.append((new, r, d, k))
    done = {n["id"] for n, *_ in made}
    for i, o in was.items():                          # read by hand, or removed: no copy, and they stay
        if i not in done:
            made.append((o | {c: o[c] or "[FALTA]" for c in ("group", "plan", "threat")}, None, None, card(doc, i)))
    made.sort(key=lambda x: (plan_code(x[0]["plan"]) == "out", int(x[0]["id"][2:])))
    print(f"{h[0]}\n{line(h[0])}")
    for n, *_ in made:
        print("| " + " | ".join(esc(n[c]) for c in COLS) + " |")
    used = [d for *_, d, _ in made if d]
    for n, r, d, k in made:
        if k:
            print("\n" + (renew(k, r, L) if r else k.rstrip()))
            continue
        if not r or plan_code(n["plan"]) == "out":
            continue
        print(f"\n### {n['id']} · {r.get('accepted') or split(n['names'])[0]}\n\n**{'Se puede decir' if L else 'Can be said'}:** [FALTA]\n**{'No se puede decir' if L else 'Cannot be said'}:** [FALTA]\n\n{h[1]}\n{line(h[1])}")
        for x in r["records"]:
            print(source_row(x, r, L))
        if missing(r, L):
            print(f"\n{missing(r, L)}")
        s = r.get("occurrences")
        if s:
            p = d["place"]
            print(f"\n{'Registros en GBIF' if L else 'Records in GBIF'}, {p['department']}: {s['department']}; {'cerca de' if L else 'near'} {p['elevation']} m: {s['near']} ([{'registros' if L else 'records'}]({s['url']}), {d['retrieved']}).")
        for x in r["notes"]:
            print(f"\n{'Nota' if L else 'Note'}: {spanish(x) if L else x}.")
    print(f"\n{h[2]}\n{line(h[2])}")
    d = max(used, key=lambda x: (x["retrieved"], len(x["sources"])))
    for k in SOURCES:
        s = d["sources"].get(k)
        if s and any(r and applies(k, r) for _, r, *_ in made):
            print(f"| {k} | {esc(re.sub(r' accessed via GBIF.org on [0-9-]+', '', s['citation'] or s['title']))} | {SCOPE_ES.get(s['scope'], s['scope']) if L else s['scope']} | {d['retrieved']} |")
    return 0


JUDGED = re.compile(r"\[(?:judgement|judgment|criterio): [^\]]{15,}\]", re.I)


def latin(names, r):
    """The scientific names of a row, to look for them in the plan"""
    two = lambda x: " ".join(tidy(x)[0].split()[:3 if r.get("rank") == "SUBSPECIES" else 2])
    if r.get("genus_only"):
        return [tidy(n)[0] for n in names if r["genus_only"].lower() in n.lower()]
    return list(dict.fromkeys(x for x in [two(n) for n in names if len(n.split()) > 1] + [two(r.get("accepted") or "")] if len(x.split()) > 1))


def d2(d):
    return {"dep": d["place"]["department"], "elev": d["place"]["elevation"]}


def latest_log(doc):
    x = re.search(r"^### .*?(?=^### |\Z)", section(doc, 7), re.M | re.S)
    return x[0] if x else ""


def check(a):
    folder = Path(a.folder).resolve()
    m = manifest(a.work)
    doc, rec = load(folder)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    src, have = evidence(folder, m), latest(folder)
    fail, look = [], []
    for n in range(1, 8):
        if not section(doc, n):
            fail.append(f"section {n} is missing")
    every = {s["path"] for s in m["sources"]} | {c for s in m["sources"] for c in s["copies"]} | {x for x, _ in m["skipped"]} | {f"species/{f.name}" for f in copies(folder)}
    by = {plain(n): v for n, v in have.items()}
    rs, listed = rows(doc), set()
    plan, state = plan_state(folder)
    if not rs:
        fail.append("section 2 has no species rows (| SP01 | ...)")
    for i, rr in rs.items():
        c, k = cells(rr[0]), card(doc, i)
        if len(rr) > 1:
            fail.append(f"{i} is repeated")
        if not c or len(rr[0]) == 8:
            fail.append(f"{i}: the row has {len(rr[0])} columns, not 11" + (". It is the old format: run lookup --recheck and tables" if c else ""))
            continue
        ns, pc = [plain(x) for x in split(c["names"])], plan_code(c["plan"])
        listed |= set(ns)
        if not k and pc != "out":
            fail.append(f"{i}: no card in section 3 (### {i} · ...). Only the species that aren't in PLAN.md go without one")
        if not pc:
            fail.append(f"{i}: '{c['plan']}' doesn't say whether it belongs in PLAN.md: 'yes: named, section 1', 'yes: <reason>, section 1' or 'NOT IN PLAN'")
        elif (pc == "none") != (state == "none"):
            fail.append(f"{i}: the column says '{c['plan']}', and PLAN.md {'does not exist' if state == 'none' else 'exists'}")
        elif pc == "yes" and (len(plain(c["plan"].split(":", 1)[-1])) < 12 or ":" not in c["plan"] or not re.search(r"(?i)secci[oó]n|section|encabezado|header|§", c["plan"])):
            fail.append(f"{i}: say why the plan covers it, and in which section")
        sci = latin(split(c["names"]), next((by[n][0] for n in ns if n in by), {}))
        if pc in ("named", "out") and state != "none":
            at = named_in(plan, sci)
            com = named_in(plan, [n for n in ns if n not in {plain(x) for x in sci}])
            if pc == "out" and at:
                fail.append(f"{i}: PLAN.md names it (section {', '.join(at)}), so it isn't outside the plan")
            elif pc == "out" and com:
                look.append(f"{i}: it is marked outside the plan, and PLAN.md uses one of its common names (section {', '.join(com)})")
            elif pc == "named" and not at and not com:
                fail.append(f"{i}: PLAN.md doesn't name it. If it covers it, write the reason instead of 'named'")
        if plain(c["group"]) not in {plain(x) for x in (*GROUP_ES, *GROUP_ES.values(), *CODES["unresolved"])}:
            fail.append(f"{i}: the group is plant, animal or other, not '{c['group']}'")
        for x in re.findall(r"`([^`]+)`", c["where"]):
            if x not in every and not (x == "PLAN.md" and state != "none") and not re.search(r"(?i)removed|retirad", c["where"]):
                fail.append(f"{i}: cites a file that isn't in the folder: {x}")
        if "FALTA" in c["where"] or not c["where"].strip(" —"):
            fail.append(f"{i}: it doesn't say where the species is listed")
        codes = [code_of(c["origin"]), code_of(c["area"]), code_of(c["invasive"])]
        for z, cell in zip(codes, (c["origin"], c["area"], c["invasive"])):
            if not z:
                fail.append(f"{i}: '{cell}' isn't one of the codes")
        hits = [by[n] for n in ns if n in by]
        links = re.findall(r"\((https?://[^)\s]+)\)", k)
        if not hits:
            if not links or not MARK.search(" ".join(rr[0]) + k):
                fail.append(f"{i}: no saved copy for {c['names']}. Run lookup, or give in a card the pages you read by hand and mark the row [POR CONFIRMAR]")
            continue
        r, f, d = next((h for h in reversed(hits) if h[0].get("accepted")), hits[-1])
        urls = {x["url"]: x for h in hits for x in h[0]["records"]}
        want = [origin(r), area(r, **d2(d))[0], invasive(r)]
        for z, w, name in zip(codes, want, ("origin", "area", "invasive")):
            if z and z != w and not JUDGED.search(k):
                fail.append(f"{i}: {name} says '{z}' and the copies give '{w}'. Correct it, or explain it in its card with [judgement: ...]")
        if not JUDGED.search(k) and not any(plain(c["threat"]).startswith(plain(threatened(r, z))) for z in (True, False)):
            fail.append(f"{i}: threatened says '{c['threat']}' and the copy gives '{threatened(r)}'")
        if r.get("group") and plain(c["group"]) not in (r["group"], GROUP_ES[r["group"]]):
            fail.append(f"{i}: the group is {r['group']}")
        if f"`{f}`" not in c["copy"]:
            fail.append(f"{i}: the newest copy is {f}")
        if not k:
            continue
        for u in links:
            if "gbif.org/species/" in u and u not in urls:
                fail.append(f"{i}: this record isn't in its copy: {u}")
        for u, x in urls.items():
            if u not in k:
                fail.append(f"{i}: the card leaves out what {x['source']} says ({u})")
        for l in k.splitlines():
            u = re.search(r"\((https://www\.gbif\.org/species/\d+)\)", l)
            if u and u[1] in urls:
                for key, v in urls[u[1]]["says"].items():
                    if key in ("establishmentMeans", "degreeOfEstablishment", "isInvasive", "Colombia", "Origen", "taxonRemarks", "genus in Colombia", "threatStatus", "category", "Estado de cada taxón") and not {plain(str(v)), plain(WORD_ES.get(v, str(v)))} & {w for w in (plain(str(v)), plain(WORD_ES.get(v, str(v)))) if w in plain(l)}:
                        fail.append(f"{i}: {urls[u[1]]['source']} says “{v}”, and the card doesn't have those words")
        said = re.search(r"\*\*(?:Can be said|Se puede decir):\*\*(.+)", k)
        if not said or "FALTA" in said[1]:
            fail.append(f"{i}: write what can be said")
        elif invasive(r) != "declared" and re.search(r"(?i)es (?:una )?(?:especie |planta )?(?:ex[oó]tica )?invasora|is (?:an? )?invasive", said[1]) and not re.search(r"(?i)seg[uú]n|according|la se[ñn]ala|lists? it|la clasific", said[1]):
            look.append(f"{i}: 'can be said' calls it invasive without saying who does")
    for n in have:
        if plain(n) not in listed and n not in section(doc, 4):
            fail.append(f"looked up but in no row: {n}")
    f = Path(a.work) / "names.json"
    known = {plain(tidy(x)[0]) for x in [*have, *(n for rr in rs.values() for n in split((cells(rr[0]) or {}).get("names") or ""))]} | {plain(" ".join(x.split()[:2])) for r, *_ in have.values() for x in [*r.get("names_searched", []), r.get("accepted") or ""]}
    left = {n: ps for n, ps in (json.loads(f.read_text("utf-8")) if f.exists() else {}).items() if plain(n) not in known and n not in section(doc, 4)}
    if left:
        look.append(f"{len(left)} names are in the files and not in {REPORT}. Look them up, or say in section 4 or 5 why not: " + "; ".join(f"{n} ({ps[0]})" for n, ps in left.items()))
    # figures of the prose against the table
    ok = {i: c for i, rr in rs.items() if (c := cells(rr[0]))}
    n = lambda col, code=code_of: {k: x for k in dict.fromkeys(code(c[col] or "") for c in ok.values()) if (x := sum(code(c[col] or "") == k for c in ok.values()))}
    tot, inside = len(rs), sum(plan_code(c["plan"]) in ("yes", "named") for c in ok.values())
    totals = {tot, inside, tot - inside} | set(n("group", plain).values()) | {sum(plain(c["group"]) == g and (plan_code(c["plan"]) == "out") == o for c in ok.values()) for g in n("group", plain) for o in (True, False)}
    for x in re.findall(r"\b(\d+)\s+(?:de|of)\s+(?:las |los |the )?(\d+)\b", section(doc, 1)):
        if int(x[1]) not in totals:
            look.append(f"section 1 says “{x[0]} of {x[1]}”, and there are {tot} species rows, {inside} in the plan and {tot - inside} outside")
    print(f"{tot} species | in PLAN.md {inside} | group {n('group', plain)} | origin {n('origin')} | area {n('area')} | invasive {n('invasive')}")
    log, new = section(doc, 7), latest_log(doc)
    if not re.search(r"^### ", log, re.M):
        fail.append("section 7 has no dated entry")
    if rec:
        d = compare({s["path"]: s["sha"] for s in src} | media(folder, m), recorded(rec, "file") | recorded(rec, "media"))
        for k in ("new", "changed", "removed"):
            fail += [f"{k} file missing from the update log: {x}" for x in d[k] if x not in new]
        cur, was = {i: h8("|".join(rr[0]) + card(doc, i)) for i, rr in rs.items()}, recorded(rec, "row")
        named = lambda i: re.search(rf"\b{i}\b", new)
        fail += [f"{i} disappeared. Rows are never deleted: bring it back and say what happened to it" for i in was if i not in cur]
        moved = "\n" + FORMAT not in rec and re.search(r"(?i)format", new)      # every row changes with the format: one line of the log covers the ones that existed
        fail += [f"{i} is new or changed and the latest log entry doesn't say so" for i in cur if cur[i] != was.get(i) and not named(i) and not (moved and i in was)]
        if recorded(rec, "plan").get("PLAN.md", state) != state and "PLAN.md" not in new:
            fail.append("PLAN.md changed and the latest log entry doesn't say what that moved")
        if recorded(rec, "log").get("latest") == h8(new.strip()) and (cur != was or d["new"] or d["changed"] or d["removed"]):
            fail.append("something changed since the last run, but section 7 has no new entry")
    if "[FALTA]" in doc:
        fail.append("there are [FALTA] marks without saying what is missing")
    print("FAIL\n" + "\n".join(f"- {x}" for x in dict.fromkeys(fail)) if fail else "PASS")
    if look:
        print("REVIEW\n" + "\n".join(f"- {x}" for x in dict.fromkeys(look)))
    return 1 if fail else 0


def stamp(a):
    folder = Path(a.folder).resolve()
    m = manifest(a.work)
    doc, _ = load(folder)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    src, rs = evidence(folder, m), rows(doc)
    out = [f"file {s['sha']} {s['path']}" for s in src] + [f"media {h} {x}" for x, h in media(folder, m).items()] + \
        [f"row {h8('|'.join(rr[0]) + card(RECORD.sub('', doc), i))} {i}" for i, rr in rs.items()] + [f"log {h8(latest_log(doc).strip())} latest"]
    (folder / REPORT).write_text(f"{doc.rstrip()}\n\n<!-- species-check record: what the last run covered. Don't edit; the next run uses it.\ndate: {a.today}\n{FORMAT}\nplan {plan_state(folder)[1]} PLAN.md\n" + "\n".join(out) + "\n-->\n", "utf-8")
    print(f"recorded {len(src)} files and {len(rs)} species in {REPORT}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    bogota = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).date()
    for c in ("prepare", "lookup", "tables", "check", "stamp"):
        p = sub.add_parser(c)
        p.add_argument("folder")
        p.add_argument("--today", type=dt.date.fromisoformat, default=bogota)
        if c in ("prepare", "check", "stamp"):
            p.add_argument("--work", required=True)
        if c == "prepare":
            p.add_argument("--ocr", action="store_true")
        if c == "tables":
            p.add_argument("--outside", metavar="FILE", help="names that don't belong in PLAN.md, one per line")
            p.add_argument("--lang", choices=("es", "en"), default="es")
        if c == "lookup":
            p.add_argument("--name", action="append", help="a scientific name as the document writes it; repeat it. 'animal: Liriope' if it is also a plant")
            p.add_argument("--list", metavar="FILE", help="one name per line")
            p.add_argument("--recheck", action="store_true", help="ask again for every name already looked up")
            p.add_argument("--department", help="where the species are (default Cundinamarca, which includes Bogotá)")
            p.add_argument("--elevation", type=int, help="metres above sea level (default 2600)")
    p = sub.add_parser("common")
    p.add_argument("names", nargs="+")
    a = ap.parse_args()
    if a.cmd == "lookup":
        a.department_given = a.department is not None
        if a.department and a.elevation is None and plain(a.department) != "cundinamarca":
            sys.exit("--department needs --elevation")
        a.department, a.elevation = a.department or "Cundinamarca", a.elevation if a.elevation is not None else 2600
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    sys.exit({"prepare": prepare, "common": common, "lookup": lookup, "tables": tables, "check": check, "stamp": stamp}[a.cmd](a))
