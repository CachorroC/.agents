#!/usr/bin/env python3
"""Helper for the investigation-secop skill. Reading and judging is yours; this extracts, queries, computes and verifies.

  prepare   <folder> --work <dir> [--ocr]      extract every file, spot process and contract numbers, say what changed since the last run
  search    --text WORDS [--nit N] [--entity WORDS] [--year Y]     look for contracts in the SECOP open data
  fetch     <folder> (--contract CO1.PCCNTR.n | --process CO1.BDOS.n | --constancia 21-15-12242613)
                                               save what SECOP says today in <folder>/secop/ and compare it with the last copy
  additions <snapshot.json>                    turn the modification records into amounts added
  limit     --initial V --year Y --add Y:V ... additions as a share of the initial value, in minimum wages
  check     <folder> --work <dir>              arithmetic, numbers, quotes, sources and log of SECOP.md
  stamp     <folder> --work <dir>              last step: record what this run covered

fetch writes only in <folder>/secop/. stamp writes only the hidden block at the end of SECOP.md.
folder_tools.py, beside this file, is the reader of investigation-context.
"""
import argparse, datetime as dt, hashlib, json, re, signal, subprocess, sys, unicodedata, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import post_files as posts
import guide_files
REPORT = "SECOP.md"
OWN = {"plan.md", "investigation-plan.md", "context.md", "draft.md", "investigation-draft.md", "factcheck.md", "investigation-factcheck.md", "petitions.md", "investigation-petitions.md", "interviews.md", "fieldwork.md", "species.md", REPORT.lower()}  # never evidence
RECORD = re.compile(r"\n*<!-- investigation-secop record\b.*?-->\s*", re.S)
BASE = "https://www.datos.gov.co"
CO1 = re.compile(r"\bCO1\.(?:PCCNTR|BDOS|REQ|NTC|CTRMOD)\.\d+\b")
CONSTANCIA = re.compile(r"(?<![\d-])\d{2}-\d{1,2}-\d{5,9}(?![\d-])")
REF = re.compile(r"(?i)\b(?:contrato|convenio|proceso|licitaci[oó]n|adici[oó]n|pr[oó]rroga|otros[ií])\b[^\n]{0,45}?((?:[A-Z]{2,10}[- ])+(?:[A-Z]+[- ])*\d{1,5}(?:[- ](?:DE )?\d{4})|\d{1,5} de (?:19|20)\d{2}|\d-\d{2}-\d{5}-\d{3,5}-\d{4}|[A-Z]{2,10}(?:-[A-Z]{2,10})*-(?:19|20)\d{5,7}|(?:19|20)\d{6}(?!\d))")
SIGNS = {
    "previous studies": r"estudios? previos?|an[aá]lisis del sector|estudio de mercado",
    "terms": r"pliegos? de condiciones|invitaci[oó]n p[uú]blica|t[eé]rminos de referencia|adenda",
    "technical annex": r"anexo t[eé]cnico|ficha t[eé]cnica|especificaciones t[eé]cnicas",
    "bidders": r"proponentes?|informe de evaluaci[oó]n|acta de cierre|oferentes?",
    "award": r"adjudicaci[oó]n|adjudica(?:r|do|da)\b",
    "contract": r"cl[aá]usula|minuta|contrato de (?:obra|suministro|prestaci|interventor|consultor|compraventa)",
    "addition or change": r"otros[ií]|adici[oó]n (?:no|n[uú]mero|n[°º]|al|en valor)|pr[oó]rroga|modificatorio|\bcesi[oó]n",
    "supervision": r"supervisor|interventor[ií]a|ordenador(?:a)? del gasto",
    "delivery": r"acta de (?:recibo|entrega|inicio|liquidaci)|informe de (?:supervisi|interventor|ejecuci)|recibo a satisfacci",
    "species or planting": r"\bespecies?\b|material vegetal|siembra|plantaci[oó]n|individuos? (?:vegetales|arb[oó]reos)|vivero|jardiner[ií]a|sustrato"}
MARK = re.compile(r"\[(?:POR CONFIRMAR|FALTA|calc)[^\]]*\]", re.I)
QUOTE = re.compile(r"“([^”]+)”|«([^»]+)»")
MONEY = re.compile(r"\$\s?(\d{1,3}(?:[.,]\d{3})+|\d+)(?![.,]?\d)")
DEAD = r"(?i)cancel|reject|rechaz|draft|borrador|edici[oó]n|not approved|sin aprobar|pending|en tr[aá]mite|enviad|void|anulad"
SMMLV = {2008: 461500, 2009: 496900, 2010: 515000, 2011: 535600, 2012: 566700, 2013: 589500, 2014: 616000, 2015: 644350, 2016: 689455,
         2017: 737717, 2018: 781242, 2019: 828116, 2020: 877803, 2021: 908526, 2022: 1000000, 2023: 1160000, 2024: 1300000, 2025: 1423500, 2026: 1750905}

# name -> (dataset, column that joins, which key it takes). Checked against the portal on 2026-12-26
BY_CONTRACT = {"contrato": ("jbjy-vk9h", "id_contrato"), "adiciones": ("cb9c-h8sn", "id_contrato"), "modificaciones": ("u8cx-r425", "id_contrato"),
               "suspensiones": ("u99c-7mfm", "id_contrato"), "ejecucion": ("mfmm-jqmq", "identificadorcontrato"), "plan_de_pagos": ("uymx-8p3j", "id_del_contrato"),
               "facturas": ("ibyt-yi2f", "id_contrato"), "garantias": ("gjp9-cutm", "id_contrato"), "ubicaciones": ("gra4-pcp2", "id_contrato")}
