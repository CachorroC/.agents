"""How the investigation skills read FIELDWORK.md (kept by investigation-fieldwork), SECOP.md (kept by investigation-secop), DATA.md (kept by investigation-data) and SPECIES.md (kept by species-check). Standard library only.
The same file is in every investigation skill that has scripts, except investigation-data.

They are made from files that are in the folder: field notes and photos, contract documents and the copies in secop/, raw tables, lists of plants and animals and the copies in species/. They are guides to those files, never one more source.
fieldwork/data/*.csv are the tables of FIELDWORK.md: useful to calculate, but the same evidence as the notes.
What investigation-data makes in data/ (clean tables, recipes, logs, figures) isn't a source either. data/extracted/ is: it holds exact copies of tables of a PDF or an image, and is the same evidence as that document.
"""
import hashlib, re
from pathlib import Path

KIND = "guide made from other sources"
GUIDES = {"FIELDWORK.md": (1, 2, 3, 5, 8), "SECOP.md": (1, 2, 3, 5, 9), "DATA.md": (1, 2, 3, 4, 5, 6, 7, 8), "SPECIES.md": (1, 2, 3, 6, 7)}          # name -> sections it always has
SAY = {"FIELDWORK.md": "values, visits or pending fieldwork", "SECOP.md": "contracts, values or gaps of the trail", "DATA.md": "figures, meanings of columns or decisions about the data", "SPECIES.md": "names, origin, invasive or threatened status of the species, or which ones belong in PLAN.md"}
RECORD = re.compile(r"\n*<!-- (?:investigation-(?:fieldwork|secop|data)|species-check) record\b.*?-->\s*", re.S)
DATA = tuple(f"fieldwork/data/{x}.csv" for x in ("visits", "records", "photos"))
MADE = re.compile(r"data/(?:(?:clean|log)/D\d{2,}-[^/]+\.csv|log/written\.csv|recipes/(?:D\d{2,}-[^/]+|figures|datakit)\.py|figures\.csv)")      # the names investigation-data gives


def reports(folder):
    """{name: path} of the guides in the root. Somebody's own notes with one of these names, but without its sections, are a source"""
    out = {}
    for p in Path(folder).iterdir():
        name = next((x for x in GUIDES if x.lower() == p.name.lower()), None)
        if name and p.is_file():
            t = p.read_text("utf-8-sig", "replace")
            if all(re.search(rf"^## {n}\b", t, re.M) for n in GUIDES[name]):
                out[name] = p
    return dict(sorted(out.items()))


def text(p):
    return RECORD.sub("\n", p.read_text("utf-8-sig", "replace")).rstrip()


def codes(folder):
    """{file name: 8 characters that change when the content does}"""
    return {p.name: hashlib.sha256(text(p).encode()).hexdigest()[:8] for p in reports(folder).values()}


def exported(folder):
    """The CSV files exported from FIELDWORK.md"""
    return {x for x in DATA if (Path(folder) / x).is_file()} if "FIELDWORK.md" in reports(folder) else set()


def made(folder):
    """Paths of what investigation-data makes from the raw tables: never sources, even if DATA.md is missing.
    Without its datakit.py, files with those names are somebody else's, and they do count"""
    d = Path(folder) / "data"
    if not (d / "recipes/datakit.py").is_file():
        return set()
    return {r for p in d.rglob("*") if p.is_file() for r in [p.relative_to(folder).as_posix()] if MADE.fullmatch(r)}


def derived(folder):
    """{path: what to do} of the sources that are the same evidence as another file"""
    out = {x: "exported from FIELDWORK.md. The count can be repeated there, but open the field notes behind those rows and cite them too" for x in exported(folder)}
    d = Path(folder) / "data/extracted"
    if d.is_dir() and (d.parent / "recipes/datakit.py").is_file():
        out |= {p.relative_to(folder).as_posix(): "a copy of a table that is in another document. Open the document (section 2 of DATA.md names it) and cite it too" for p in d.rglob("*") if p.is_file()}
    return out


def section(doc, n):
    x = re.search(rf"^## {n}\b.*?(?=^## \d|\Z)", doc, re.M | re.S)
    return x[0] if x else ""


def rows(block, first, n):
    out = []
    for l in block.splitlines():
        l = l.strip()
        if l.startswith("|"):
            c = [x.strip().replace("\\|", "|") for x in re.split(r"(?<!\\)\|", l[1:-1] if l.endswith("|") else l[1:])]
            if len(c) == n and re.fullmatch(first, c[0].strip("*` ")):
                out.append([c[0].strip("*` ")] + c[1:])
    return out


def summary(folder):
    """Lines that tell another skill what the guides say"""
    out = []
    for name, p in reports(folder).items():
        t = text(p)
        when = re.search(r"\d{4}-\d{2}-\d{2}", t)
        out.append(f"{name.split('.')[0]}: {p.name} {codes(folder)[p.name]}, updated {when[0] if when else 'on an unknown date'}. A guide to its sources, not a source")
        if name == "FIELDWORK.md":
            site = {s[0]: s[1] for s in rows(section(t, 2), r"L\d{2,}", 7)}
            for v in rows(section(t, 5), r"V\d{2,}", 13):
                out.append(f"  - {v[0]} {site.get(v[1], v[1])} | {v[2]} | {v[5]} | not recorded: {v[11]} | {v[12]}")
            for x in re.findall(r"^\s*[-*] \[[ xX]\] (.+)$", section(t, 1), re.M):
                out.append(f"  - no data yet, so nothing was observed: {x[:140]}")
            if exported(folder):
                out.append("  - same evidence as the notes, only to calculate: " + ", ".join(sorted(exported(folder))))
        elif name == "DATA.md":
            for d in rows(section(t, 2), r"D\d{2,}", 10):
                out.append(f"  - {d[0]} {d[1]} | {d[2]} | one row: {d[4]} | {d[5]} | rows {d[6]} | {d[8]} | limits: {d[9]}")
            for n in rows(section(t, 6), r"N\d{2,}", 8):
                out.append(f"  - {n[0]} {n[1]}: {n[2]} {n[3]} (n={n[4]}) | {n[5]} | {n[6]} | limits: {n[7]}")
            for j in rows(section(t, 5), r"J\d{2,}", 6):
                out.append(f"  - {j[0]} {j[1]} | it changes: {j[3]} | {j[4]}")
            for x in re.findall(r"^\s*[-*] \[ \] (.+)$", section(t, 7), re.M):
                out.append(f"  - still missing: {x[:160]}")
        elif name == "SPECIES.md":
            for s in rows(section(t, 2), r"SP\d{2,}", 11):
                out.append(f"  - {s[0]} {s[1]} | {s[2]} | {s[3]} | in PLAN.md: {s[4].strip('* ')} | origin: {s[6]} | area: {s[7]} | invasive: {s[8]} | threatened: {s[9]} | {s[10]}")
            for s in rows(section(t, 2), r"SP\d{2,}", 8):      # before 2026-12-29: only plants
                out.append(f"  - {s[0]} {s[1]} | {s[2]} | origin: {s[4]} | area: {s[5]} | invasive: {s[6]} | {s[7]}")
        else:
            for k in rows(section(t, 2), r"K\d{2,}", 11):
                out.append(f"  - {k[0]} {k[1]} | {k[2]} | {k[3]} | {k[5]} | signed {k[6]} | {k[7]} -> {k[8]} | {k[10]}")
    return out
