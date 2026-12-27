#!/usr/bin/env python3
"""Helper for the species-check skill. Reading and judging is yours; this extracts, queries, compares and verifies.

  prepare <folder> --work <dir> [--ocr]     read every file, find plant names in it, say what changed since the last run
  common  NAME ...                          species that a common name may refer to (candidates, never an answer)
  lookup  <folder> (--name N ... | --list FILE | --recheck) [--department D --elevation M]
                                            ask the botanical lists, save what they say in <folder>/species/, show the comparison
  tables  <folder> [--lang es|en]           sections 2, 3 and 6 of SPECIES.md, filled in from the saved copies
  check   <folder> --work <dir>             wording, links, codes, IDs, counts and log of SPECIES.md
  stamp   <folder> --work <dir>             last step: record what this run covered

lookup writes only in <folder>/species/. stamp writes only the hidden block at the end of SPECIES.md.
folder_tools.py, beside this file, is the reader of investigation-context.
"""
import argparse, datetime as dt, hashlib, json, re, signal, subprocess, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import guide_files
REPORT = "SPECIES.md"
OWN = {"plan.md", "investigation-plan.md", "context.md", "draft.md", "investigation-draft.md", "factcheck.md", "investigation-factcheck.md", "petitions.md", "investigation-petitions.md",
       "interviews.md", "fieldwork.md", "secop.md", "data.md", "post.md", "publish.md", REPORT.lower()}      # guides and drafts, never the source of a plant list
RECORD = re.compile(r"\n*<!-- species-check record\b.*?-->\s*", re.S)
API = "https://api.gbif.org/v1/"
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
    "GISD": ("b351a324-77c4-41c9-a909-f30f77268bc4", "world")}
BY_DATASET = {d: k for k, (d, _) in SOURCES.items()}
KEEP = {"Rango de distribución altitudinal", "Región biogeográfica", "Distribución global", "Estatus en Colombia", "Origen", "Potencial de establecimiento e invasión Lista Flora Exótica",
        "Invasividad Resolución 207 MADS", "Evaluación del riesgo", "Reporte de invasión"}      # of the free descriptions, the ones that bear on status

CODES = {  # code: (English, Spanish)
    "native": ("native", "nativa"), "introduced": ("introduced", "introducida"), "disputed": ("disputed", "en disputa"), "unresolved": ("unresolved", "sin resolver"),
    "recorded": ("recorded in this area", "registrada en esta zona"), "outside": ("native, not recorded in this area", "nativa, sin registro en esta zona"), "not native": ("not native", "no nativa"),
    "declared": ("declared invasive", "declarada invasora"), "listed": ("listed as invasive, not declared", "señalada como invasora, no declarada"),
    "split": ("sources disagree, not declared", "las fuentes difieren, no declarada"), "potential": ("potential, not declared", "potencial, no declarada"),
    "elsewhere": ("only reported elsewhere, not declared", "solo reportada en otros lugares, no declarada"), "none": ("no report found, not declared", "sin reportes, no declarada")}
HEAD = {"en": ("| ID | Name in the list | Accepted name | Where it is listed | Origin in Colombia | In this area | Invasive | Copy |", "| Source | What it says | Record |", "| Source | Citation | Scope | Consulted |"),
        "es": ("| ID | Nombre en la lista | Nombre aceptado | Dónde aparece | Origen en Colombia | En esta zona | Invasora | Copia |", "| Fuente | Qué dice | Registro |", "| Fuente | Cita | Alcance | Consulta |")}


# the script's own words in Spanish. What a source says is never translated
KEY_ES = {"Colombia": "en Colombia", "areas": "países o regiones", "native to": "nativa de", "genus in Colombia": "el género en Colombia"}
WORD_ES = {"not listed": "no figura", "native": "nativa", "introduced": "introducida", "no distribution given": "sin distribución", "not given": "sin dato", "none native": "ninguna especie nativa",
           "has native species": "tiene especies nativas", "not checked": "sin comprobar"}