OFFERS = {"ofertas_2023_2024": "b28v-edj8", "ofertas_2025_2026": "wi7w-2nvm"}
FILES2 = {"archivos_hasta_2021": "f8va-cf4m", "archivos_2022": "kgcd-kt7i", "archivos_2023": "3skv-9na7", "archivos_2024": "nbae-kzan",
          "archivos_2025": "h4m3-b4e2", "archivos_2026": "dmgg-8hin"}
FILES1 = {"archivos_hasta_2016": "74ni-nmpe", "archivos_2020_2022": "8kpz-m6cc", "archivos_2023_2027": "ps88-5e3v"}
PRIVATE = re.compile(r"cuenta|banco|telefono|tel_fono|fax|correo|celular|g_nero|sexo|domicilio|nacionalidad|direcci_n_grupo|identific\w*_representante|identific_repres|"
                     r"doc\w*_(?:representante|supervisor|ordenador)|documento_supervisor|usuario_|autor_|sustituto_")
VOLATILE = re.compile(r"ultima_actualizacion|fecha_de_carga|fecha_carga|visualizaciones|marca_de_tiempo|^:")
PERSON_ID = {"documento_proveedor", "nit_proveedor", "nit_del_proveedor", "nit_participante", "nit_del_proveedor_adjudicado", "identificacion_del_contratista", "num_doc_proponente"}


# the raw contracts table also publishes bank accounts and ID numbers, so ask only for what the trail needs
COLUMNS = {"jbjy-vk9h": "id_contrato,proceso_de_compra,referencia_del_contrato,nombre_entidad,nit_entidad,estado_contrato,descripcion_del_proceso,objeto_del_contrato,tipo_de_contrato,"
           "modalidad_de_contratacion,justificacion_modalidad_de,fecha_de_firma,fecha_de_inicio_del_contrato,fecha_de_fin_del_contrato,duraci_n_del_contrato,tipodocproveedor,"
           "documento_proveedor,proveedor_adjudicado,codigo_proveedor,es_grupo,valor_del_contrato,valor_de_pago_adelantado,valor_facturado,valor_pagado,valor_pendiente_de_pago,"
           "dias_adicionados,liquidaci_n,nombre_supervisor,nombre_ordenador_del_gasto,obligaci_n_ambiental,urlproceso,ultima_actualizacion",
           "ceth-n4bn": "codigo_grupo,nombre_grupo,nit_grupo,nombre_participante,nit_participante,tipo_empresa_participante,participacion,es_lider_del_grupo,nombre_representante_legal_grupo",
           "uymx-8p3j": "id_del_contrato,id_de_pago,numero_de_factura,fecha_de_emision,valor_total,valor_a_pagar,estado,fecha_estimada_de_pago,fecha_real_de_pago,nombre_supervisor"}


# ---------- text ----------

def h8(b):
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()[:8]


def norm(s):
    s = "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", s).split())


def numbers(t):
    """Every number in a text as bare digits, whatever its separators: $1.234.567,00 and 1234567.000000 are both 1234567"""
    out = set()
    for x in re.findall(r"\d[\d.,'’]*\d|\d", t):
        out.add(re.sub(r"\D", "", re.sub(r"[.,]\d{1,2}$|\.0{3,}$(?<=\d{4}\.000000)", "", x)))
        out.add(re.sub(r"\D", "", re.sub(r"\.\d{6}$", "", x)))
    return out


def cop(s):
    x = MONEY.search(s)
    return int(re.sub(r"\D", "", x[1])) if x else None


def show(n):
    return "$" + f"{n:,}".replace(",", ".")


def manifest(work):
    f = Path(work) / "manifest.json"
    if not f.exists():
        sys.exit("run prepare first (no manifest in --work)")
    return json.loads(f.read_text("utf-8"))


def data_guide(folder):
    """DATA.md, if investigation-data wrote it. Somebody's own notes with that name are a source like any other"""
    return guide_files.reports(folder).get("DATA.md")


def not_sources(folder):
    """DATA.md and what investigation-data makes in data/: a guide, copies and logs of tables that are already in the folder"""
    return guide_files.made(folder) | ({data_guide(folder).name} if data_guide(folder) else set())


def data_note(folder):
    """What DATA.md says, without the other guides"""
    out = []
    for l in guide_files.summary(folder) if data_guide(folder) else []:
        if not l.startswith("  "):
            on = l.startswith("DATA:")
        if on:
            out.append(l)
    return out


def before(folder, rec):
    """The sources of the last run. An older version may have recorded a guide or its files as sources: they aren't gone, they never were"""
    skip = not_sources(folder)
    return {x: h for x, h in recorded(rec, "file").items() if x not in skip and x.lower() not in OWN}


def evidence(m):
    skip = not_sources(Path(m["folder"]))
    return [s for s in m["sources"] if s["path"].lower() not in OWN and s["path"] not in skip]


def text_of(work, s):
    if s["path"].startswith("secop/") and s["path"].endswith(".json") and Path(s["file"]).exists():
        return Path(s["file"]).read_text("utf-8")          # whole, not the profile
    f = Path(work) / "text" / f"{s['id']}.txt"
    return f.read_text("utf-8") if f.exists() else ""


def media(folder, m):
    return {x: h8((folder / x).read_bytes()) if (folder / x).is_file() else "--------" for x, k in m["skipped"] if k == "media"}


def load(folder):
    f = Path(folder) / REPORT
    if not f.exists():
        return None, ""
    t = f.read_text("utf-8-sig")
    r = RECORD.search(t)
    return RECORD.sub("\n", t), r[0] if r else ""


def recorded(rec, kind):
    return {l.split(" ", 2)[2]: l.split(" ", 2)[1] for l in rec.splitlines() if re.match(rf"{kind} \S+ \S", l)}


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


