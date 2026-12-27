"""How the investigation skills read INTERVIEWS.md, the file that investigation-interviews keeps. Standard library only.
The same file is in investigation-context, investigation-draft and investigation-factcheck.

INTERVIEWS.md is made from the transcripts, which are in the folder: a guide to who said what and under which conditions, never one more source.
"""
import hashlib, re
from pathlib import Path

NAME = "INTERVIEWS.md"
KIND = "interviews guide"
RECORD = re.compile(r"\n*<!-- investigation-interviews record\b.*?-->\s*", re.S)
FREE = re.compile(r"(?i)^[*\s]*(?:on the record|con nombre)")


def report(folder):
    """Path of INTERVIEWS.md, or None. Only in the root and with its sections: somebody's own notes with that name are a source"""
    for p in Path(folder).iterdir():
        if p.name.lower() == NAME.lower() and p.is_file():
            t = p.read_text("utf-8-sig", "replace")
            if all(re.search(rf"^## {n}\b", t, re.M) for n in (1, 3, 5, 9)):
                return p
    return None


def text(folder):
    p = report(folder)
    return RECORD.sub("\n", p.read_text("utf-8-sig", "replace")).rstrip() if p else ""


def code(folder):
    """8 characters that change when the content does"""
    t = text(folder)
    return hashlib.sha256(t.encode()).hexdigest()[:8] if t else ""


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


def held(folder):
    """Section 3: [ID, who, capacity and interest, date, length, conditions, interviewer, transcript, not asked or not answered]"""
    return rows(section(text(folder), 3), r"E\d{2,}", 9)


def restricted(folder):
    """{path of a transcript: 'E01: anonymous'} for every interview that isn't plainly on the record, conditions unknown included"""
    return {f: f"{e[0]}: {e[5]}" for e in held(folder) if not FREE.match(e[5]) for f in re.findall(r"`([^`]+)`", e[7])}


def summary(folder):
    """Lines that tell another skill what the file says"""
    p = report(folder)
    if not p:
        return []
    t = text(folder)
    when = re.search(r"\d{4}-\d{2}-\d{2}", t)
    out = [f"INTERVIEWS: {p.name} {code(folder)}, updated {when[0] if when else 'on an unknown date'}. A guide to the transcripts, not a source"]
    for e in held(folder):
        out.append(f"  - {e[0]} {e[1]} | {e[3]} | {e[5]} | {e[7]}")
    for x in re.findall(r"^- \[[ xX]\] (.+)$", section(t, 2), re.M):
        out.append(f"  - not done yet, so nobody was asked: {x[:140]}")
    for x in re.findall(r"^### (X\d{2,}\b.*)$", section(t, 6), re.M):
        out.append(f"  - contradiction {x}")
    return out