SCOPE_ES = {"world, by country": "mundo, por país", "Colombia, legal": "Colombia, legal", "Bogotá wetlands": "humedales de Bogotá", "world": "mundo"}
NOTE_ES = [(r"spelling: the list says (“.*”), read as (.*)", r"ortografía: la lista dice \1, se leyó como \2"), (r"cultivar(.*) left out: the lists work by species", r"cultivar\1 omitido: las fuentes trabajan por especie"),
           (r"identification marked as doubtful", "identificación marcada como dudosa"), (r"no species with this name in GBIF", "no hay una especie con este nombre en GBIF"),
           (r"no Colombian list has it: .*", "ninguna lista colombiana la tiene: el origen se apoya solo en el área nativa que da Kew, y ninguna evaluó si invade"),
           (r"(\w+) has another plant with the name (.*): left out", r"\1 tiene otra planta con el nombre \2: se dejó por fuera"), (r"(\w+) (.*): checked as the species (.*)", r"\2 (\1): se consultó como la especie \3"),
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
    return {l.split(" ", 2)[2]: l.split(" ", 2)[1] for l in rec.splitlines() if re.match(rf"{kind} \S+ \S", l)}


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


def card(doc, i):
    x = re.search(rf"^### {i}\b.*?(?=^### |^## |\Z)", section(doc, 3), re.M | re.S)
    return x[0] if x else ""


def code_of(cell):
    """The code of a cell, whatever the language. The cell may go on after it: 'en disputa: ...'"""
    t = plain(MARK.sub("", cell))
    hits = [(len(plain(w)), k) for k, ws in CODES.items() for w in ws if t.startswith(plain(w))]
    return max(hits)[1] if hits else None


# ---------- GBIF ----------

def get(path, q=None, tries=4):
    u = API + path + ("?" + urllib.parse.urlencode(q, doseq=True) if q else "")
    for n in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"Accept": "application/json", "User-Agent": "species-check"}), timeout=60) as r:
                return json.load(r)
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


def match(name):
    return get("species/match", {"name": name, "kingdom": "Plantae", "verbose": "true"})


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
        if any(inv):
            out["isInvasive"] = " / ".join(x for x in inv if x)
        for e in map(short, ext.get("Description", [])):
            if e.get("type") in KEEP and e.get("description"):
                out[e["type"]] = e["description"]
        r = v.get("http://rs.tdwg.org/dwc/terms/taxonRemarks")
        if r and key in ("JBB", "RES0067", "HUMEDALES"):
            out["taxonRemarks"] = r.split(" | Nombres comunes tomados")[0]
    return out