# ---------- SECOP.md ----------

TABLES = {2: (r"K\d{2,}", 11), 3: (r"PR\d{2,}\.B\d+", 6), 4: (r"F\d{2,}", 6), 5: (r"K\d{2,}\.M\d+", 9), 6: (r"V\d{2,}", 7), 7: (r"K\d{2,}\.E\d+", 10)}


def section(doc, n):
    x = re.search(rf"^## {n}\b.*?(?=^## \d|\Z)", doc, re.M | re.S)
    return x[0] if x else ""


def rows(doc, n):
    out = []
    for l in section(doc, n).splitlines():
        if l.lstrip().startswith("|"):
            c = [x.strip().replace("\\|", "|") for x in re.split(r"(?<!\\)\|", l.strip().strip("|"))]
            i = c[0].strip("*` ")
            if re.fullmatch(TABLES[n][0], i):
                out.append([i] + c[1:])
    return out


def all_rows(doc):
    return {r[0]: r for n in TABLES for r in rows(doc, n)}


def latest_log(doc):
    x = re.search(r"^### .*?(?=^### |\Z)", section(doc, 9), re.M | re.S)
    return x[0] if x else ""


# ---------- open data ----------

class Offline(Exception):
    pass


def link(base, ds, q):
    q = ({"$select": COLUMNS[ds]} if ds in COLUMNS and "$select" not in q else {}) | q
    return f"{base}/resource/{ds}.json?" + urllib.parse.urlencode(q)


def get(base, ds, q):
    out, size = [], 5000
    while True:
        u = link(base, ds, q | {"$limit": size, "$offset": len(out), "$order": ":id"})
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"Accept": "application/json", "User-Agent": "investigation-secop"}), timeout=90) as r:
                page = json.load(r)
        except urllib.error.HTTPError as e:
            if e.code in (403, 407):
                raise Offline(f"HTTP {e.code}")
            return {"error": f"HTTP {e.code}: {e.read()[:200].decode('utf-8', 'replace')}"}
        except (OSError, ValueError) as e:
            raise Offline(str(e))
        out += page
        if len(page) < size:
            return [clean(x) for x in out]


def clean(r):
    """Personal and bank data never reach the folder"""
    out = {}
    for k, v in r.items():
        if PRIVATE.search(k):
            continue
        if k in PERSON_ID and re.sub(r"\D", "", str(v)) and not re.fullmatch(r"[89]\d{8}\d?", re.sub(r"\D", "", str(v))):
            v = "[not a company NIT: withheld]"
        out[k] = v["url"] if isinstance(v, dict) and "url" in v else v
    return out


def esc(s):
    return s.replace("'", "''")


def plan_queries(a):
    """[(table, dataset, params)] that can be asked at once"""
    if a.contract:
        return [(n, d, {c: a.contract}) for n, (d, c) in BY_CONTRACT.items()]
    if a.process:
        return process_queries(a.process)
    c = a.constancia
    return [("procesos_secop_i", "f789-7hwg", {"numero_de_constancia": c}), ("proponentes", "tauh-5jvn", {"id_proceso": c})] + \
        [(n, d, {"numero_de_constancia": c}) for n, d in FILES1.items()]


def process_queries(p):
    return [("procesos", "p6dx-8zbt", {"id_del_portafolio": p}), ("contratos_del_proceso", "jbjy-vk9h", {"proceso_de_compra": p})] + \
        [(n, d, {"id_del_proceso_de_compra": p}) for n, d in OFFERS.items()] + [(n, d, {"proceso": p}) for n, d in FILES2.items()]


def flat(tables):
    """Rows as comparable text, without the columns that change on their own"""
    return {t: sorted(json.dumps({k: v for k, v in r.items() if not VOLATILE.search(k)}, sort_keys=True, ensure_ascii=False) for r in rs) if isinstance(rs, list) else rs
            for t, rs in tables.items()}


def key_of(r):
    return next((f"{k}={r[k]}" for k in ("identificador_modificacion", "identificador", "id_pago", "id_de_pago", "id_documento", "identificador_de_la_oferta", "id_del_proceso",
                                       "numeropoliza", "id_contrato", "uid") if r.get(k)), None)


def differences(old, new):
    out = []
    for t in list(dict.fromkeys([*old, *new])):
        a, b = old.get(t, []), new.get(t, [])
        if not isinstance(a, list) or not isinstance(b, list):
            continue
        ka, kb = {key_of(r): r for r in a if key_of(r)}, {key_of(r): r for r in b if key_of(r)}
        if len(ka) == len(a) and len(kb) == len(b):
            out += [f"{t}: NEW ROW {k}" for k in kb if k not in ka] + [f"{t}: ROW GONE {k} (SECOP no longer shows it)" for k in ka if k not in kb]
            for k in ka:
                if k in kb:
                    for c in sorted({*ka[k], *kb[k]}):
                        if ka[k].get(c) != kb[k].get(c) and not VOLATILE.search(c):
                            out.append(f"{t} {k}: {c}: {str(ka[k].get(c))[:90]} -> {str(kb[k].get(c))[:90]}")
        elif flat({t: a}) != flat({t: b}):
            out.append(f"{t}: {len(a)} rows -> {len(b)} rows; compare them")
    return out


