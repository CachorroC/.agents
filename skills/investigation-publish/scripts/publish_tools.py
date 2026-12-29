#!/usr/bin/env python3
"""Helper for the investigation-publish skill. What to say is yours; this compares, lists and verifies.

  status <folder>   is the check up to date, what may be used, which media are there, and what changed since the last POST.md?
  check  <folder>   does POST.md say only what the checked draft says, without internal marks, and with everything a piece needs?
  stamp  <folder>   last step: record in POST.md what it was built from

Stamp writes only the hidden block at the end of POST.md, and status only renames a POST.md that has its old name, PUBLISH.md.
draft_tools.py and the *_files.py beside this file are the ones of investigation-draft, so files are counted the same way.
"""
import argparse, datetime, importlib.util, re, signal, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import draft_tools as chain
import chain_files as chains
import guide_files as guides
import interview_files as interviews
import petition_files as petitions
import desk_files as desk
import post_files as posts

NAME, OLD_NAME, DRAFT, FACTCHECK = posts.NAME, posts.OLD_NAME, chain.DRAFT, "FACTCHECK.md"
RECORD = re.compile(r"\n*<!-- investigation-publish record\b.*?-->\s*", re.S)
CHECK_RECORD = re.compile(r"\n*<!-- investigation-factcheck record\b.*?-->\s*", re.S)
VERDICTS = {"supported": r"supported|respaldad[ao]", "weak": r"weak|d[eé]bil", "contradicted": r"contradicted|contradich[ao]", "unsupported": r"unsupported|sin respaldo"}
HOW = {"drafted": r"as drafted|como en el borrador", "corrected": r"corrected wording|redacci[oó]n corregida", "pending": r"pending|pendiente", "out": r"left out|fuera"}
STATUS = {"not ready": r"not ready|no est[aá] list[ao]", "published": r"published|publicad[ao]", "ready": r"ready|list[ao]"}      # in this order
PENDING = re.compile(r"\[POR (?:REPORTEAR|CONFIRMAR|DEFINIR|CONSTRUIR)[^\]]*\]")
INTERNAL = re.compile(r"\[(?:calc|media)\b[^\]]*\]|\[VISUAL\b[^\]]*\]|\[[^\]]*\b[SCNJKQXEVRLDP]\d{2,}\b[^\]]*\]|\b(?:CONTEXT|FACTCHECK|PETITIONS|INTERVIEWS|FIELDWORK|SECOP|DATA|PUBLISH|POST)\.md\b|investigation-\w+\.md|\[(?:RESTRINGIDO|OFF THE RECORD)\]")
FIELDS = {"caption": r"caption|pie(?: de (?:foto|imagen))?|leyenda", "alt text": r"alt(?: text)?|texto alternativo", "credit": r"credit|cr[eé]dito",
          "rights and consent": r"rights(?: and consent)?|derechos(?: y consentimiento)?|permisos.*", "basis": r"basis|base|de d[oó]nde sale.*"}
WORDS = re.compile(r"(?i)\b(?:dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|quince|diecis[eé]is|diecisiete|dieciocho|diecinueve|veint\w+|(?:treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa)(?: y \w+)?|cien(?:to)?|\w*cient[oa]s|mil|mitad|doble|triple"
                   r"|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:-\w+)?|hundred|thousand|half|twice)\b")
TO_BUILD = re.compile(r"(?i)to build|por construir")


def h8(s):
    return chain.text_sha(s)


def read(p):
    return p.read_text("utf-8-sig") if p.is_file() else None


def cells(line):
    s = line.strip()
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s[1:-1] if s.endswith("|") else s[1:])]


def table(block, first, n):
    """Rows of n columns or more whose first cell is an ID"""
    out = []
    for l in block.splitlines():
        if l.strip().startswith("|"):
            c = cells(l)
            c[0] = c[0].strip("*` ")
            if len(c) >= n and re.fullmatch(first, c[0]):
                out.append(c)
    return out


