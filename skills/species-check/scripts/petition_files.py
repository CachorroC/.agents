"""How the investigation skills read PETITIONS.md, kept by investigation-petitions-tracker, and REQUESTS.md and the Word files, made by investigation-petitions-builder. Standard library only.
The same file is in every investigation skill that has scripts.

PETITIONS.md is a tracker: it says what was asked, when, and how each reply was judged. It is never evidence.
REQUESTS.md is a workbench: what is still missing and the petitions being written to get it. Nothing in it was asked to anybody yet, and it is never evidence.
A petition written by the skill is evidence of nothing until it is filed, and its anexos/ are copies of files already in the folder.
"""
import hashlib, os, re, unicodedata, zipfile
from pathlib import Path

TRACKER, OLD_TRACKER = "PETITIONS.md", "investigation-petitions.md"
REQUESTS = "REQUESTS.md"
TRACKERS = {TRACKER.lower(), OLD_TRACKER, REQUESTS.lower()}      # never sources; tracker() finds only the first two
UNFILED = re.compile(r"(?i)^[*\s]*(?:not filed|sin radicar)")
KEY = re.compile(r"investigation-petitions (D\d+)")      # the mark in the Word files, the same since before the skill was split in two


def nfc(s):
    return unicodedata.normalize("NFC", s)


def tracker(folder):
    """Path of the tracker, or None"""
    found = [p for p in Path(folder).iterdir() if p.is_file() and p.name.lower() in TRACKERS and p.name.lower() != REQUESTS.lower()]
    return min(found, key=lambda p: p.name.lower() != TRACKER.lower()) if found else None


def requests(folder):
    """Path of REQUESTS.md, or None"""
    return next((p for p in Path(folder).iterdir() if p.is_file() and p.name.lower() == REQUESTS.lower()), None)


def marker(path):
    """D# if this Word file was made by investigation-petitions-builder, wherever it is now"""
    try:
        with zipfile.ZipFile(path) as z:
            k = KEY.search(z.read("docProps/core.xml").decode("utf-8", "replace"))
        return k[1] if k else None
    except Exception:
        return None


def section(doc, n):
    x = re.search(rf"^## {n}\b.*?(?=^## \d|\Z)", doc, re.M | re.S)
    return x[0] if x else ""


def rows(folder):
    """Section 2: [ID, entity, filing no., received, type, due, status, answered, files]"""
    t = tracker(folder)
    out = []
    for l in section(t.read_text("utf-8-sig"), 2).splitlines() if t else []:
        c = [x.strip().replace("\\|", "|") for x in re.split(r"(?<!\\)\|", l.strip().strip("|"))]
        if len(c) == 9 and re.fullmatch(r"\**P\d{2,}\**", c[0]):
            out.append([c[0].strip("*")] + c[1:])
    return out


def state(folder, skip=()):
    """(petitions written but not filed, folders of the institutions whose anexos/ hold copies), as relative paths"""
    folder, t = Path(folder), tracker(folder)
    docs = [p.read_text("utf-8-sig") for p in (t, requests(folder)) if p]      # an old tracker may still hold the drafts
    doc = "\n".join(docs)
    listed = {nfc(x) for y in docs for x in re.findall(r"^- Documento?: `([^`]+)`", section(y, 4), re.M)}
    filed = {nfc(x) for r in rows(folder) if not UNFILED.match(r[6]) for x in re.findall(r"`([^`]+)`", r[8])}
    drafts, homes = set(), set()
    for d, ds, fs in os.walk(folder):
        ds[:] = [x for x in ds if x not in skip]
        for f in fs:
            if f.lower().endswith(".docx") and not f.startswith("~$"):
                p = Path(d) / f
                rel = nfc(p.relative_to(folder).as_posix())
                ours = bool(marker(p))
                if ours and "/" in rel:
                    homes.add(rel.rsplit("/", 1)[0])
                if (ours or rel in listed) and rel not in filed:
                    # listed without our mark: it was saved by another program, or it is a petition the user already had and may have filed
                    if ours or re.search(rf"(?s)investigation-petitions(?:-builder)? record.*^made {re.escape(rel)}$", doc, re.M):
                        drafts.add(rel)
                        twin = p.with_suffix(".pdf")             # the same letter as a PDF
                        if twin.is_file() and nfc(twin.relative_to(folder).as_posix()) not in filed:
                            drafts.add(nfc(twin.relative_to(folder).as_posix()))
    return drafts, homes


def is_annex(rel, homes):
    rel = nfc(rel)
    return any(rel.startswith(h + "/anexos/") for h in homes)


def summary(folder):
    """Lines that tell another skill what the tracker says"""
    t = tracker(folder)
    if not t:
        return []
    body = t.read_text("utf-8-sig")
    when = re.search(r"\d{4}-\d{2}-\d{2}", body)
    out = [f"PETITIONS: {t.name} {hashlib.sha256(t.read_bytes()).hexdigest()[:8]}, updated {when[0] if when else 'on an unknown date'}. A guide, not a source"]
    for r in rows(folder):
        out.append(f"  - {r[0]} {r[1]} | filing no. {r[2]} | {r[6]}" + (f" | due {r[5]}" if r[5].strip(' —-') else "") + (f" | answered {r[7]}" if r[7].strip(' —-') else ""))
    for x in sorted(x for x in state(folder)[0] if x.lower().endswith(".docx")):
        out.append(f"  - written but NOT FILED, so nobody was asked: {x}")
    return out