def fetch(a):
    folder = Path(a.folder).resolve()
    if not folder.is_dir():
        sys.exit(f"Not a folder: {folder}")
    key, tables, asked = a.contract or a.process or a.constancia, {}, []
    given = json.loads(Path(a.raw).read_text("utf-8")) if a.raw else None

    def ask(n, ds, q):
        asked.append({"table": n, "dataset": ds, "url": link(a.base, ds, q)})
        if given is not None:
            v = given.pop(n, None)
            r = [clean(x) for x in v] if isinstance(v, list) else {"error": "not in the file: not consulted"}
        else:
            r = get(a.base, ds, q)
        tables[n] = r
        print(f"- {n} ({ds}): " + (f"{len(r)} rows" if isinstance(r, list) else r["error"]))
        return r if isinstance(r, list) else []

    try:
        for n, ds, q in plan_queries(a):
            ask(n, ds, q)
        if a.contract:
            for c in tables["contrato"][:1] if isinstance(tables["contrato"], list) else []:
                print(f"  process: {c.get('proceso_de_compra')} (fetch it too: bidders, offers and documents are there)")
                if c.get("es_grupo") == "Si" and c.get("codigo_proveedor"):
                    ask("integrantes", "ceth-n4bn", {"codigo_grupo": c["codigo_proveedor"]})
        if a.process:
            for p in tables["procesos"] if isinstance(tables["procesos"], list) else []:
                ask(f"proponentes_{p['id_del_proceso']}", "hgi6-6wh3", {"id_procedimiento": p["id_del_proceso"]})
            for c in tables["contratos_del_proceso"] if isinstance(tables["contratos_del_proceso"], list) else []:
                print(f"  contract: {c.get('id_contrato')} | {c.get('referencia_del_contrato')} | {c.get('proveedor_adjudicado')} | {c.get('valor_del_contrato')}")
        if a.constancia:
            for i in dict.fromkeys(r.get("id_adjudicacion") for r in tables["procesos_secop_i"] if isinstance(tables["procesos_secop_i"], list)):
                if i and i != "No Definido":
                    ask(f"adiciones_{i}", "7fix-nd37", {"id_adjudicacion": i})
    except Offline as e:
        print(f"NO ACCESS to {a.base} from here ({e}). Nothing was saved. Read these in a browser, write the rows to a file\n"
              'outside the folder as {"table name": [rows], ...}, and run this again with --from FILE. A table that came back empty is [], and one you did not read is left out')
        for n, ds, q in plan_queries(a):
            print(f"- {n}: {link(a.base, ds, q | {'$limit': 5000})}")
        if a.contract:
            print(f"- integrantes (if es_grupo is Si): {link(a.base, 'ceth-n4bn', {'codigo_grupo': 'CODIGO_PROVEEDOR'})}")
        if a.process:
            print(f"- proponentes_<id_del_proceso> (one per row of procesos): {link(a.base, 'hgi6-6wh3', {'id_procedimiento': 'ID_DEL_PROCESO'})}")
        return 2
    if given:
        sys.exit(f"unknown tables in --from: {', '.join(given)}. Expected: {', '.join(tables)}")
    if not any(isinstance(v, list) and v for v in tables.values()):
        print("NOTHING FOUND. Check the number; nothing was saved")
        return 1
    out = folder / "secop"
    old = sorted(out.glob(f"{key}.????-??-??.json"))
    prev = json.loads(old[-1].read_text("utf-8")) if old else None
    if prev:
        for t, v in tables.items():                 # a query that failed today isn't a change
            if not isinstance(v, list) and isinstance(prev["tables"].get(t), list):
                print(f"- {t}: failed today, so its last copy is kept: {old[-1].name}")
                tables[t] = prev["tables"][t]
        if flat(prev["tables"]) == flat(tables):
            print(f"NO CHANGE since {prev['retrieved']} (secop/{old[-1].name})")
            return 0
    out.mkdir(exist_ok=True)
    f = out / f"{key}.{a.today}.json"
    if prev and f == old[-1]:
        print(f"replacing today's copy {f.name}")
    f.write_text(json.dumps({"retrieved": str(a.today), "source": "SECOP, datos.gov.co", "queries": asked, "tables": tables}, ensure_ascii=False, indent=1), "utf-8")
    print(f"SAVED secop/{f.name}")
    if prev:
        print(f"CHANGED since {prev['retrieved']}:")
        for x in differences(prev["tables"], tables):
            print("- " + x)
    return 0


