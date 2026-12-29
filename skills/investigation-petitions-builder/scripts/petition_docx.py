"""Builds the Word files of the drafts in section 4, by filling assets/plantilla-derecho-de-peticion.docx.
Used by request_tools.py docx. Standard library only.
Each petition goes to its own folder, derechos_de_peticion/<INSTITUTION>/<D#_nueva_subject>/, with copies of its annexes in anexos/. An existing petition is never overwritten or duplicated."""
import datetime as dt, hashlib, re, shutil, unicodedata, zipfile
from pathlib import Path
from xml.sax.saxutils import escape

TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "plantilla-derecho-de-peticion.docx"
MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
FIELDS = {"entidad": "entity", "ref": "ref", "introducción": "intro", "título": "title", "petición": "body", "fundamentos": "law", "anexos": "annexes"}
FIELD = re.compile(r"^\*\*(Entidad|Ref|Introducción|Título|Petición|Fundamentos|Anexos):\*\*[ \t]*(.*)$", re.I)
PETITIONS = "derechos_de_peticion"
DIRECTORY = Path(__file__).resolve().parent.parent / "references" / "bogota-te-escucha.md"
CLAUSE = "hago uso de mi derecho fundamental de petición"
STOP = set("de del la las los el y e a s p sa sas esp bogota d c dc distrito capital colombia".split())


def norm(s):
    s = "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", s).split())


def drafts(section):
    """[{id, kind, short, refs, entity, ref, intro, title, body, law, annexes}] from the ### D# blocks"""
    out = []
    for m in re.finditer(r"^### (D\d+)\s*·\s*([^\n]*)\n(.*?)(?=^###? |\Z)", section, re.M | re.S):
        head = [x.strip() for x in m[2].split("·")]
        d = {"id": m[1], "kind": head[0], "short": head[1] if len(head) > 1 else "", "refs": re.findall(r"\bP\d{2,}(?=\b|\.)", m[2]),
             "span": m.span(), **{v: [] for v in FIELDS.values()}}
        at = None
        for l in m[3].splitlines():
            f = FIELD.match(l.strip())
            if f:
                at = FIELDS[f[1].lower()]
                if f[2].strip():
                    d[at].append(f[2].strip())
            elif at and l.strip() and not l.strip().startswith("```"):
                d[at].append(re.sub(r"^[-*]\s+", "", l.strip()))
        for k in ("entity", "ref", "intro", "title"):
            d[k] = " ".join(d[k])
        out.append(d)
    return out


def core(s):
    """The words that tell one entity from another, in order and with a space at each end. Not STOP: here "Bogotá" and "Capital" do count"""
    s = re.split(r"\s-|\(", s)[0]
    return " " + " ".join(w for w in norm(s).split() if w not in LINKS) + " "


LINKS = set("de del la las los el y e a s p sa sas eps esp ese d c dc eaab".split())
_directory = None


def directory():
    """[{name, short, keys}] of the entities in Bogotá te escucha, from the first table of references/bogota-te-escucha.md"""
    global _directory
    if _directory is None:
        text = DIRECTORY.read_text("utf-8") if DIRECTORY.exists() else ""
        rows = [[c.strip() for c in l.strip().strip("|").split("|")] for l in text.splitlines() if re.match(r"\| \d+ \|", l)]
        _directory = [{"name": r[1], "short": r[2], "acronyms": {norm(x) for x in [r[2], *r[3].split(";")] if x.strip()},
                       "keys": {core(x) for x in [r[1], *r[3].split(";")] if len(core(x).split()) > 1}} for r in rows]
    return _directory


def named(text):
    """Entities of the directory whose name is written in the text. "Sur Occidente" doesn't count as "Sur" too"""
    t = " " + " ".join(w for w in norm(text).split() if w not in LINKS) + " "
    hits = [(k, x["name"]) for x in directory() for k in x["keys"] if k in t]
    return {n for k, n in hits if not any(k != j and k in j for j, _ in hits)}


def portal(d):
    """(entity of the directory or None, warning). The name in the letter decides; the short name, if the letter doesn't say"""
    by_name = named(d["entity"])
    by_short = next((x for x in directory() if norm(d["short"]) in x["acronyms"]), None)
    if re.search(r"\balcaldia local\b|\bfondo desarrollo local\b", " ".join(w for w in norm(d["entity"] + " " + d["short"]).split() if w not in LINKS)):
        return next((x for x in directory() if x["short"] == "SDG"), None), ""
    if len(by_name) == 1:
        x = next(x for x in directory() if x["name"] in by_name)
        clash = by_short and by_short is not x
        return x, f"the title says {d['short']}, which is {by_short['name']}, but Entidad says {x['name']}" if clash else ""
    alone = core(d["entity"])                    # names of a single word, such as Vanti or Concejo
    return by_short or next((x for x in directory() if alone.strip() and alone in {core(x["name"]), *map(core, x["acronyms"])}), None), ""