def ask(name):
    """Everything the lists say about one name"""
    clean, notes = tidy(name)
    m = match(clean)
    r = {"name": name, "searched": clean, "notes": notes, "match": m.get("matchType", "NONE"), "matched": m.get("scientificName"), "rank": m.get("rank"), "backbone": m.get("usageKey"), "records": []}
    if m.get("matchType") == "FUZZY":
        r["notes"].append(f"spelling: the list says “{clean}”, read as {m.get('canonicalName')}")
    if m.get("matchType") in (None, "NONE", "HIGHERRANK") and len(clean.split()) > 1:
        r["notes"].append("no species with this name in GBIF")
    genus = len(clean.replace("×", "").split()) < 2
    if genus or (m.get("matchType") in ("HIGHERRANK",) and m.get("rank") == "GENUS"):
        g = clean.split()[0] if genus else m["canonicalName"]
        r["genus_only"] = g
        for t in get("species", {"datasetKey": SOURCES["KEW"][0], "name": g, "limit": 20}).get("results", []):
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
    if m.get("rank") not in ("SPECIES", None) and m.get("species"):
        r["notes"].append(f"{m['rank'].lower()} {base}: checked as the species {m['species']}")
        base = m["species"]
    # name -> authors that make it this plant. The accepted names of GBIF are ours by their key
    names, ours = {base: authors(m.get("scientificName", "").replace(base, ""))}, {m.get("acceptedUsageKey"), m.get("usageKey"), m.get("speciesKey")} - {None}
    if m.get("species"):
        names.setdefault(m["species"], set())
    kew = lambda x: get("species", {"datasetKey": SOURCES["KEW"][0], "name": x, "limit": 20}).get("results", [])
    found = [t for n in list(names) for t in kew(n) if t.get("taxonomicStatus") != "MISAPPLIED" and t.get("rank") == "SPECIES"]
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
    else:
        r["accepted"] = m.get("species") and next((t.get("scientificName") for t in [get(f"species/{m['speciesKey']}")] if t), None) if m.get("speciesKey") else m.get("scientificName")
        r["accepted_by"] = "GBIF"
    seen, queue = set(), list(names)[:80]
    if len(names) > 80:
        r["notes"].append(f"{len(names)} synonyms; the first 80 were searched")
    for n in queue:
        for t in get("species", {"name": n, "limit": 100, "datasetKey": [d for d, _ in SOURCES.values()]}).get("results", []):
            k = BY_DATASET.get(t.get("datasetKey"))
            if not k or t["key"] in seen or t.get("taxonomicStatus") == "MISAPPLIED" or t.get("rank") in ("GENUS", "FAMILY"):
                continue
            a = authors(t.get("authorship"))
            same = t.get("nubKey") in ours or not a or not names[n] or a & names[n]
            if not same:                              # another plant that was given the same name
                if k != "KEW":
                    r["notes"].append(f"{k} has another plant with the name {t['scientificName']}: left out")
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
    if {x["source"] for x in r["records"]} <= {"KEW", "GISD"} and origin(r) == "introduced":
        r["notes"].append("no Colombian list has it: the origin rests only on the native range that Kew gives, and none of them assessed whether it invades")
    r["notes"] = list(dict.fromkeys(r["notes"]))
    r["records"].sort(key=lambda x: (list(SOURCES).index(x["source"]), x["as"]))
    r["names_searched"] = queue
    return r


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
    # but if the Catálogo has the plant, even as a synonym without data, Kew's silence isn't enough
    return "introduced" if k and not any(x["source"] == "CATALOGO" for x in r["records"]) else "unresolved"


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


def area(r, dep, elev):
    """Is a native species recorded where it was planted? Only the Catálogo says so, by department and elevation"""
    o = origin(r)
    if o != "native":
        return "not native" if o == "introduced" else "unresolved", ""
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
    return json.dumps([r.get("accepted"), r["records"], r.get("genus_in_colombia")], sort_keys=True, ensure_ascii=False)


def say(x, es=False):
    own = x["source"] == "KEW" and es
    return "; ".join(f"{KEY_ES.get(k, k) if own else k}: {WORD_ES.get(v, v) if own else v}" for k, v in x["says"].items()) or ("el nombre está, sin más datos" if es else "the name is there, without status")


