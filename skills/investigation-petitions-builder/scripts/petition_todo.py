"""Keeps derechos_de_peticion/TODO.md: the checklist of the letters, one line per petition, ticked when it was filed.
The same file is in investigation-petitions-builder and investigation-petitions-tracker. Standard library only.

It is a working file, never a source. Deadlines and verdicts stay in PETITIONS.md.
What this writes: the counts of the header and, in each line, the box, the number, the path, the annexes, "Sigue a", "Radicado", "falta la constancia" and one status note.
Everything else was written by the journalist and stays. A box is never unticked: ticked by hand, it is the journalist saying that it was filed.
"""
import re
from pathlib import Path

import petition_files
from petition_common import STATUS, norm, petitions, section, word

TOP, REPLIES = "derechos_de_peticion", "respuestas_de_entidades"
FILE = f"{TOP}/TODO.md"
SEVERAL, OTHERS, LOCAL = GROUPS = ("Entidades con varias peticiones", "Otras entidades", "Alcaldías locales")
NAMES = """## Cómo se nombran las carpetas

`entidad/P##_nueva_tema/` o `entidad/P##_sigue-P##_tema/`

- `P##` es el número de la petición en `PETITIONS.md`. Una carta sin número todavía lleva el de su borrador (`D7`) y cambia al radicarse.
- `nueva`: tema nuevo. `sigue-P03`: la propia carta dice que continúa la petición P03.
- Dentro de cada carpeta: `peticion.docx`, `peticion.pdf`, `constancia-<radicado>.png` y `anexos/`.
- La respuesta va en `respuestas_de_entidades/entidad/P##_<radicado>_tema/`. Ese radicado es el de la petición, no el de la respuesta."""
# The example starts with backticks so that LINE never takes it for a petition
ITEMS = """## Cómo se escribe cada petición

``- [ ] **Entidad · ID — tema** (`entidad/ID_nueva_tema/`, N anexos). Notas``

- Casilla: `[ ]` sin radicar, `[X]` radicada.
- `ID`: `D##` mientras es borrador; `P##`, el de `PETITIONS.md`, al radicarse. Son series distintas: `D13` y `P13` no son la misma carta.
- `tema`: en pocas palabras y con tildes.
- Anexos: `1 anexo`, `N anexos` o `sin anexos`.
- Notas, si aplican: `Sigue a P03`, `Radicado <número>`, `Falta la constancia` y lo que respondió la entidad."""
FOLDER = re.compile(r"(P\d{2,}|D\d+)_(?:(?:nueva|sigue((?:-P\d{2,})+))(?:_|$))?(.*)")
LINE = re.compile(r"- \[([ xX])\] \*\*(.+?)\*\* \(`([^`]+)`(?:, ([^)]*))?\)\.?[ \t]*(.*)")
HEAD = re.compile(r"Seguimiento de \*\*\d+ derechos? de petición\*\*[^\n:]*: (?:\*\*)?(\d+)[^\n]*?radicados?(?:\*\*)? y (?:\*\*)?(\d+) sin radicar(?:\*\*)?(?P<more> \([^)\n]*\))?\.?|Todavía no hay cartas escritas\.")
PROOF = re.compile(r"(?i)constancia|proof|radica|acuse|comprobante")
CHILD = r"\((?:from|de|viene de)\s+(P\d{2,})\)"
CHANNEL = "No está en Bogotá te escucha: se radica por su propio canal"
MOVED = r"trasladada(?: en parte)? a [^.;]+? \(P\d{2,}\)(?:(?:, | y )[^.;]+? \(P\d{2,}\))*"
NOTE = rf"(?:Respondida(?: en parte)?|Negada|Cerrada|Vencida sin respuesta|Prórroga|Piden aclaración)(?:; {MOVED})?|T{MOVED[1:]}"


def read(p):
    return p.read_text("utf-8-sig") if p and p.is_file() else ""


def join(xs):
    return ", ".join(xs[:-1]) + " y " + xs[-1] if len(xs) > 1 else "".join(xs)