def same_entity(d, text):
    """Is this entity the addressee? Looks only at the head of the document."""
    here, own = named(text[:900]), named(d["entity"])
    if own and here and not own & here:         # Subred Sur and Subred Norte share almost every word, and aren't the same entity
        return False
    head = set(norm(text[:900]).split())
    want = [w for w in norm(d["entity"]).split() if w not in STOP]
    return (len(d["short"]) > 1 and " " not in d["short"] and norm(d["short"]) in head) or \
        bool(want) and sum(w in head for w in want) / len(want) >= 0.75


def overlap(items, text):
    """How much of the requests is already in the text (4-word sequences)"""
    t = f" {norm(text)} "
    grams = [" ".join(w[i:i + 4]) for x in items for w in [norm(re.sub(r"^\d+[.)]\s*", "", x)).split()] for i in range(max(1, len(w) - 3))]
    grams = [g for g in grams if g]
    return sum(f" {g} " in t for g in grams) / len(grams) if grams else 0


def matches(d, text):
    """Does the Word file still say everything the draft says, word for word?"""
    t = f" {norm(text)} "
    return all(f" {norm(re.sub(r'^(?:[0-9]+[.)]|[a-z][)]) +', '', x))} " in t for x in d["body"] + [annex_text(a) for a in d["annexes"]] if norm(x))


def home(folder, d):
    """Folder of the institution: derechos_de_peticion/JBB. If it exists with other capitals, accents or underscores, that one"""
    want = " ".join(re.sub(r"[^\w .-]", " ", d["short"] or d["entity"]).split())[:60].strip(" .") or d["id"]
    top = folder / PETITIONS
    return next((p for p in sorted(top.iterdir()) if p.is_dir() and flat(p.name) == flat(want)), top / want) if top.is_dir() else top / want


def flat(s):
    return norm(s.replace("_", " "))


def place(folder, d):
    """Folder of this letter: derechos_de_peticion/JBB/D3_nueva_contratos, or D4_sigue-P03_contratos if it follows a petition.
    The subject comes from the title, or else from Ref"""
    words = lambda s: [w for w in flat(s).split() if w not in STOP | {"derecho", "peticion"}]
    return home(folder, d) / "_".join([d["id"], "-".join(["sigue", *dict.fromkeys(d["refs"])]) if d["refs"] else "nueva", "-".join((words(d["kind"]) or words(d["ref"]))[:6])[:50].strip("-") or "peticion"])


def at_home(folder, d, here):
    """Is this Word file still in a folder of its institution? Also in one in the root, where they were made before"""
    return flat(home(folder, d).name) in {flat(x) for x in here.relative_to(folder).parts[:-1]}


def name(d):
    """peticion.docx, or recurso-insistencia.docx, requerimiento.docx..."""
    words = [w for w in norm(d["kind"]).split() if w not in STOP]
    return ("peticion" if not words or "peticion" in words else "-".join(words)[:60]) + ".docx"


PATH = re.compile(r"\s*(?:→|->|:)?\s*`([^`]+)`")


def annex_text(x):
    """What the petition says: the description and the file name, without our path"""
    return PATH.sub(lambda m: f" ({m[1].rsplit('/', 1)[-1]})", x)


def copy_annexes(d, folder, where, inside):
    """Copy the files named in Anexos to anexos/, beside the petition. No annexes, no folder. -> (copied, problems)
    `inside` gives the extracted file of what is in a ZIP or an email."""
    done, bad = [], []
    for item in d["annexes"]:
        paths = PATH.findall(item)
        if not paths:
            if not re.match(r"(?i)^\W*(ninguno|none|no aplica)", item):
                bad.append(f"no file given for the annex '{item[:70]}'")
            continue
        for x in paths:
            src = Path(inside[x]) if x in inside else folder / x
            if x not in inside and folder.resolve() not in src.resolve().parents or not src.is_file():
                bad.append(f"the annex isn't in the folder: {x}")
                continue
            to, n, h = where / "anexos" / x.rsplit("/", 1)[-1], 2, hashlib.sha256(src.read_bytes()).digest()
            stem = to
            while to.exists() and hashlib.sha256(to.read_bytes()).digest() != h:
                to, n = stem.with_name(f"{stem.stem}-{n}{stem.suffix}"), n + 1
            if not to.exists():
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, to)
                done.append(to.relative_to(folder).as_posix())
    return done, bad