def show(r, dep, elev):
    print(f"\n## {r['name']}  ->  {r.get('accepted') or r.get('matched') or 'NOT FOUND'}" + (" (the list uses another name)" if r.get("synonym") else ""))
    w = area(r, dep, elev)
    print(f"ORIGIN {origin(r)} | AREA {w[0]}{f' ({w[1]})' if w[1] else ''} | INVASIVE {invasive(r)}")
    for x in r["records"]:
        print(f"- {x['source']} [{x['as']}]: {say(x)[:420]}\n    {x['url']}")
    if not r.get("genus_only"):
        print("- nothing in: " + (", ".join(k for k in SOURCES if k not in {x["source"] for x in r["records"]}) or "none missing"))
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
    names = list(dict.fromkeys(" ".join(n.split()) for n in names if n.strip() and not n.startswith("#")))
    if not names:
        sys.exit("no names to look up")
    if old and not a.department_given:                # the place of the last run holds
        p = next(reversed(old.values()))[2]["place"]
        a.department, a.elevation = p["department"], p["elevation"]
    try:
        with ThreadPoolExecutor(6) as p:
            got = dict(zip(names, p.map(ask, names)))
            meta = dict(p.map(lambda k: (k, describe(k)), SOURCES))
    except Offline as e:
        q = lambda n: urllib.parse.quote(tidy(n)[0])
        print(f"NO ACCESS to GBIF from here ({e}). Nothing was saved. Follow 'Without access to GBIF' in references/sources.md. Pages to open:")
        for n in names:
            print(f"- {n}: https://www.gbif.org/species/search?q={q(n)} ; https://powo.science.kew.org/results?q={q(n)}")
        return 2
    for n in names:
        show(got[n], a.department, a.elevation)
    new = {n: r for n, r in got.items() if n not in old or core(old[n][0]) != core(r)}
    print()
    for n in names:
        if n in old and n in new:
            print(f"CHANGED since {old[n][1]}: {n}: " + "; ".join(diff(old[n][0], got[n])))
    if len(new) < len(names):
        print(f"NO CHANGE: {len(names) - len(new)} of {len(names)} names say the same as the last copy")
    if new:
        f = folder / "species" / f"{a.today}.json"
        f.parent.mkdir(exist_ok=True)
        was = json.loads(f.read_text("utf-8"))["names"] if f.exists() else {}
        f.write_text(json.dumps({"retrieved": str(a.today), "from": "GBIF API, original records (verbatim)", "place": {"department": a.department, "elevation": a.elevation},
                                 "sources": meta, "names": was | new}, ensure_ascii=False, indent=1), "utf-8")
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
        [f"{k[0]} no longer has {k[1]}" for k in x if k not in y] + [f"{k[0]} new: {y[k]}" for k in y if k not in x] + [f"{k[0]}: “{x[k]}” -> “{y[k]}”" for k in x if k in y and x[k] != y[k]]


def common(a):
    for n in a.names:
        got = {}
        try:
            for t in get("species/search", {"q": n, "qField": "VERNACULAR", "limit": 40, "highertaxonKey": 6, "datasetKey": "d7dddbf4-2cf0-4f39-9b2a-bb099caae36c"}).get("results", []):
                v = [x["vernacularName"] for x in t.get("vernacularNames", []) if plain(n) in plain(x["vernacularName"])]
                got.setdefault(t.get("canonicalName"), v[:3])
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


PAIR = re.compile(r"(?<![\w.])([A-ZÁÉÍÓÚ][a-záéíóúë]{3,}|[A-Z]{4,})[ \t]+(?:[xX×][ \t]+)?([a-zë-]{4,}|[A-Z-]{4,})(?![\w])")
PLANTY = re.compile(r"\bespecies?\b|material vegetal|siembra|plantaci[oó]n|vivero|jardiner[ií]a|cobertura vegetal|ornamental|\bnativas?\b|\bmateras?\b|\bplants?\b|\bspecies\b", re.I)
WORDS = set("para como este esta estos estas ella ellos cada todo toda todos todas entre sobre desde hasta segun cuando donde seran sera debe deben artículo articulo parágrafo paragrafo clausula".split())


def plants_in(text, cache):
    """Species names in a text, confirmed against GBIF"""
    c = {}
    for x in PAIR.finditer(text):
        g, s = x[1].capitalize(), x[2].lower()
        if g.lower() not in WORDS and s not in WORDS and x[1].isupper() == x[2].isupper():
            c[f"{g} {s}"] = c.get(f"{g} {s}", 0) + 1
    return c