def local(name):
    return bool(re.match(r"alcaldia\b", norm(name.replace("_", " "))))


def drafts(folder):
    """{D#: {short, entity, file, channel}} from section 4 of REQUESTS.md"""
    out = {}
    for m in re.finditer(r"^### (D\d+)\s*·\s*([^\n]*)\n(.*?)(?=^###? |\Z)", section(read(petition_files.requests(folder)), 4), re.M | re.S):
        head = [x.strip() for x in m[2].split("·")]
        get = lambda rx: (re.search(rx, m[3], re.M) or [None, ""])[1].strip()
        out[m[1]] = {"short": re.sub(r"\s*\(.*", "", head[1]) if len(head) > 1 else "", "entity": get(r"^\*\*Entidad:\*\*(.*)$"),
                     "file": get(r"^- Documento?: `([^`]+)`"), "portal": bool(re.search(r"^- (?:Radicar en|File at): Bogotá te escucha", m[3], re.M))}
    return out


def letters(folder):
    """One dict per letter folder: derechos_de_peticion/<entity>/<P##_nueva_subject>/"""
    folder, out, odd = Path(folder), [], []
    top = folder / TOP
    rows = [r for r in petitions(read(petition_files.tracker(folder))) if len(r) == 9]
    ds = drafts(folder)
    for inst in sorted((p for p in top.iterdir() if p.is_dir() and not p.name.startswith(".")), key=lambda p: norm(p.name.replace("_", " "))) if top.is_dir() else []:
        for d in sorted((p for p in inst.iterdir() if p.is_dir()), key=lambda p: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", p.name)]):
            files = [p for p in d.iterdir() if p.is_file() and not p.name.startswith((".", "~$"))]
            if not any(p.suffix.lower() in (".docx", ".pdf") for p in files):
                continue
            m = FOLDER.fullmatch(d.name)
            if not m:
                odd.append(f"{inst.name}/{d.name}/")
                continue
            rel = f"{inst.name}/{d.name}/"
            row = next((r for r in rows if f"`{TOP}/{rel}" in r[8]), None) or next((r for r in rows if r[0] == m[1]), None)
            mark = next((x for x in (petition_files.marker(p) for p in files if p.suffix.lower() == ".docx") if x), None)
            draft = next((x for x in ds.values() if x["file"].startswith(f"{TOP}/{rel}")), None) or ds.get(m[1] if m[1][0] == "D" else mark or "", {})
            filed = bool(row) and word(row[6], STATUS) != "unfiled"
            annexes = d / "anexos"
            out.append({"id": m[1], "path": rel, "inst": inst.name, "tail": d.name[len(m[1]):], "follows": re.findall(r"P\d{2,}", m[2] or ""), "slug": m[3].replace("-", " ").replace("_", " ").strip(),
                        "annexes": sum(p.is_file() and not p.name.startswith(".") for p in annexes.rglob("*")) if annexes.is_dir() else 0,
                        "mark": mark, "row": row, "filed": filed, "draft": draft, "note": note(row, rows) if filed else "",
                        "number": re.sub(r"\[.*?\]", "", row[2]).strip("` —-") if filed else "",
                        "proof": any(PROOF.search(p.name) for p in files) or bool(row) and any(PROOF.search(x.rsplit("/", 1)[-1]) for x in re.findall(r"`([^`]+)`", row[8]))})
    return out, odd


def note(row, rows):
    """What happened after it was filed, in a few words"""
    st = word(row[6], STATUS)
    kids = [f"{re.sub(r'[ ]*[(].*', '', r[1])} ({r[0]})" for r in rows if row[0] in re.findall(CHILD, r[1])]
    x = {"full": "Respondida", "part": "Respondida en parte", "refused": "Negada", "closed": "Cerrada", "overdue": "Vencida sin respuesta"}.get(st, "")
    if st == "term":
        x = "Piden aclaración" if re.search(r"(?i)suspend", row[5]) else "Prórroga" if re.search(r"(?i)exten|pr[oó]rrog", row[5]) else ""
    if kids:
        gone = f"trasladada{'' if st == 'moved' else ' en parte'} a {join(kids)}"
        x = f"{x}; {gone}" if x else gone[0].upper() + gone[1:]
    return x


def entity(x):
    """Name of the entity for a new line"""
    full = re.split(r"\s+[-–(]|,", x["draft"].get("entity", ""))[0].strip()
    short = x["draft"].get("short", "")
    if local(x["inst"]) and local(full):
        return full
    if short:
        return short if short.isupper() else full or short
    if x["row"]:
        return re.sub(r"\s*\(.*", "", x["row"][1])
    plain = x["inst"].replace("_", " ")
    return plain if plain != plain.lower() else plain.upper() if len(plain) < 7 else plain.capitalize()


def tail(x, old, new):
    """The sentences after the parenthesis: the journalist's stay, ours are written again"""
    keep, at = [], None                             # `at`: where our sentences were, so that they don't move
    for s in re.split(r"\.\s+|\.$", old):
        s = s.strip()
        if not s or x["follows"] and re.fullmatch(r"Sigue a P[\dP, y]+", s):
            continue
        if x["filed"] and (re.fullmatch(rf"(?i:radicado) \S+(?:; falta la constancia)?|(?i:falta la constancia)|{NOTE}", s) or s == CHANNEL):
            at = len(keep) if at is None else at
            continue
        keep.append(s)
    if new and not x["filed"] and x["draft"] and not x["draft"]["portal"]:
        keep.append(CHANNEL)
    out = []
    if x["filed"]:
        lack = "" if x["proof"] else "falta la constancia"
        out += [f"Radicado {x['number']}" + (f"; {lack}" if lack else "")] if x["number"] else [lack.capitalize()] if lack else []
        out += [x["note"]] if x["note"] else []
    at = len(keep) if at is None else at
    text = ". ".join([f"Sigue a {join(x['follows'])}"] * bool(x["follows"]) + keep[:at] + out + keep[at:])
    return old if text.rstrip(".") == old.strip().rstrip(".") else text


def line(x, old=None, subject=False):
    box, label, _, inside, rest = LINE.fullmatch(old).groups() if old else (" ", f"{entity(x)} · {x['id']}", "", None, "")
    if old:
        label = re.sub(r"(?<=· )[PD]\d+\b", x["id"], label, count=1) if re.search(r"· [PD]\d+\b", label) else f"{label} · {x['id']}"
    if subject and "—" not in label and x["slug"]:
        label += f" — {x['slug']}"
    n = x["annexes"]
    count = f"{n} anexo{'s' * (n != 1)}" if n else "sin anexos"
    if inside and not re.fullmatch(r"\d+ anexos?|sin anexos", inside):       # the journalist wrote something else there
        count = inside
    rest = tail(x, rest, not old)
    return f"- [{'X' if box == ' ' and x['filed'] else box}] **{label}** (`{x['path']}`, {count})" + (f". {rest}" if rest else "")


def title(folder):
    for p in (Path(folder) / "PLAN.md", petition_files.requests(folder), petition_files.tracker(folder)):
        m = re.search(r"^# [^:\n]+: *(.+)$", read(p), re.M)
        if m:
            return m[1].strip()
    return Path(folder).resolve().name


def earlier(folder, xs):
    """Replies to petitions that have no letter in the list"""
    top = Path(folder) / REPLIES
    ids = sorted({m[1] for p in (top.glob("*/*") if top.is_dir() else []) if p.is_dir() for m in [re.match(r"(P\d{2,})_", p.name)] if m} - {x["id"] for x in xs})
    if not ids:
        return ""
    run = len(ids) > 2 and int(ids[-1][1:]) - int(ids[0][1:]) == len(ids) - 1
    return f" Allí está{'n' * (len(ids) > 1)} {f'{ids[0]} a {ids[-1]}' if run else join(ids)}, anterior{'es' * (len(ids) > 1)} a esta lista."


def header(done, left):
    n = done + left
    s = lambda k: "s" * (k != 1)
    return f"Seguimiento de **{n} derecho{s(n)} de petición** con sus anexos: **{done} radicado{s(done)}** y **{left} sin radicar**." if n else "Todavía no hay cartas escritas."


def build(folder):
    """(current text or None, new text, what changes, what only a person can settle)"""
    folder = Path(folder)
    old = read(folder / FILE) if (folder / FILE).is_file() else None
    xs, odd = letters(folder)
    ch, warn = [], [f"{x}: its name has no number, so it isn't in the list" for x in odd]
    t = old if old is not None else f"# TODO — Radicación de derechos de petición ({title(folder)})\n\n{header(0, 0)} Los plazos y las respuestas están en `PETITIONS.md`.\n\n{NAMES}{earlier(folder, xs)}\n\n{ITEMS}\n"
    heading = lambda s: re.search(rf"^{re.escape(s.splitlines()[0])}[ \t]*$", t, re.M)
    if not heading(ITEMS):                          # a list made before this section existed. If it is there, it is the journalist's
        a = heading(NAMES)
        nxt = re.compile(r"^## ", re.M).search(t, a.end() if a else 0)
        i = nxt.start() if nxt else len(t)
        t = f"{t[:i].rstrip()}\n\n{ITEMS}\n\n{t[i:]}"
        ch.append(f"section added: «{ITEMS.splitlines()[0][3:]}»")
    # blocks: each line of the file, and the items together with what is indented under them
    blocks = []
    for l in t.rstrip("\n").split("\n"):
        if blocks and LINE.fullmatch(blocks[-1].split("\n")[0]) and re.match(r"[ \t]+\S", l):
            blocks[-1] += "\n" + l
        else:
            blocks.append(l)
    first = lambda b: b.split("\n")[0]
    items = {i: LINE.fullmatch(first(b)) for i, b in enumerate(blocks) if LINE.fullmatch(first(b))}
    paths = {x["path"] for x in xs}
    ident = lambda m: (re.search(r"· ([PD]\d+)\b", m[2]) or [None, None])[1]
    at, free = {}, dict(items)
    clean = lambda m: m[3].strip("/") + "/"
    orphan = lambda m: clean(m) not in paths
    split = lambda p: (p.split("/")[0], re.sub(r"^[PD]\d+", "", p.strip("/").split("/")[-1]))
    for test in (lambda x, m: clean(m) == x["path"],
                 lambda x, m: orphan(m) and ident(m) == x["id"],
                 lambda x, m: orphan(m) and split(clean(m)) == (x["inst"], x["tail"]),
                 lambda x, m: orphan(m) and x["mark"] and ident(m) == x["mark"] and clean(m).split("/")[0] == x["inst"]):
        for x in xs:
            if x["path"] not in at:
                i = next((i for i, m in free.items() if test(x, m)), None)
                if i is not None:
                    at[x["path"]] = i
                    del free[i]
    for m in free.values():
        warn.append(f"{m[2]}: its folder isn't there: {m[3]}")
    several = {x["inst"] for x in xs if sum(y["inst"] == x["inst"] for y in xs) > 1}
    group, heads = {}, {}
    now = None
    for i, b in enumerate(blocks):
        if b.startswith("## "):
            now = b[3:].strip()
            heads.setdefault(now, i)
        group[i] = now
    put = {g: [] for g in GROUPS}                  # new or moved items
    gone = set()
    for x in xs:
        i = at.get(x["path"])
        want = SEVERAL if x["inst"] in several else LOCAL if local(x["inst"]) else OTHERS
        if i is None:
            put[want].append((x["inst"], line(x, None, True)))
            ch.append(f"{x['id']} added: {x['path']}")
            if x["slug"]:
                warn.append(f"{x['id']}: its subject comes from the folder, '{x['slug']}'. Write it properly, with accents")
            continue
        was = first(blocks[i])
        move = want == SEVERAL and group[i] in (OTHERS, LOCAL)
        new = line(x, was, move)
        if new != was:
            ch.append(f"{x['id']}: {was}\n      -> {new}")
        blocks[i] = "\n".join([new] + blocks[i].split("\n")[1:])
        if move:
            put[want].append((x["inst"], blocks[i]))
            gone.add(i)
            ch.append(f"{x['id']} moved to «{SEVERAL}»")
    sect, order = {None: []}, [None]                # the file by sections, so that lines can be put at the end of theirs
    for i, b in enumerate(blocks):
        if b.startswith("## "):
            order.append(i)
            sect[i] = []
        if i not in gone:
            sect[order[-1]].append(b)
    out = [(blocks[k][3:].strip() if k is not None else None, sect[k]) for k in order]
    for n, g in enumerate(GROUPS):
        if not put[g]:
            continue
        if g not in heads:
            later = [k for k, (name, _) in enumerate(out) if name in GROUPS[n + 1:]]
            before = [k for k, (name, _) in enumerate(out) if name in GROUPS[:n]]
            out.insert(later[0] if later else before[-1] + 1 if before else len(out), (g, [f"## {g}", ""]))
        body = next(b for name, b in out if name == g)
        while len(body) > 2 and not body[-1].strip():
            body.pop()
        for inst, new in put[g]:
            same = [k for k, b in enumerate(body) if (m := LINE.fullmatch(first(b))) and m[3].split("/")[0] == inst]
            last = max((k for k, b in enumerate(body) if LINE.fullmatch(first(b))), default=len(body) - 1)
            body.insert((same[-1] if same else last) + 1, new)
    out = [(n, b) for n, b in out if not (n in GROUPS and any(group[i] == n for i in gone) and not "".join(b[1:]).strip())]
    text = "\n\n".join("\n".join(b).strip("\n") for _, b in out if "\n".join(b).strip()) + "\n"
    boxes = [m[1] != " " for l in text.splitlines() if (m := LINE.fullmatch(l))]
    done, left = sum(boxes), len(boxes) - sum(boxes)
    h = HEAD.search(text)
    if not h:
        a, _, b = text.partition("\n")
        text = f"{a}\n\n{header(done, left)}\n{b}"
        ch.append("header: the counts were missing")
    elif (int(h[1] or 0), int(h[2] or 0)) != (done, left) or (h[1] is None) != (not boxes):
        text = text[:h.start()] + header(done, left) + text[h.end():]
        if old is not None:
            ch.append(f"header: it said {h[1] or 0} filed and {h[2] or 0} not filed; there are {done} and {left}" + (f". Taken out, because it described the old count:{h['more']}" if h["more"] else ""))
    if old is not None and not ch:
        text = old                                  # nothing of ours changed: not a byte
    return old, text, ch, warn


def sync(folder):
    """Create the list, or bring it up to date"""
    old, text, ch, warn = build(folder)
    p = Path(folder) / FILE
    if old is None:
        p.parent.mkdir(exist_ok=True)
    if text != old:
        p.write_text(text, "utf-8")
    n = sum(bool(LINE.fullmatch(l)) for l in text.splitlines())
    print(f"TODO {'CREATED' if old is None else 'UPDATED' if ch else 'UP TO DATE'}: {FILE}, {n} letters")
    for x in ch if old is not None else []:
        print(f"  - {x}")
    for x in warn + ticked(folder):
        print(f"  LOOK: {x}")


def problems(folder):
    """What check must fail on"""
    old, _, ch, _ = build(folder)
    if old is None:
        return [f"{FILE} is missing: run todo"]
    return [f"{FILE} is out of date, run todo: {x}" for x in ch]


def warnings(folder):
    return [f"{FILE}: {x}" for x in build(folder)[3]] if (Path(folder) / FILE).is_file() else []


def ticked(folder):
    """Boxes ticked by hand: the journalist says that it was filed, and PETITIONS.md doesn't have it yet"""
    boxes = {m[3].strip("/") + "/" for l in read(Path(folder) / FILE).splitlines() if (m := LINE.fullmatch(l)) and m[1] != " "}
    return [f"{x['id']} is ticked and PETITIONS.md doesn't have it as filed: {TOP}/{x['path']}" + (" (there is a proof of filing in the folder)" if x["proof"] else " (no proof in the folder)")
            for x in letters(folder)[0] if x["path"] in boxes and not x["filed"]]