def runs(text, bold=False):
    rpr = lambda b, hl: ('<w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/>' + ("<w:b/>" if b else "") + '<w:color w:val="000000"/><w:sz w:val="24"/><w:szCs w:val="24"/>'
                         + ('<w:highlight w:val="yellow"/>' if hl else "") + '<w:lang w:val="es-CO"/></w:rPr>')
    out = []
    for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", text.replace("`", ""))):
        for x in re.split(r"(\[[^\]]+\])", part):          # marks still to be filled in are highlighted
            if x:
                out.append(f'<w:r>{rpr(bold or i % 2 == 1, bool(re.match(r"\[[A-ZÁÉÍÓÚÑ]{3}", x)))}<w:t xml:space="preserve">{escape(x)}</w:t></w:r>')
    return "".join(out)


def para(text, before=0):
    n = re.match(r"(\d+[.)]|[a-z]\))\s+", text)
    ind = '<w:ind w:left="425" w:hanging="425"/>' if n else ""
    if n:
        text = n[1] + "\t" + text[n.end():]
    x = runs(text).replace("\t", '</w:t><w:tab/><w:t xml:space="preserve">')
    return ('<w:p><w:pPr><w:pStyle w:val="Normal"/>' + ('<w:tabs><w:tab w:val="left" w:pos="425"/></w:tabs>' if n else "")
            + f'<w:spacing w:before="{before}" w:after="160" w:line="276" w:lineRule="auto"/>{ind}<w:jc w:val="both"/></w:pPr>{x}</w:p>')


def build(d, out, today):
    """Fill the template. The person's data, the legal grounds, the closing and the signature stay as they are in it."""
    with zipfile.ZipFile(TEMPLATE) as z:
        parts = [(i.filename, z.read(i)) for i in z.infolist() if not i.is_dir()]
    doc = dict(parts)["word/document.xml"].decode("utf-8")

    def swap(old, new, plain=True):
        nonlocal doc
        if doc.count(old) != 1:
            raise SystemExit(f"the template must contain '{old}' exactly once, and it appears {doc.count(old)} times")
        doc = doc.replace(old, escape(new) if plain else new)

    def paragraph(mark):
        """(start, end) of the paragraph that contains the mark"""
        i = doc.index(mark)
        return max(doc.rfind("<w:p>", 0, i), doc.rfind("<w:p ", 0, i)), doc.index("</w:p>", i) + 6

    swap("[DATE]", f"{today.day} de {MONTHS[today.month - 1]} de {today.year}")
    swap("[INSTITUTION]", d["entity"])
    if d["ref"]:
        swap("Ref: Derecho de Petición", "Ref: " + d["ref"])
    if d["intro"]:
        swap(CLAUSE, d["intro"].rstrip(".,"))
    if d["title"]:
        swap(">PETICIÓN<", f">{escape(d['title'].upper())}<", False)
    for mark, items in (("[REQUEST]", d["body"]), ("[ANEXOS]", [annex_text(x) for x in d["annexes"]] or ["Ninguno."])):
        a, b = paragraph(mark)
        doc = doc[:a] + "".join(para(x, 160 if mark == "[ANEXOS]" and not i else 0) for i, x in enumerate(items)) + doc[b:]
    if d["law"]:                                            # added after the grounds of the template, which are 1 to 3
        last = paragraph("3. Ley 1755 de 2015")[1]
        extra = "".join(para(f"{n}. " + re.sub(r"^\d+[.)]\s*", "", x)) for n, x in enumerate(d["law"], 4))
        doc = doc[:last] + '<w:p><w:pPr><w:spacing w:before="0" w:after="0"/></w:pPr></w:p>' + extra + doc[last:]
    # keep the signature with the name, and each title with its text
    a, b = doc.rindex("<w:p>", 0, doc.index("Agradezco su oportuna")), paragraph("CC. ")[0]
    keep = lambda x: re.sub(r'(<w:pStyle w:val="Normal(?:Web)?"/>)(?!<w:keepNext/>)', r"\1<w:keepNext/>", x)
    doc = doc[:a] + keep(doc[a:b]) + doc[b:]
    for t in ("FUNDAMENTOS DE LA PETICIÓN", ">ANEXOS<", "NOTIFICACIONES"):
        a, b = paragraph(t)
        doc = doc[:a] + keep(doc[a:b]) + doc[b:]
    end = paragraph("CC. ")[1]                               # the template's empty last lines would add a blank page
    doc = doc[:end] + re.sub(r"<w:p[ >](?:(?!</w:p>|<w:t[ >]|<w:drawing|<w:sectPr).)*</w:p>", "", doc[end:], flags=re.S)
    who = re.search(r"Juan Camilo[^<]*|(?<=<w:t>)[^<]+(?=</w:t></w:r></w:p>\s*<w:p>(?:(?!</w:p>).)*CC\. )", doc)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "x", zipfile.ZIP_DEFLATED) as z:      # "x": fails rather than overwriting
        for f, data in parts:
            if f == "word/document.xml":
                data = doc.encode("utf-8")
            elif f == "docProps/core.xml":
                t = data.decode("utf-8")
                t = re.sub(r"(<dc:creator>)[^<]*", rf"\g<1>{who[0].strip() if who else ''}", t)
                t = re.sub(r"(<dcterms:(?:created|modified)[^>]*>)[^<]*", rf"\g<1>{now}", t)
                t = re.sub(r"(<dc:title>)[^<]*", lambda m: m[1] + escape(d["ref"] or "Derecho de Petición"), t)
                t = re.sub(r"<cp:keywords>.*?</cp:keywords>|<cp:keywords/>", "", t)
                data = t.replace("</cp:coreProperties>", f"<cp:keywords>investigation-petitions {d['id']}</cp:keywords></cp:coreProperties>").encode("utf-8")
            z.writestr(f, data)
    return [x for x in re.findall(r"\[[A-ZÁÉÍÓÚÑ]{3}[^\]]*\]", " ".join([d["entity"], d["ref"], d["intro"], *d["body"], *d["law"], *d["annexes"]]))]