def which(options, text):
    t = re.sub(r"[*_`]", "", text).strip()
    return next((k for k, p in options.items() if re.match(rf"(?i)(?:{p})\b", t)), None)


def load(folder):
    d, f = read(folder / DRAFT), read(folder / FACTCHECK)
    draft = chain.STAMP.sub("\n", d).rstrip() + "\n" if d is not None else None       # the same text whose fingerprint FACTCHECK.md carries
    return draft, f


def ledger(fc):
    """{C01: (verdict, claim, line, affects)} of FACTCHECK.md"""
    return {c[0]: (which(VERDICTS, c[3]), c[2], c[1], c[6]) for c in table(chain.section(fc or "", 4), r"C\d+", 7)}


def answer(fc):
    """First line of section 1 of FACTCHECK.md, and whether it stops publication"""
    l = next((x.strip() for x in chain.section(fc, 1).splitlines()[1:] if x.strip()), "")
    return l, bool(re.match(r"(?i)[*_\s]*(?:no\b(?! obstacle)|not yet|todav[ií]a no|a[uú]n no)", l))


def sources(folder):
    """{path: sha} of everything in the folder that isn't made by the chain"""
    made = {NAME.lower(), chain.CONTEXT.lower()} | chains.NAMES
    return {rel: chain.sha(p) for p, rel in chain.files(folder) if rel.lower() not in made and p.suffix.lower().lstrip(".") not in chain.QUIET}


def is_media(rel):
    return rel.lower().rsplit(".", 1)[-1] in chain.MEDIA


def unseen(folder, draft_full, fc):
    """(files the draft hasn't seen, files the check hasn't seen); None when there is no record to compare with"""
    now = {x: h for x, h in sources(folder).items() if not is_media(x)}
    rec = chain.split_draft(draft_full)[1] if draft_full else None
    m = CHECK_RECORD.search(fc or "")
    seen = {l[14:]: l[5:13] for l in m[0].splitlines() if re.match(r"file [0-9a-f]{8} \S", l)} if m else None
    late = lambda r: None if r is None else [x for x, h in now.items() if r.get(x) != h and h not in r.values()]
    return late(rec), late(seen)


def stale(folder, draft, fc):
    """Why FACTCHECK.md no longer covers what is in the folder"""
    out = []
    if h8(draft) not in fc:
        out.append("the draft changed after the check")
        m = CHECK_RECORD.search(fc)
        if m:
            old = set(re.findall(r"^line \d+ ([0-9a-f]{8})$", m[0], re.M))
            last = next((i for i, l in enumerate(draft.splitlines(), 1) if re.match(r"## 5\b", l)), 10**9)
            for n, l in enumerate(draft.splitlines(), 1):
                t = l.strip()
                if n < last and t and h8(t) not in old and not re.match(r"^(# |## |> |```|\|[\s:|-]+$|\[(?:VISUAL|POR )[^\]]*\]$)", t):
                    out.append(f"  unchecked L{n}: {t[:200]}")
    late = unseen(folder, None, fc)[1]
    out += [f"evidence that the check hasn't seen: {x}" for x in late or []]
    m = CHECK_RECORD.search(fc)
    if m:
        was = dict(re.findall(r"^guide (\S+) (\w+)$", m[0], re.M))
        now = guides.codes(folder)
        out += [f"{x} changed after the check" for x in sorted({*was, *now}) if was.get(x) != now.get(x)]
        i = re.search(r"^interviews (\w+)$", m[0], re.M)
        if (i[1] if i else "") != interviews.code(folder):
            out.append(f"{interviews.NAME} changed after the check")
    return out


def look(p):
    """Size and GPS of an image, if Pillow is here"""
    try:
        from PIL import Image
        with Image.open(p) as im:
            ex = im.getexif()
            when = ex.get_ifd(0x8769).get(0x9003) or ex.get(0x0132)
            return f"{im.width}x{im.height}" + (f", camera date {when}" if when else "") + (", HAS GPS COORDINATES" if ex.get_ifd(0x8825) else "")
    except Exception:
        return ""