def spellings(word):
    """The portal tells JARDIN from JARDÍN, so try the word as typed, plain, and with each vowel accented"""
    w = "".join(c if c in "Ññ" else "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x)) for c in word).upper()
    return list(dict.fromkeys([word.upper(), w] + [w[:i] + "ÁÉÍÓÚ"["AEIOU".index(c)] + w[i + 1:] for i, c in enumerate(w) if c in "AEIOU"]))


def search(a):
    """Full text ($q), because a LIKE over these tables times out. The words are then checked here, in the columns where they must be"""
    text, entity = a.text.split(), (a.entity or "").split()
    words = text + entity
    asks = {" ".join(words), " ".join(spellings(w)[1 if len(spellings(w)) > 1 and w.upper() != spellings(w)[1] else 0] for w in words)}
    asks |= {" ".join(words[:i] + [v] + words[i + 1:]) for i, w in enumerate(words) for v in spellings(w)}      # one accent at a time
    asks = sorted({x.upper() for x in asks})
    n = re.sub(r"\D", "", a.nit.split("-")[0])[:9] if a.nit else ""
    kinds = [("SECOP II, contracts", "jbjy-vk9h", "id_contrato", "descripcion_del_proceso", "nombre_entidad", "nit_entidad", "fecha_de_firma",
              "id_contrato,proceso_de_compra,referencia_del_contrato,nombre_entidad,proveedor_adjudicado,valor_del_contrato,fecha_de_firma,descripcion_del_proceso"),
             ("SECOP II, processes (also those whose contract isn't in the table above)", "p6dx-8zbt", "id_del_proceso", "descripci_n_del_procedimiento", "entidad", "nit_entidad", "fecha_de_publicacion_del",
              "id_del_portafolio,referencia_del_proceso,entidad,nombre_del_proveedor,precio_base,valor_total_adjudicacion,fecha_de_publicacion_del,descripci_n_del_procedimiento"),
             ("SECOP I", "f789-7hwg", "uid", "detalle_del_objeto_a_contratar", "nombre_entidad", "nit_de_la_entidad", "fecha_de_firma_del_contrato",
              "numero_de_constancia,numero_de_proceso,numero_de_contrato,nombre_entidad,nom_razon_social_contratista,cuantia_contrato,fecha_de_firma_del_contrato,detalle_del_objeto_a_contratar")]

    def ask(job):
        (_, ds, key, obj, who, nit, date, cols), q = job
        where = ([f"(nit_entidad={n} OR nit_entidad between {n}0 and {n}9)" if ds == "jbjy-vk9h" else f"starts_with({nit}, '{n}')"] if n else []) + \
            ([f"{date} between '{a.year}-01-01T00:00:00' and '{a.year}-12-31T23:59:59'"] if a.year else [])       # the NIT is a number only in the first
        u = link(a.base, ds, {"$q": q, "$select": ",".join(dict.fromkeys([key, nit, *cols.split(",")])), "$limit": 1000} | ({"$where": " AND ".join(where)} if where else {}))
        for again in (1, 0):
            try:
                with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "investigation-secop"}), timeout=25) as r:
                    return json.load(r), "", u
            except (OSError, ValueError) as e:
                err = str(e) + (" " + e.read()[:150].decode("utf-8", "replace") if hasattr(e, "read") else "")
        return [], err, u

    code = 0
    with ThreadPoolExecutor(6) as pool:
        for kind in kinds:
            name, ds, key, obj, who, nit, date, cols = kind
            got, failed, full = {}, [], False
            for rs, err, u in pool.map(ask, [(kind, q) for q in asks]):
                failed += [(err, u)] if err else []
                full |= len(rs) == 1000
                for r in rs:
                    have, ent = norm(str(r.get(obj, ""))), norm(str(r.get(who, "")))
                    if all(norm(w) in have for w in text) and all(norm(w) in ent for w in entity) and str(r.get(nit, "")).startswith(n) and (not a.year or str(r.get(date, "")).startswith(str(a.year))):
                        got.setdefault(json.dumps([r.get(c) for c in cols.split(",")]), r)
            print(f"{name}: {len(got)}" + (f", INCOMPLETE: {len(failed)} of {len(asks)} queries failed ({failed[0][0]}). Run it again, or open in a browser:\n  {failed[0][1]}" if failed else "")
                  + (", INCOMPLETE: too many matches, add words, --entity or --year" if full else ""), flush=True)
            code |= bool(failed)
            for r in sorted(got.values(), key=lambda r: str(r.get(date, "")), reverse=True)[:50]:
                print("- " + " | ".join(str(r.get(c, "—"))[:140] for c in cols.split(",")))
            if len(got) > 50:
                print(f"  ... and {len(got) - 50} more")
    print("The words must be the ones the entity used, with their accents if you know them. No hits isn't proof that there is no contract: try synonyms, and fewer words")
    return int(code)


def additions(a):
    d = json.loads(Path(a.snapshot).read_text("utf-8"))["tables"]
    mods, kinds = d.get("modificaciones") or [], {r.get("identificador"): r for r in d.get("adiciones") or []}
    con = (d.get("contrato") or [{}])[0]
    num = lambda x: int(float(x)) if x not in (None, "", "No definido") else None
    live = sorted((m for m in mods if m.get("estado_modificacion") == "Publicado"), key=lambda m: m.get("fecha_de_aprobacion") or "")
    print("The dataset gives the contract's TOTAL after each modification. 'Added' is the difference with the previous one\n")
    print("| SECOP ID | Approved | Type | Total after | Added | Days recorded | Purpose |\n|---|---|---|---|---|---|---|")
    prev = a.initial
    for m in live:
        v, i = num(m.get("valor_modificacion")), m.get("identificador_modificacion")
        ok = v is not None and v > 1
        add = "placeholder value: read the document" if not ok else "first record: compare with the signed contract" if prev is None else show(v - prev) if v >= prev else "-" + show(prev - v)
        print(f"| {i} | {(m.get('fecha_de_aprobacion') or '?')[:10]} | {kinds.get(i, {}).get('tipo', '?')} | {show(v) if ok else v} | {add} | {num(m.get('dias_extendidos'))} | {' '.join((m.get('proposito_modificacion') or '').split())[:160]} |")
        prev = v if ok else prev
    for m in mods:
        if m not in live:
            print(f"NOT IN FORCE ({m.get('estado_modificacion')}): {m.get('identificador_modificacion')}. Don't count it")
    for i, r in kinds.items():
        if i not in {m.get("identificador_modificacion") for m in mods}:
            print(f"ONLY IN 'adiciones': {i} {r.get('tipo')} {(r.get('fecharegistro') or '')[:10]}: {(r.get('descripcion') or '')[:120]}")
    cur = num(con.get("valor_del_contrato"))
    if cur:
        print(f"\nvalor_del_contrato today: {show(cur)}, which already includes the additions" + ("" if prev in (None, cur) else f". It differs from the last total above ({show(prev)}): look for a missing record"))
        print(f"dias_adicionados today: {con.get('dias_adicionados')}. It isn't reliable as a sum: add up the extensions in the signed documents")
    return 0