def prepare(a):
    folder, work = Path(a.folder).resolve(), Path(a.work).resolve()
    if work == folder or folder in work.parents:
        sys.exit("--work must be outside the folder")
    r = subprocess.run([sys.executable, str(HERE / "folder_tools.py"), "scan", str(folder), "--work", str(work)] + (["--ocr"] if a.ocr else []), capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    m = manifest(work)
    src, (doc, rec), pics = evidence(folder, m), load(folder), media(folder, m)
    fresh = set()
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
        for n in plants_in(t, None):
            cand.setdefault(n, []).append(p)
    ok, note = {}, ""
    try:
        def test(n):
            x = match(n)
            return n, x.get("matchType") in ("EXACT", "FUZZY") and x.get("rank") in ("SPECIES", "SUBSPECIES", "VARIETY") and x.get("confidence", 0) >= (80 if x["matchType"] == "EXACT" else 90)
        many = sorted(cand, key=lambda n: -len(cand[n]))
        # one bad genus rules out the rest of its pairs without asking
        with ThreadPoolExecutor(8) as p:
            # an animal can share the genus (Liriope is also a jellyfish), and then the match is NONE with the plant among the alternatives
            plant = lambda x: x.get("rank") == "GENUS" and x.get("kingdom") == "Plantae" and x.get("matchType", "EXACT") in ("EXACT", "FUZZY")
            gen = {g: plant(x) or any(y.get("canonicalName") == g and plant(y | {"matchType": "EXACT"}) for y in x.get("alternatives", [])) for g, x in p.map(lambda g: (g, match(g)), sorted({n.split()[0] for n in many})[:1500])}
            ok = dict(p.map(test, [n for n in many if gen.get(n.split()[0])][:800]))
    except Offline as e:
        note = f"NO ACCESS to GBIF ({e}): these pairs of words weren't confirmed as plants"
        ok = {n: True for n in cand}
    found = {}
    for n, ps in cand.items():
        if ok.get(n):
            for p in ps:
                found.setdefault(p, []).append(n)
    print(f"\nFILES ({len(src)}). Names are found by their form: read the files with plants whole, because genus-only and common names aren't detected\n{note}".rstrip())
    quiet = []
    for s in src:
        p, n = s["path"], len(PLANTY.findall(texts[s["path"]]))
        if not found.get(p) and n < 2 and s["status"] == "ok" and not any("LOOK AT THEM" in x for x in s.get("notes", [])):
            quiet.append(p)
            continue
        print(f"- {'* ' if p in fresh else ''}{p}  -> text/{s['id']}.txt" + (f" [{s['status']}]" if s["status"] != "ok" else "") + (f"  ({n} words about plants)" if n else ""))
        for x in s.get("notes", []):
            if "LOOK AT THEM" in x:
                print(f"    {x}")
        if found.get(p):
            print("    names: " + "; ".join(sorted(found[p])))
    if quiet:
        print("- no plants: " + "; ".join(quiet))
    if have:
        left = sorted({n for ns in found.values() for n in ns if plain(n) not in known})
        print("\nIN THE FILES BUT NEVER LOOKED UP: " + ("; ".join(left) or "none"))
        d = min(f.stem for f in copies(folder))
        print(f"COPIES: {len(have)} names, " + ", ".join(f"species/{f.name}" for f in copies(folder)))
    if pics:
        print("\nMEDIA (labels and photos may name plants): " + "; ".join(pics))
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
    out, pending, left = [], f" {plain(section(doc or '', 4))} ", []
    for i in {i for i in ids.values() if list(ids.values()).count(i) > 1}:      # rows that were merged by hand stay merged
        same = [n for n in group if ids.get(n) == i]
        best = max(same, key=lambda n: len(group[n][-1][1]["records"]))
        group[best] = [x for n in same if n != best for x in group[n]] + group[best]
        for n in same:
            if n != best:
                del group[n]
    for n, g in group.items():
        if n not in ids and all(f" {plain(x[0])} " in pending for x in g):       # already dealt with in section 4
            left += [x[0] for x in g]
            continue
        if n not in ids:
            top += 1
            ids[n] = f"SP{top:02d}"
        out.append((ids[n], [x[0] for x in g], *g[-1][1:]))
    if left:
        print("WITHOUT A ROW, because section 4 names them (give them one if they are resolved now): " + "; ".join(left), file=sys.stderr)
    return sorted(out, key=lambda x: int(x[0][2:]))


def tables(a):
    folder = Path(a.folder).resolve()
    L, doc = a.lang == "es", load(folder)[0]
    esc = lambda s: str(s).replace("|", "\\|")
    got = ordered(folder, doc)
    if not got:
        sys.exit("no copies in species/: run lookup first")
    h = HEAD[a.lang]
    line = lambda t: "|" + "---|" * (t.count("|") - 1)
    print(f"{h[0]}\n{line(h[0])}")
    for i, ns, r, f, d in got:
        w = lambda c: CODES[c][L]
        print(f"| {i} | {esc('; '.join(ns))} | {'*' + r['accepted'] + '*' if r.get('accepted') else '—'} | [FALTA: {'archivo' if L else 'file'}] | {w(origin(r))} | {w(area(r, **d2(d))[0])} | {w(invasive(r))} | `{f}` |")
    used = {}
    for i, ns, r, f, d in got:
        print(f"\n### {i} · {r.get('accepted') or ns[0]}\n\n**{'Se puede decir' if L else 'Can be said'}:** [FALTA]\n**{'No se puede decir' if L else 'Cannot be said'}:** [FALTA]\n\n{h[1]}\n{line(h[1])}")
        for x in r["records"]:
            used.setdefault(x["source"], (d["sources"][x["source"]], d["retrieved"]))
            print(f"| {x['source']} | {esc(say(x, L))}" + (f" ({'como' if L else 'as'} *{esc(x['as'])}*)" if r.get("synonym") and plain(x["as"]) != plain(r["accepted"]) else "") + f" | [{'registro' if L else 'record'}]({x['url']}) |")
        miss = [k for k in SOURCES if k not in {x["source"] for x in r["records"]}]
        if miss and not r.get("genus_only"):
            print(f"\n{'Sin registro en' if L else 'Not in'}: {', '.join(miss)}.")
        for n in r["notes"]:
            print(f"\n{'Nota' if L else 'Note'}: {spanish(n) if L else n}.")
    print(f"\n{h[2]}\n{line(h[2])}")
    d = got[-1][4]
    for k in SOURCES:
        s = d["sources"][k]
        print(f"| {k} | {esc(re.sub(r' accessed via GBIF.org on [0-9-]+', '', s['citation'] or s['title']))} | {SCOPE_ES.get(s['scope'], s['scope']) if L else s['scope']} | {d['retrieved']} |")
    return 0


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
    judged = re.compile(r"\[(?:judgement|judgment|criterio): [^\]]{15,}\]", re.I)
    if not rs:
        fail.append("section 2 has no species rows (| SP01 | ...)")
    for i, rr in rs.items():
        c, k = rr[0], card(doc, i)
        if len(rr) > 1:
            fail.append(f"{i} is repeated")
        if len(c) != 8:
            fail.append(f"{i}: the row has {len(c)} columns, not 8")
            continue
        if not k:
            fail.append(f"{i}: no card in section 3 (### {i} · ...)")
        ns = [plain(x) for x in re.split(r"\s*;\s*", c[1].replace("*", ""))]
        listed |= set(ns)
        for x in re.findall(r"`([^`]+)`", c[3]):
            if x not in every and not re.search(r"(?i)removed|retirad", c[3]):
                fail.append(f"{i}: cites a file that isn't in the folder: {x}")
        if "FALTA" in c[3] or not c[3].strip(" —"):
            fail.append(f"{i}: it doesn't say where the plant is listed")
        codes = [code_of(c[4]), code_of(c[5]), code_of(c[6])]
        for z, cell in zip(codes, c[4:7]):
            if not z:
                fail.append(f"{i}: '{cell}' isn't one of the codes")
        hits = [by[n] for n in ns if n in by]
        links = re.findall(r"\((https?://[^)\s]+)\)", k)
        if not hits:
            if not links or not MARK.search(" ".join(c) + k):
                fail.append(f"{i}: no saved copy for {c[1]}. Run lookup, or give the pages you read by hand and mark the row [POR CONFIRMAR]")
            continue
        r, f, d = hits[-1]
        urls = {x["url"]: x for h in hits for x in h[0]["records"]}
        want = [origin(r), area(r, **d2(d))[0], invasive(r)]
        for z, w, name in zip(codes, want, ("origin", "area", "invasive")):
            if z and z != w and not judged.search(k):
                fail.append(f"{i}: {name} says '{z}' and the copies give '{w}'. Correct it, or explain it in its card with [judgement: ...]")
        if f"`{f}`" not in c[7]:
            fail.append(f"{i}: the newest copy is {f}")
        body = plain(k)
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
                    if key in ("establishmentMeans", "degreeOfEstablishment", "isInvasive", "Colombia", "Origen", "taxonRemarks", "genus in Colombia") and not {plain(str(v)), plain(WORD_ES.get(v, str(v)))} & {w for w in (plain(str(v)), plain(WORD_ES.get(v, str(v)))) if w in plain(l)}:
                        fail.append(f"{i}: {urls[u[1]]['source']} says “{v}”, and the card doesn't have those words")
        said = re.search(r"\*\*(?:Can be said|Se puede decir):\*\*(.+)", k)
        if not said or "FALTA" in said[1]:
            fail.append(f"{i}: write what can be said")
        elif invasive(r) != "declared" and re.search(r"(?i)es (?:una )?(?:especie |planta )?(?:ex[oó]tica )?invasora|is (?:an? )?invasive", said[1]) and not re.search(r"(?i)seg[uú]n|according|la se[ñn]ala|lists? it|la clasific", said[1]):
            look.append(f"{i}: 'can be said' calls it invasive without saying who does")
    for n in have:
        if plain(n) not in listed and n not in section(doc, 4):
            fail.append(f"looked up but in no row: {n}")
    # figures of the prose against the table
    tot = len(rs)
    for x in re.findall(r"\b(\d+)\s+(?:de|of)\s+(?:las |los |the )?(\d+)\b", section(doc, 1)):
        if int(x[1]) != tot:
            look.append(f"section 1 says “{x[0]} of {x[1]}”, and there are {tot} species rows")
    n = lambda col: {k: sum(code_of(rr[0][col]) == k for rr in rs.values() if len(rr[0]) == 8) for k in CODES}
    print(f"{tot} species | origin " + str({k: v for k, v in n(4).items() if v}) + " | area " + str({k: v for k, v in n(5).items() if v}) + " | invasive " + str({k: v for k, v in n(6).items() if v}))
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
        fail += [f"{i} is new or changed and the latest log entry doesn't say so" for i in cur if cur[i] != was.get(i) and not named(i)]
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
    (folder / REPORT).write_text(f"{doc.rstrip()}\n\n<!-- species-check record: what the last run covered. Don't edit; the next run uses it.\ndate: {a.today}\n" + "\n".join(out) + "\n-->\n", "utf-8")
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
            p.add_argument("--lang", choices=("es", "en"), default="es")
        if c == "lookup":
            p.add_argument("--name", action="append", help="a scientific name as the document writes it; repeat it")
            p.add_argument("--list", metavar="FILE", help="one name per line")
            p.add_argument("--recheck", action="store_true", help="ask again for every name already looked up")
            p.add_argument("--department", help="where it was planted (default Cundinamarca, which includes Bogotá)")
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