def snapshot(folder):
    draft, fc = load(folder)
    out = [f"file {h} {x}" for x, h in sources(folder).items()]
    out += [f"guide {c} {x}" for x, c in guides.codes(folder).items()]
    if interviews.report(folder):
        out.append(f"guide {interviews.code(folder)} {interviews.NAME}")
    t = petitions.tracker(folder)
    if t:
        out.append(f"guide {chain.sha(t)} {t.name}")
    out += [f"claim {c} {v[0]} {h8(v[1])}" for c, v in ledger(fc).items()]
    out += [f"party {h8(l)} {l}" for l in parties(fc)]
    if fc:
        out.append(f"answer {h8(answer(fc)[0])}")
    out += [f"draft {h8(l.strip())}" for l in dict.fromkeys(draft.splitlines()) if l.strip()]
    return out


def parties(fc):
    """Rows of the right-of-reply table of FACTCHECK.md: 'party | status'"""
    out = []
    for l in chain.section(fc or "", 3).splitlines():
        if l.strip().startswith("|") and not re.match(r"^\s*\|[\s:|-]+$", l):
            c = cells(l)
            if len(c) >= 3:
                out.append(f"{c[0].strip('*` ')} | {c[2]}")
    return out[1:]


def changes(folder, text):
    """Lines that say what is new since POST.md was stamped; None if it has no record"""
    m = RECORD.search(text)
    if not m:
        return None
    old, out = m[0].splitlines(), []
    group = lambda ls, k: {l.split(" ", 2)[2]: l.split(" ", 2)[1] for l in ls if re.match(rf"{k} \S+ \S", l)}
    new = snapshot(folder)
    late, _ = unseen(folder, read(folder / DRAFT), None)
    a, b = group(old, "file"), group(new, "file")
    for x, h in b.items():
        tag = "MEDIA" if is_media(x) else "FILE"
        note = " (the draft hasn't seen it)" if late and x in late else ""
        if x not in a:
            out.append(f"{'moved or copied, same content' if h in a.values() else 'NEW ' + tag}: {x}{note if h not in a.values() else ''}")
        elif a[x] != h:
            out.append(f"CHANGED {tag}: {x}{note}")
    out += [f"REMOVED {'MEDIA' if is_media(x) else 'FILE'}: {x}" for x in a if x not in b and a[x] not in b.values() and not desk.is_desk(x) and x not in guides.reports(folder)]
    a, b = group(old, "guide"), group(new, "guide")
    say = {**guides.SAY, interviews.NAME: "conditions, contradictions or pending interviews", petitions.TRACKER: "replies, deadlines or evasions"}
    out += [f"{x} IS NEW, CHANGED OR GONE: {say.get(x, 'what it says')} may affect the post" for x in sorted({*a, *b}) if a.get(x) != b.get(x)]
    ca, cb = ({l.split()[1]: l.split()[2:] for l in ls if l.startswith("claim ")} for ls in (old, new))
    led = ledger(load(folder)[1])
    for c in {**ca, **cb}:
        if c not in cb:
            out.append(f"CLAIM {c} is no longer in the ledger (was {ca[c][0]})")
        elif c not in ca:
            out.append(f"NEW CLAIM {c} {cb[c][0]}: {led[c][1][:160]}")
        elif ca[c] != cb[c]:
            out.append(f"CLAIM {c}: " + (f"{ca[c][0]} -> {cb[c][0]}" if ca[c][0] != cb[c][0] else "same verdict") + ("; the wording changed" if ca[c][1:] != cb[c][1:] else "") + f": {led[c][1][:160]}")
    pa, pb = group(old, "party"), group(new, "party")
    out += [f"RIGHT OF REPLY, now: {x}" for x in pb if x not in pa] + [f"RIGHT OF REPLY, before: {x}" for x in pa if x not in pb]
    if [l for l in old if l.startswith("answer ")] != [l for l in new if l.startswith("answer ")]:
        out.append("THE ANSWER OF FACTCHECK.md to 'can it be published?' changed, or its wording did")
    was = {l[6:] for l in old if l.startswith("draft ")}
    draft = load(folder)[0] or ""
    now = {h8(l.strip()) for l in draft.splitlines()}
    for n, l in enumerate(draft.splitlines(), 1):
        if l.strip() and h8(l.strip()) not in was:
            out.append(f"DRAFT L{n} is new or changed: {l.strip()[:220]}")
    if was - now:
        out.append(f"DRAFT: {len(was - now)} earlier lines are gone or were rewritten")
    return out