def limit(a):
    wage = lambda y: SMMLV.get(y) or sys.exit(f"no minimum wage for {y} in the table: look it up and add it with --wage {y}:VALUE")
    for x in a.wage or []:
        y, v = x.split(":")
        SMMLV[int(y)] = int(v)
    base, tot = a.initial / wage(a.year), 0
    print(f"initial: {show(a.initial)} = {base:,.1f} SMMLV of {a.year}")
    for x in a.add:
        y, v = x.split(":")
        n = int(v) / wage(int(y))
        tot += n
        print(f"added {y}: {show(int(v))} = {n:,.1f} SMMLV ({n / base:.1%})")
    print(f"TOTAL ADDED: {tot / base:.1%} of the initial value in SMMLV ({sum(int(x.split(':')[1]) for x in a.add) / a.initial:.1%} in pesos). Limit in Ley 80, art. 40: 50%, if that regime applies")
    return 0


# ---------- folder ----------

def prepare(a):
    folder, work = Path(a.folder).resolve(), Path(a.work).resolve()
    if work == folder or folder in work.parents:
        sys.exit("--work must be outside the investigation folder")
    r = subprocess.run([sys.executable, str(HERE / "folder_tools.py"), "scan", str(folder), "--work", str(work)] + (["--ocr"] if a.ocr else []), capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    m = manifest(work)
    src, (doc, rec) = evidence(m), load(folder)
    pics, d = media(folder, m), None
    if doc is None:
        print(f"MODE: first run ({REPORT} doesn't exist)")
    elif not rec:
        print(f"MODE: update, but {REPORT} has no record of what it covered. Compare it with every file below, and edit it in place")
    else:
        d = compare({s["path"]: s["sha"] for s in src} | pics, before(folder, rec) | recorded(rec, "media"))
        last = re.search(r"^date: (.+)$", rec, re.M)
        print(f"MODE: update (last run {last[1] if last else '?'}). Edit {REPORT} in place; don't rewrite it")
        if not any(d.values()):
            print("NOTHING NEW in the folder. SECOP itself may have changed: run fetch for the contracts below")
        cites = lambda x: ", ".join(i for i, r in all_rows(doc).items() if f"`{x}`" in " ".join(r)) or "none"
        for k, label in (("new", "NEW"), ("changed", "CHANGED"), ("removed", "REMOVED")):
            for x in d[k]:
                print(f"{label}: {x}" + ("" if k == "new" else f" (cited in {cites(x)})"))
        for x, y in d["moved"]:
            print(f"MOVED: {x} -> {y} (update the path in {cites(x)})")
        edited = [i for i, r in all_rows(doc).items() if recorded(rec, "row").get(i, h8("|".join(r))) != h8("|".join(r))]
        if edited:
            print("EDITED BY HAND since the last run (keep it): " + ", ".join(edited))
    fresh = set(d["new"] + d["changed"]) if d else set()
    if data_guide(folder):
        print("\n" + "\n".join(data_note(folder)))
    ids, quiet = {}, []
    print(f"\nFILES ({len(src)}). The signs are hints: open the file before deciding what it is")
    for s in src:
        t = text_of(work, s)
        one = " ".join(t.split())
        signs = [k for k, x in SIGNS.items() if re.search(x, one, re.I)] if not re.fullmatch(r"secop/[^/]+\.json", s["path"]) else ["SECOP snapshot"]
        found = list(dict.fromkeys(CO1.findall(t) + (CONSTANCIA.findall(t) if re.search(r"(?i)secop|constancia", t) else []) + ([] if re.fullmatch(r"secop/[^/]+\.json", s["path"]) else [" ".join(x.split()) for x in REF.findall(t)])))
        for x in found:
            ids.setdefault(x.upper(), []).append(s["path"])
        look = [x for x in s.get("notes", []) if "LOOK AT THEM" in x]
        if not signs and not found and not look and s["status"] == "ok":
            quiet.append(s["path"])
            continue
        print(f"- {'* ' if s['path'] in fresh else ''}{s['path']}  -> text/{s['id']}.txt" + (f" [{s['status']}]" if s["status"] != "ok" else "")
              + (f"\n    signs: {', '.join(signs)}" if signs else "") + (f"\n    numbers: {', '.join(found[:10])}{' ...' if len(found) > 10 else ''}" if found else "")
              + (f"\n    {'; '.join(look)}" if look else ""))
    if quiet:
        print("- no sign of a contract: " + "; ".join(quiet))
    both = {k: v for k, v in ids.items() if len(set(v)) > 1 and not k.startswith("CO1.CTRMOD")}
    if both:
        print("\nSAME NUMBER IN SEVERAL FILES (one trail)")
        for k, v in both.items():
            print(f"- {k}: " + "; ".join(dict.fromkeys(v)))
    snaps = {}
    for f in sorted((folder / "secop").glob("*.????-??-??.json")) if (folder / "secop").is_dir() else []:
        snaps[f.name[:-16]] = f.name[-15:-5]
    known = [x for x in ids if x.startswith(("CO1.PCCNTR", "CO1.BDOS"))]
    if snaps:
        print("\nSECOP SNAPSHOTS: " + "; ".join(f"{k} ({v}, {(a.today - dt.date.fromisoformat(v)).days} days old)" for k, v in snaps.items()))
    if [x for x in known if x not in snaps]:
        print("NO SNAPSHOT YET: " + ", ".join([x for x in known if x not in snaps][:20]))
    bad = [s["path"] for s in src if s["status"] != "ok"] + [f"{x} ({k})" for x, k in m["skipped"] if k not in ("media", "binary", "lockfile", "existing CONTEXT.md", "fact-check report", "software folder", "draft of the story", "petitions tracker", "petition not filed yet", "copy of an annex", posts.KIND)]
    if bad:
        print("\nNO TEXT YET (rerun with --ocr or look at the pages): " + "; ".join(bad))
    if pics:
        print("\nMEDIA (photos of the works or screenshots of SECOP may matter): " + "; ".join(pics))
    return 0


def check(a):
    folder = Path(a.folder).resolve()
    m = manifest(a.work)
    doc, rec = load(folder)
    if doc is None:
        sys.exit(f"missing: {REPORT}")
    src = evidence(m)
    text = {s["path"]: text_of(a.work, s) for s in src}
    pics, blind = media(folder, m), {s["path"] for s in src if s["status"] != "ok"}
    every = set(text) | set(pics) | {c for s in src for c in s["copies"]} | {x for x, _ in m["skipped"]}
    # a file saved after prepare would be judged without having been read
    stale = [s["path"] for s in src if "!/" not in s["path"] and (folder / s["path"]).is_file() and hashlib.sha256((folder / s["path"]).read_bytes()).hexdigest()[:8] != s["sha"]]
    late = [str(f.relative_to(folder)) for f in (folder / "secop").glob("*.json") if str(f.relative_to(folder)) not in every] if (folder / "secop").is_dir() else []
    if stale or late:
        sys.exit("run prepare again, these files are newer: " + "; ".join(stale + late))
    clean_text = {p: norm(t) for p, t in text.items()}
    known, blob = {p: numbers(t) for p, t in text.items()}, "\n".join(text.values())
    fail, look = [], []
    soft = lambda msg, scans: (look if scans else fail).append(msg)
    for n in range(1, 10):
        if not section(doc, n):
            fail.append(f"section {n} is missing")
    seen = []
    for n, (_, width) in TABLES.items():
        for r in rows(doc, n):
            seen.append(r[0])
            if len(r) != width:
                fail.append(f"{r[0]}: the row has {len(r)} columns, not {width}")
                continue
            cited = [x for x in re.findall(r"`([^`]+)`", r[-1])]
            if not cited and not MARK.search(r[-1]):
                fail.append(f"{r[0]}: no source file in `backticks`, and no mark")
            for x in cited:
                if x not in every and not re.search(r"(?i)removed|retirad", r[-1]):
                    fail.append(f"{r[0]}: cites a file that isn't in the folder: {x}")
            here = [x for x in cited if x in known]
            for c in r[1:-1]:
                if re.search(r"(?i)\[calc", c):
                    continue
                for x in MONEY.findall(c):
                    v = re.sub(r"\D", "", x)
                    if here and not any(v in known[p] for p in here):
                        soft(f"{r[0]}: {show(int(v))} isn't in {', '.join(here)}. If you computed it, mark it [calc: ...]", any(p in blind for p in cited))
    for x in sorted({x for x in seen if seen.count(x) > 1}):
        fail.append(f"{x} is repeated")
    ks = {r[0]: r for r in rows(doc, 2) if len(r) == 11}
    if not rows(doc, 2):
        fail.append("section 2 has no contract rows (| K01 | ...)")
    for n in (5, 7):
        for r in rows(doc, n):
            if r[0].split(".")[0] not in ks:
                fail.append(f"{r[0]}: its contract isn't in section 2")
    for k, r in ks.items():
        first, now = cop(r[7]), cop(r[8])
        ms = [x for x in rows(doc, 5) if x[0].startswith(k + ".") and len(x) == 9 and not re.search(DEAD, x[7])]
        run, whole = first, True
        for x in ms:
            add, after = cop(x[3]), cop(x[4])
            if add is not None and re.search(r"[-−–]\s?\$", x[3]):
                add = -add
            if run is not None and add is not None and after is not None and run + add != after:
                fail.append(f"{x[0]}: {show(run)} + {show(add) if add >= 0 else '-' + show(-add)} isn't {show(after)}")
            if add is None and after is None and MARK.search(x[3] + x[4]):
                whole = False
            run = after if after is not None else run + add if run is not None and add is not None else run
        if whole and None not in (run, now) and run != now:
            soft(f"{k}: initial value and additions give {show(run)}, but the current value says {show(now)}. Find the missing change, or explain it in section 8 and mark the value [POR CONFIRMAR]", MARK.search(r[7] + r[8]))
        for c, name in ((r[7], "initial"), (r[8], "current")):
            if cop(c) is None and not MARK.search(c):
                fail.append(f"{k}: no {name} value and no mark")
        if first and now and now > first * 1.5 and "50" not in section(doc, 8):
            look.append(f"{k}: the value grew {now / first - 1:.0%} in pesos. Run limit and discuss it in section 8")
        if not re.search(rf"\b{k}\b", section(doc, 6)):
            fail.append(f"{k}: section 6 doesn't say who supervised it (or that it isn't known)")
        if not re.search(rf"\b{k}\b", section(doc, 7)):
            fail.append(f"{k}: section 7 has no specifications for it, nor says that none were found")
    for x in dict.fromkeys(CO1.findall(doc)):
        if x not in blob:
            soft(f"{x} isn't in any file", blind or pics)
    for r in ks.values():
        ref = re.sub(MARK, "", r[3]).strip("` —-")
        for x in re.split(r"\s*[;(/]\s*", ref):
            if len(x.strip(" )`")) > 3 and not any(norm(x) in t for t in clean_text.values()):
                soft(f"{r[0]}: contract number {x.strip(' )`')} isn't in any file", blind or pics)
    body = "\n".join(section(doc, n) for n in range(1, 9))
    for z in QUOTE.findall(body):
        z = z[0] or z[1]
        bits = [w for w in map(norm, re.split(r"\[[^\]]*\]|\(?(?:\.\.\.|…)\)?", z)) if w]
        if not any(all(b in t for b in bits) for t in clean_text.values()):
            soft(f"this quote isn't in any file: “{z[:80]}”", blind or pics)
    prose = "\n".join(l for l in (section(doc, 1) + section(doc, 8)).splitlines())
    table_values = {v for n in TABLES for r in rows(doc, n) for c in r for v in [re.sub(r"\D", "", x) for x in MONEY.findall(c)]}
    for x in dict.fromkeys(re.sub(r"\D", "", x) for x in MONEY.findall(prose)):
        if x not in table_values and not any(x in s for s in known.values()):
            look.append(f"sections 1 or 8 give {show(int(x))}, which is in no table and no file. Is it computed? Mark it")
    log, new = section(doc, 9), latest_log(doc)
    if rec:
        d = compare({s["path"]: s["sha"] for s in src} | pics, before(folder, rec) | recorded(rec, "media"))
        for k in ("new", "changed", "removed"):
            fail += [f"{k} file missing from the update log: {x}" for x in d[k] if x not in new]
        if recorded(rec, "log").get("latest") == h8(new.strip()) and (d["new"] or d["changed"] or d["removed"] or any(h8("|".join(r)) != recorded(rec, "row").get(i) for i, r in all_rows(doc).items())):
            fail.append("something changed since the last run, but section 9 has no new entry")
        cur, was = {i: h8("|".join(r)) for i, r in all_rows(doc).items()}, recorded(rec, "row")
        for i in was:
            if i not in cur:
                fail.append(f"{i} disappeared. Rows are never deleted: bring it back and mark what happened to it")
            elif cur[i] != was[i] and not re.search(rf"(?<![\w.]){re.escape(i)}(?![\w.]*\d)", new):
                fail.append(f"{i} changed and the latest log entry doesn't say so")
        fail += [f"{i} is new and the latest log entry doesn't say so" for i in cur if i not in was and not re.search(rf"(?<![\w.]){re.escape(i)}(?![\w.]*\d)", new)]
    if not log.strip().count("###"):
        fail.append("section 9 has no dated entry")
    for x in dict.fromkeys(re.findall(r"(?i)(?:\bc\.?\s?c\b\.?|\bc[eé]dula)[^\n\d|]{0,25}\d[\d.]{6,}|(?<![\d.$])3\d{2}[ -]?\d{3}[ -]?\d{4}(?![\d.])", RECORD.sub("", doc))):
        look.append(f"personal data? '{x.strip()}'")
    for x in dict.fromkeys(re.findall(r"(?i)\b(?:corrup\w+|fraude\w*|amañad\w+|direccionad\w+|sobrecost\w+|rigged|embezzl\w+|kickback\w*|overpric\w+|carrusel)\b", body)):
        look.append(f"'{x}' accuses someone. Keep it only if a cited document says it, and attribute it")
    for s in src:
        t = " ".join(text[s["path"]].split())
        if f"`{s['path']}`" not in doc and s["path"] not in log and re.search("|".join(SIGNS[k] for k in ("contract", "award", "addition or change", "delivery", "technical annex")), t, re.I):
            look.append(f"looks like a contract document and isn't mentioned: {s['path']}")
    print(f"{len(ks)} contracts, " + ", ".join(f"{len(rows(doc, n))} {w}" for n, w in ((3, "bidders"), (4, "firms"), (5, "changes"), (6, "supervisors"), (7, "specifications"))))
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
    out = [f"file {s['sha']} {s['path']}" for s in evidence(m)] + [f"media {h} {x}" for x, h in media(folder, m).items()] + \
        [f"row {h8('|'.join(r))} {i}" for i, r in all_rows(doc).items()] + [f"log {h8(latest_log(doc).strip())} latest"]
    (folder / REPORT).write_text(f"{doc.rstrip()}\n\n<!-- investigation-secop record: what the last run covered. Don't edit; the next run uses it.\n"
                                 f"date: {a.today}\n" + "\n".join(out) + "\n-->\n", "utf-8")
    print(f"recorded {len(evidence(m))} files and {len(all_rows(doc))} rows in {REPORT}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    bogota = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=5)).date()
    for c in ("prepare", "check", "stamp", "fetch"):
        p = sub.add_parser(c)
        p.add_argument("folder")
        p.add_argument("--today", type=dt.date.fromisoformat, default=bogota)
        if c == "fetch":
            g = p.add_mutually_exclusive_group(required=True)
            g.add_argument("--contract"), g.add_argument("--process"), g.add_argument("--constancia")
            p.add_argument("--from", dest="raw", metavar="FILE", help="rows already read in a browser: {table: [rows]}")
            p.add_argument("--base", default=BASE, help=argparse.SUPPRESS)
        else:
            p.add_argument("--work", required=True)
        if c == "prepare":
            p.add_argument("--ocr", action="store_true")
    p = sub.add_parser("search")
    p.add_argument("--text", required=True), p.add_argument("--entity"), p.add_argument("--nit"), p.add_argument("--year", type=int)
    p.add_argument("--base", default=BASE, help=argparse.SUPPRESS)
    p = sub.add_parser("additions")
    p.add_argument("snapshot"), p.add_argument("--initial", type=int, help="value in the signed contract")
    p = sub.add_parser("limit")
    p.add_argument("--initial", type=int, required=True), p.add_argument("--year", type=int, required=True)
    p.add_argument("--add", action="append", required=True, metavar="YEAR:VALUE"), p.add_argument("--wage", action="append", metavar="YEAR:VALUE")
    a = ap.parse_args()
    if hasattr(signal, "SIGPIPE"):
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    sys.exit({"prepare": prepare, "search": search, "fetch": fetch, "additions": additions, "limit": limit, "check": check, "stamp": stamp}[a.cmd](a))