def hand(text):
    """Lines of POST.md edited since the stamp"""
    m = RECORD.search(text)
    was = set(re.findall(r"^own ([0-9a-f]{8})$", m[0], re.M)) if m else set()
    body = RECORD.sub("\n", text)
    return [(n, l.strip()) for n, l in enumerate(body.splitlines(), 1) if l.strip() and h8(l.strip()) not in was] if m else []


def rename(folder):
    if posts.is_post(folder, OLD_NAME):
        if (folder / NAME).exists():
            print(f"TWO FILES: {NAME} is the one in use; {OLD_NAME} is an older one. Tell the user, and don't delete it")
        else:
            (folder / OLD_NAME).rename(folder / NAME)
            print(f"RENAMED: {OLD_NAME} -> {NAME}, same content")


def status(folder):
    rename(folder)
    chains.rename(folder)
    draft, fc = load(folder)
    if draft is None:
        print(f"{DRAFT}: MISSING. Nothing to publish yet; write it first (investigation-draft)")
        return 1
    print(f"DRAFT: fingerprint {h8(draft)}")
    if fc is None:
        print(f"{FACTCHECK}: MISSING. No claim of the draft has been verified (investigation-factcheck)")
    else:
        l, stop = answer(fc)
        print(f"FACTCHECK: {'HOLDS THE PUBLICATION' if stop else 'read its answer'}: {l[:300]}")
        why = stale(folder, draft, fc)
        print("STALE CHECK:\n" + "\n".join("  - " + x for x in why) if why else "CHECK UP TO DATE: same draft, same evidence")
        led = ledger(fc)
        print(f"CLAIMS: {len(led)}" + ("" if led else " (no ledger found: was it written by hand?)"))
        for v in VERDICTS:
            print(f"  {v}: {', '.join(c for c, x in led.items() if x[0] == v) or 'none'}")
        bad = [c for c, x in led.items() if x[0] is None]
        if bad:
            print("  verdict not understood: " + ", ".join(bad))
        print("RIGHT OF REPLY (party | status):")
        print("\n".join("  - " + x for x in parties(fc)) or "  - nobody listed")
    late = unseen(folder, read(folder / DRAFT), None)[0]
    if late:
        print("EVIDENCE THAT THE DRAFT HASN'T SEEN:\n" + "\n".join("  - " + x for x in late))
    marks = [(n, x) for n, l in enumerate(draft.splitlines(), 1) if not l.startswith(">") for x in PENDING.findall(l)]
    print(f"STILL OPEN IN THE DRAFT: {len(marks)}")
    for n, x in marks:
        print(f"  L{n} {x}")
    print("CONDITIONS THAT BIND THE POST:")
    rest = [f"{c} -> {f}" for f, c in interviews.restricted(folder).items()]
    for p in [*guides.reports(folder).values(), folder / chain.CONTEXT]:
        rest += [f"{p.name} L{n}: {l.strip()[:200]}" for n, l in enumerate((read(p) or "").splitlines(), 1) if re.search(r"\[RESTRINGIDO\]|\[OFF THE RECORD\]", l)]
    print("\n".join("  - " + x for x in rest) or "  - none found by this script; read the guides anyway")
    print("\n".join(petitions.summary(folder)) or "PETITIONS.md: none")
    print("\n".join(guides.summary(folder)) or "FIELDWORK.md, SECOP.md, DATA.md, SPECIES.md: none")
    med = [x for x in sources(folder) if is_media(x)]
    print(f"MEDIA: {len(med)}. Open each one before describing it")
    if med and not importlib.util.find_spec("PIL"):
        print("  Pillow isn't installed, so sizes, dates and GPS COORDINATES WEREN'T CHECKED: pip install pillow, or look at the metadata another way")
    for x in med:
        info = look(folder / x)
        print(f"  - {x}" + (f" ({info})" if info else "") + ("" if x in draft or Path(x).name in draft else ", not mentioned in the draft"))
    text = read(folder / NAME)
    if text is None:
        print(f"{NAME}: not written yet")
        return 0
    print(f"\nUPDATE: {NAME} exists, status: {state(text) or 'not understood'}. What changed since it was written:")
    new = changes(folder, text)
    if new is None:
        print("  It has no record, so compare it whole with the draft and the check, and keep its IDs.")
    else:
        print("\n".join("  - " + x for x in new) or "  NOTHING NEW: same draft, same check, same files")
        mine = hand(text)
        print(f"  EDITED BY HAND SINCE THEN: {len(mine)} lines" + (", keep them:" if mine else ""))
        for n, l in mine:
            print(f"    L{n} {l[:200]}")
    for l in chain.section(text, 1).splitlines():
        if re.match(r"\s*[-*] \[ \]", l):
            print("  still missing: " + l.strip()[6:][:200])
    return 0


def state(text):
    m = re.search(r"(?im)^>.*?\b(?:status|estado)\W+(.+)$", text)
    return which(STATUS, m[1]) if m else None


def pieces(text):
    """{M1: (title line, {field: value})} of section 5"""
    out = {}
    for b in re.split(r"(?m)^### +(?=\W*M\d+\b)", chain.section(text, 5))[1:]:
        head, _, rest = b.partition("\n")
        f = {}
        for x in re.finditer(r"(?m)^\s*[-*]\s+\**([^:*]+?)\**\s*:\**[ \t]*(.*(?:\n(?!\s*[-*#]|\s*\n).+)*)", rest):
            k = next((k for k, p in FIELDS.items() if re.fullmatch(p, x[1].strip(), re.I)), x[1].strip().lower())
            f[k] = " ".join(x[2].split())
        out[re.search(r"M\d+", head)[0]] = (head, f)
    return out


def check(folder):
    draft, fc = load(folder)
    text = RECORD.sub("\n", read(folder / NAME))
    fail, review = [], []
    if h8(draft) not in text:
        fail.append(f"the header doesn't carry the fingerprint of the current draft ({h8(draft)})")
    for n in range(1, 9):
        if not chain.section(text, n):
            fail.append(f"section {n} is missing")
    st = state(text)
    if st is None:
        fail.append("the header doesn't say the status: not ready, ready or published")
    heads = table(chain.section(text, 2), r"H\d+", 4)
    if not 3 <= len(heads) <= 5:
        review.append(f"{len(heads)} headline options; three to five were expected")
    med, led = pieces(text), ledger(fc)

    # what readers will see: (where, text)
    lines, seen, listed = text.splitlines(), [], set()
    sec = "0"
    for n, l in enumerate(lines, 1):
        m = re.match(r"## (\d)\b", l)
        sec = m[1] if m else sec
        if m or not l.strip() or re.match(r"^\s*\|[\s:|-]+$", l):
            continue
        if n == 1 or sec in "46":
            seen.append((f"line {n}", l.strip()))
        elif sec == "3" and l.strip().startswith("|"):
            c = cells(l)
            if not re.match(r"(?i)cover|portada|reading time|tiempo de lectura|date|fecha", c[0].strip("*` ")):
                seen.append((f"line {n}", c[1] if len(c) > 1 else l))
        if sec == "6":
            listed.add(f"line {n}")
    seen += [(c[0], c[1]) for c in heads]
    seen += [(f"{k} {f}", v[1][f]) for k, v in med.items() for f in ("caption", "alt text", "credit") if v[1].get(f)]

    # of the check, only its claims, evidence, fixes and replies: its line numbers and IDs would make wrong figures look right
    said = "\n".join([re.sub(r"(?i)\bl(?:ines?|[ií]neas?) [\d, y-]+|\bC\d+\b", " ", chain.section(fc or "", n)) for n in (2, 3)] + [f"{c[2]} {c[5]}" for c in table(chain.section(fc or "", 4), r"C\d+", 7)])
    base = draft + "\n" + said
    # a caption and the list of sources also name documents and dates that the story doesn't tell
    papers = {chain.key(x) for rel in sources(folder) if not is_media(rel) for x in chain.figures(rel + " " + (chain.raw(folder / rel) or ""))}
    figs, nbase = chain.figures(re.sub(r"[*_]", "", base)), f" {chain.norm(base)} "
    noted = {chain.key(x) for x in chain.NUM.findall(chain.section(text, 7))}
    # IDs outside brackets: only those that exist in the chain, because C40 or a K22 can also be real names
    known = set(led) | set(chain.ids(draft)) | set(chain.items(draft)[0])
    # what isn't in the checked draft must be marked, and can be looked up in the guides and the sources
    for where, l in seen:
        bare = PENDING.sub(" ", l)
        bare = re.sub(r"https?://\S+|\]\([^)]*\)", " ", bare)
        for x in dict.fromkeys([m[0] for m in INTERNAL.finditer(bare)] + [x for x in re.findall(r"\b[A-Z]\d+\b", re.sub(r"\[[^\]]*\]", " ", bare)) if x in known]):
            fail.append(f"{where}: internal mark that readers would see: {x}")
        if re.search(r"`[^`]*[/.][^`]*`|\b(?:\w[\w-]*/)+[\w-]+\.\w{2,5}\b", bare):
            review.append(f"{where}: looks like a file path: {bare[:100]}")
        marked = bool(PENDING.search(l))
        odd = [x for x in dict.fromkeys(chain.nums(bare)) if chain.key(x) not in figs and chain.key(x) not in noted
               and not ((where.endswith(("caption", "credit")) or where in listed) and chain.key(x) in papers)]
        if odd:
            (review if marked or where.endswith("credit") else fail).append(f"{where}: {', '.join(odd)} isn't in the draft or the check" + (" (marked as pending)" if marked else "; use the checked figure, mark it [POR CONFIRMAR: ...] or, if it is rounded, say so in section 7") + f": {l[:110]}")
        for q in chain.QUOTE.findall(bare):
            for w in chain.pieces(next(x for x in q if x)):
                if f" {w} " not in nbase:
                    (review if marked else fail).append(f"{where}: words between quotation marks that aren't in the draft or the check: \"{w[:90]}\"")

    rows = {c[0]: c for c in table(chain.section(text, 7), r"C\d+", 4)}
    for c, (v, claim, _, affects) in led.items():
        if c not in rows:
            fail.append(f"{c} ({v}) has no row in section 7: {claim[:100]}")
            continue
        r, how = rows[c], which(HOW, rows[c][3])
        if which(VERDICTS, r[1]) != v:
            fail.append(f"{c}: section 7 says '{r[1]}' and the ledger says {v}")
        if how is None:
            fail.append(f"{c}: 'how it is told' should start with as drafted, corrected wording, pending or left out, not '{r[3][:40]}'")
        elif v in ("weak", "contradicted", "unsupported") and how == "drafted":
            fail.append(f"{c} is {v}, so it can't be told as drafted")
        elif v == "unsupported" and how == "corrected":
            review.append(f"{c} is unsupported; does the corrected wording say only what the evidence gives?")
        if how != "out" and not re.sub(r"[\W_]", "", r[2]):
            fail.append(f"{c}: section 7 doesn't say where it is told")
    fail += [f"{c} is in section 7 but not in the ledger" for c in rows if led and c not in led]
    for h in heads:
        used = re.findall(r"C\d+", h[3])
        if led and not used:
            fail.append(f"{h[0]} doesn't say which claims it rests on")
        for c in used:
            if c not in led:
                fail.append(f"{h[0]} rests on {c}, which isn't in the ledger")
            elif led[c][0] != "supported":
                (review if led[c][0] == "weak" else fail).append(f"{h[0]} rests on {c}, which is {led[c][0]}")

    post = chain.section(text, 4)
    placed = list(dict.fromkeys(re.findall(r"\[(M\d+)\b", post)))
    # the cover and the social image are used outside the post
    also = set(re.findall(r"\bM\d+\b", chain.section(text, 3)))
    fail += [f"{x} is placed in the post but has no entry in section 5" for x in placed if x not in med]
    fail += [f"{x} has an entry in section 5 but isn't in the post, the cover or the social text" for x in med if x not in placed and x not in also]
    if len(placed) > 1 and [x for x in med if x in placed] != placed:
        review.append("section 5 isn't in the order of the post")
    if not med:
        review.append("no media at all; is it right for this story?")
    for k, (head, f) in med.items():
        build = TO_BUILD.search(head)
        p = re.search(r"`([^`]+)`", head)
        if not build:
            if not p:
                fail.append(f"{k}: no path between `backticks` in its title, and it isn't marked 'to build'")
            elif not (folder / p[1]).is_file() and "!/" not in p[1] and not p[1].startswith("http"):
                fail.append(f"{k}: {p[1]} isn't in the folder")
            elif "GPS" in look(folder / p[1]):
                review.append(f"{k}: {p[1]} carries GPS coordinates; does 'before uploading' say what to do with them?")
        elif st != "not ready":
            fail.append(f"{k} isn't built yet, so the status can't be '{st}'")
        for x in FIELDS:
            if not re.sub(r"[\W_]", "", f.get(x, "")):
                fail.append(f"{k}: {x} is missing")
        alt, cap = f.get("alt text", ""), f.get("caption", "")
        if alt and chain.norm(alt) == chain.norm(cap):
            fail.append(f"{k}: the alt text repeats the caption")
        if len(alt) > 250:
            review.append(f"{k}: alt text of {len(alt)} characters; about 200 is enough")
        if re.match(r"(?i)(?:una? )?(?:imagen|foto(?:graf[ií]a)?|image|photo|picture)\b (?:de|of|del|donde|que)\b", alt):
            review.append(f"{k}: the alt text starts with 'photo of'; the screen reader already says it")
    for l in PENDING.sub("", chain.section(text, 3)).splitlines():
        c = cells(l) if l.strip().startswith("|") else [""]
        if re.match(r"(?i)\W*(seo title|t[ií]tulo seo)", c[0]) and len(c[1]) > 60:
            review.append(f"SEO title of {len(c[1])} characters (60)")
        if re.match(r"(?i)\W*(seo description|descripci[oó]n seo)", c[0]) and len(c[1]) > 155:
            review.append(f"SEO description of {len(c[1])} characters (155)")
    if heads and chain.norm(lines[0]) not in map(lambda c: chain.norm(c[1]), heads):
        review.append("the title of the file isn't one of the headlines")

    words = [f"{m[0]} ({w})" for w, l in seen for m in WORDS.finditer(PENDING.sub(" ", l))]
    if words:
        review.append("quantities written in words, which this script can't compare; is each one still right? " + ", ".join(words))
    nseen = f" {chain.norm(' '.join(l for _, l in seen))} "
    for e in interviews.held(folder):
        if not interviews.FREE.match(e[5]):
            who = [w for w in re.findall(r"[A-ZÁÉÍÓÚÑ][\wáéíóúñü-]{2,}(?:\s+[A-ZÁÉÍÓÚÑ][\wáéíóúñü-]{2,})+", e[1]) if f" {chain.norm(w)} " in nseen]
            review.append(f"{e[0]} is {e[5]}: does anything in the post, captions or sources give this person away?" + (f" The post has the name {', '.join(who)}" if who else ""))
    for pat, why in ((r"[\w.+-]+@[\w-]+\.\w+", "email"), (r"(?<!\d)3\d{2}[ .-]?\d{3}[ .-]?\d{4}(?!\d)", "phone number"), (r"(?i)\b(c\.?\s?c\.?|c[eé]dula)\s*(n[o.º°]*\s*)?\d[\d.]{5,}", "ID number")):
        review += [f"{w}: possible {why}" for w, l in seen if re.search(pat, l)]

    opened = [l.strip() for l in chain.section(text, 1).splitlines() if re.match(r"\s*[-*] \[ \]", l)]
    marks = [(w, x) for w, l in seen + [(k + " rights", v[1].get("rights and consent", "")) for k, v in med.items()] for x in PENDING.findall(l)]
    if st in ("ready", "published"):
        block = fail if st == "ready" else review
        if fc is None:
            block.append(f"the status is '{st}' but there is no {FACTCHECK}")
        else:
            block += [f"the status is '{st}' but {x.strip()}" for x in stale(folder, draft, fc)]
            if answer(fc)[1]:
                block.append(f"the status is '{st}' but {FACTCHECK} says: {answer(fc)[0][:120]}")
        block += [f"the status is '{st}' but this is still open: {x[:140]}" for x in opened]
        block += [f"the status is '{st}' but {w} has {x}" for w, x in marks]
        block += [f"the status is '{st}' but {c} is still pending in section 7" for c, r in rows.items() if which(HOW, r[3]) == "pending"]
    elif st == "not ready" and not opened:
        fail.append("the status is 'not ready' but section 1 has no open item that says why (- [ ] G1 ...)")

    old = read(folder / NAME)
    log = chain.section(text, 8)
    for x in (changes(folder, old) or []) if RECORD.search(old) else []:
        m = re.match(r"(?:NEW|CHANGED|REMOVED) (?:FILE|MEDIA): (.+?)(?: \(the draft hasn't seen it\))?$|(\S+\.md) IS NEW|(?:NEW )?CLAIM (C\d+)", x)
        name = next((g for g in m.groups() if g), None) if m else None
        if name and not re.search(rf"(?<![\w/]){re.escape(name)}(?!\w)", log):
            fail.append(f"section 8 doesn't say what this changed, even if nothing: {x[:160]}")

    words = len(re.findall(r"\w+", re.sub(r"\[[^\]]*\]|[#*>`]", " ", post)))
    print(f"STATUS: {st}. {len(heads)} headlines, {len(med)} media pieces, {len(rows)} of {len(led)} claims, {len(opened)} open items, {len(marks)} pending marks, {words} words in section 4")
    for t, l in (("FAILURES", fail), ("TO REVIEW", review)):
        print(f"{t}: {len(l)}")
        for x in l:
            print("  - " + x)
    return 1 if fail else 0


def stamp(folder):
    f = folder / NAME
    body = RECORD.sub("\n", read(f)).rstrip()
    own = [f"own {h8(l.strip())}" for l in dict.fromkeys(body.splitlines()) if l.strip()]
    snap = snapshot(folder)
    f.write_text(f"{body}\n\n<!-- investigation-publish record: what this was built from. Don't edit; the next run uses it.\n"
                 f"date: {datetime.date.today()}\n" + "\n".join(snap + own) + "\n-->\n", "utf-8")
    print(f"recorded {sum(l.startswith('file ') for l in snap)} files, {sum(l.startswith('claim ') for l in snap)} claims and the draft in {NAME}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["status", "check", "stamp"])
    ap.add_argument("folder")
    a = ap.parse_args()
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)      # "| head" is fine
    root = Path(a.folder).resolve()
    if not root.is_dir():
        sys.exit(f"not a folder: {root}")
    if a.cmd != "status":
        for x in (NAME, DRAFT):
            if not (root / x).is_file():
                sys.exit(f"missing: {x}")
    sys.exit({"status": status, "check": check, "stamp": stamp}[a.cmd](root))
