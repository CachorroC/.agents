#!/usr/bin/env python3
"""Cleans tables and writes down every step. Standard library only (openpyxl for .xlsx).

This file is copied to data/recipes/ beside the recipes, so the folder can redo its own data without anything else:
    python3 data/recipes/datakit.py            redo every clean table and every figure
    python3 data/recipes/D01-name.py           redo one

Raw files are only read. What a rule doesn't cover stops the recipe instead of becoming a blank or a guess.
"""
import csv, datetime as dt, decimal, hashlib, io, json, os, re, sqlite3, subprocess, sys, unicodedata, zipfile
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

csv.field_size_limit(2**31 - 1)
ROOT = Path(os.environ.get("DATAKIT_ROOT") or Path(__file__).resolve().parents[2])      # the investigation folder
OUT = Path(os.environ.get("DATAKIT_OUT") or ROOT / "data")                             # another place when it is only a check
EXAMPLES = 40
MONTHS = {m: i for i, ms in enumerate(("ene enero jan january", "feb febrero february", "mar marzo march", "abr abril apr april", "may mayo", "jun junio june",
          "jul julio july", "ago agosto aug august", "sep sept set septiembre setiembre september", "oct octubre october", "nov noviembre november", "dic diciembre dec december"), 1) for m in ms.split()}
EN = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


class Stop(SystemExit):
    pass


def excel():
    try:
        import openpyxl
    except ImportError:
        raise Stop(f"this Python ({sys.executable}) can't read .xlsx files: install openpyxl (pip install openpyxl) or use another python3 that has it")
    return openpyxl


def fold(s):
    """'  Rafael Uribe  URIBE ' -> 'rafael uribe uribe': to compare names, not to publish them"""
    s = "".join(c for c in unicodedata.normalize("NFKD", str(s).lower()) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w]+", " ", s).split())


def show(v):
    """How a value is written in the CSV"""
    if v is None:
        return ""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        v = Decimal(repr(v))
    if isinstance(v, Decimal):
        s = format(v, "f")
        return (s.rstrip("0").rstrip(".") if "." in s else s) or "0"
    if isinstance(v, dt.datetime):
        return v.date().isoformat() if v.time() == dt.time() else v.isoformat(sep=" ", timespec="minutes")
    return v.isoformat() if isinstance(v, (dt.date, dt.time)) else str(v)


def blank(v):
    return v is None or isinstance(v, str) and not v.strip()


def number(v, decimal_mark="."):
    """A written number -> Decimal. ValueError if it doesn't follow the format declared"""
    if isinstance(v, bool):
        raise ValueError(v)
    if isinstance(v, (int, Decimal)):
        return Decimal(v)
    if isinstance(v, float):
        return Decimal(repr(v))
    s = re.sub(r"^(-?)(?:COP|US\$|\$|€)\s*(-?)", r"\1\2", re.sub(r"[\s\u00a0\u202f]+", " ", str(v)).strip().replace("−", "-")).replace(" ", "")
    t = "." if decimal_mark == "," else ","
    if not re.fullmatch(rf"[-+]?(?:\d+|\d{{1,3}}(?:{re.escape(t)}\d{{3}})+)(?:{re.escape(decimal_mark)}\d+)?", s):
        raise ValueError(v)
    return Decimal(s.replace(t, "").replace(decimal_mark, "."))


def date(v, formats):
    """A written date -> ISO, only as precise as it was written: '%m/%Y' gives 2024-03, never 2024-03-01"""
    if isinstance(v, (dt.datetime, dt.date)):
        return show(v)
    s, found = " ".join(str(v).split()), set()
    named = re.sub(r"[^\W\d_]+\.?", lambda m: EN[MONTHS[fold(m[0])] - 1] if fold(m[0]) in MONTHS else m[0], s)
    for f in [formats] if isinstance(formats, str) else formats:
        try:
            x = dt.datetime.strptime(named if "%b" in f else s, f)
        except ValueError:
            continue
        day = "%Y-%m-%d" if "%d" in f else "%Y-%m" if re.search("%[mb]", f) else "%Y"
        found.add(x.strftime(day + (" %H:%M" if "%H" in f else "")))
    if len(found) != 1:
        raise ValueError(v)
    return found.pop()


# ---------- reading ----------

def sha(b):
    return hashlib.sha256(b).hexdigest()[:8]


def raw(path):
    """Bytes of a file of the folder; 'annexes.zip!/table.csv' opens the ZIP"""
    outer, *inner = path.split("!/")
    p = OUT / outer[5:] if outer.startswith("data/clean/") else ROOT / outer
    if not p.is_file():
        raise Stop(f"the file isn't in the folder: {outer}. Moved, renamed or deleted?")
    b = p.read_bytes()
    for i in inner:
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            b = z.read(next(n for n in z.namelist() if n.replace("\\", "/") == i))
    return b


def decode(b, encoding=None):
    for e in (encoding,) if encoding else ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return b.decode(e), e
        except UnicodeDecodeError:
            pass
    raise Stop(f"the file isn't {encoding}")


def sniff(text):
    ls = [l for l in text[:200000].splitlines()[:50] if l.strip()]
    def score(d):
        c = Counter(l.count(d) for l in ls if d in l).most_common(1)
        return (c[0][1] * 100 + c[0][0]) if c else 0
    return max(",;\t|", key=score)


def sheets(path):
    """Names of the sheets or tables; [None] for a file with only one"""
    ext = path.lower().rsplit(".", 1)[-1]
    if ext in ("xlsx", "xlsm"):
        return excel().load_workbook(io.BytesIO(raw(path)), read_only=True).sheetnames
    if ext in ("sqlite", "sqlite3", "db", "gpkg"):
        con = sqlite3.connect(f"{(ROOT / path).resolve().as_uri()}?mode=ro", uri=True)
        return [t for t, in con.execute("select name from sqlite_master where type='table' and name not like 'sqlite_%' and name not like 'gpkg_%' and name not like 'rtree_%'")]
    return [None]


def grid(path, sheet=None, delimiter=None, encoding=None):
    """(row number in the file, cells) of every row, as they are. Numbers and dates of Excel keep their type"""
    ext = path.lower().rsplit(".", 1)[-1]
    if ext in ("csv", "tsv", "txt"):
        text, _ = decode(raw(path), encoding)
        r, at = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter or ("\t" if ext == "tsv" else sniff(text))), 0
        for row in r:
            yield at + 1, row
            at = r.line_num
    elif ext in ("xlsx", "xlsm"):
        wb = excel().load_workbook(io.BytesIO(raw(path)), read_only=True, data_only=True)
        if sheet is None and len(wb.sheetnames) > 1:
            raise Stop(f"{path} has several sheets, say which: {wb.sheetnames}")
        ws = wb[sheet or wb.sheetnames[0]]
        ws.reset_dimensions()
        for n, row in enumerate(ws.iter_rows(values_only=True), 1):
            yield n, list(row)
    elif ext in ("json", "geojson"):
        data = json.loads(decode(raw(path), encoding)[0], parse_float=Decimal)
        if isinstance(data, dict) and "features" in data:
            data = [{**(f.get("properties") or {}), **({"lon": f["geometry"]["coordinates"][0], "lat": f["geometry"]["coordinates"][1]}
                    if (f.get("geometry") or {}).get("type") == "Point" else {})} for f in data["features"]]
        if not (isinstance(data, list) and data and all(isinstance(x, dict) for x in data)):
            raise Stop(f"{path} isn't a list of records: copy the table to data/extracted/ first")
        keys = list(dict.fromkeys(k for x in data for k in x))
        yield 0, keys
        for n, x in enumerate(data, 1):
            yield n, [json.dumps(v, ensure_ascii=False, default=str) if isinstance(v, (dict, list)) else v for v in map(x.get, keys)]
    elif ext in ("sqlite", "sqlite3", "db", "gpkg"):
        names = sheets(path)
        if sheet is None and len(names) > 1:
            raise Stop(f"{path} has several tables, say which: {names}")
        con = sqlite3.connect(f"{(ROOT / path).resolve().as_uri()}?mode=ro", uri=True)
        cur = con.execute('select * from "' + (sheet or names[0]).replace('"', '""') + '"')
        yield 0, [d[0] for d in cur.description]
        for n, row in enumerate(cur, 1):
            yield n, list(row)
    else:
        raise Stop(f"{path}: copy the table as it is to data/extracted/ (one CSV per table, with the page), and read that")


class Row(dict):
    """A row that remembers where it comes from"""
    file, at = "", 0

    def copy(self):
        r = Row(self)
        r.file, r.at = self.file, self.at
        return r


# ---------- the recipe ----------

class Dataset:
    def __init__(self, name, private=()):
        """name: 'D01-aseo-capital'. private: columns with personal data, by their name in the raw file or after renaming.
        They never reach the logs, and write() refuses them"""
        if not re.fullmatch(r"D\d{2,}-[a-z0-9-]+", name):
            raise Stop(f"'{name}' must be like D01-short-name")
        self.name, self.private, self.rows, self.cols = name, set(private), [], []
        self.steps, self.changes, self.removed, self.files = [], [], [], []

    # -- log
    def _log(self, action, why, before, cells="", detail="", cols=()):
        self.steps.append([f"T{len(self.steps) + 1:02d}", action, ", ".join(cols), why, before, len(self.rows), cells, detail])
        return self

    def _next(self):
        return f"T{len(self.steps) + 1:02d}"

    def _pairs(self, col, seen, only_examples=False):
        """seen: {(before, after): [rows]}"""
        t = self._next()
        if col in self.private:
            self.changes.append([t, col, "(private)", "(private)", sum(map(len, seen.values())), ""])
            return
        order = sorted(seen.items(), key=lambda x: -len(x[1]))
        for (a, b), at in order[:EXAMPLES] if only_examples else order:
            self.changes.append([t, col, a, b, len(at), " ".join(at[:5]) + (" ..." if len(at) > 5 else "")])
        if only_examples and len(order) > EXAMPLES:
            self.changes.append([t, col, f"... {len(order) - EXAMPLES} more different values", "same rule", sum(len(x) for _, x in order[EXAMPLES:]), ""])

    def _need(self, *cols):
        for c in cols:
            if c not in self.cols:
                raise Stop(f"{self.name} {self._next()}: no column '{c}'. There are: {self.cols}")

    def _why(self, why):
        if not str(why or "").strip():
            raise Stop(f"{self.name} {self._next()}: say why")

    def _ref(self, r):
        return (f"{self.files.index(r.file) + 1}:" if len(self.files) > 1 else "") + str(r.at)

    # -- steps
    def read(self, path, sheet=None, header=1, names=None, delimiter=None, encoding=None):
        """Adds the rows of a file under the ones already there, matching columns by name.
        header: row number in the file, or a list for headers in several rows; 0 if there is none (then give names)"""
        src = path + (f" [{sheet}]" if sheet else "")
        heads, top, new, empty, wide = [header] if isinstance(header, int) else list(header), {}, [], 0, 0
        cols, before = list(names or []), len(self.rows)
        structured = path.lower().rsplit(".", 1)[-1] in ("json", "geojson", "sqlite", "sqlite3", "db", "gpkg")
        if structured:
            heads = [0]
        for n, cells in grid(path, sheet, delimiter, encoding):
            if n in heads and (structured or n):
                top[n] = cells
                continue
            if heads != [0] and n < max(heads):
                continue
            if not cols:
                w = max(map(len, top.values()), default=0)
                last = {}
                for i in range(w):
                    part = []
                    for h in heads:
                        v = top.get(h, [])
                        v = " ".join(show(v[i]).split()) if i < len(v) else ""
                        if not v and h != heads[-1]:
                            v = last.get(h, "")          # a merged heading covers the columns to its right
                        last[h] = v
                        if v:
                            part.append(v)
                    cols.append(" ".join(part) or f"(unnamed {i + 1})")
                for i, c in enumerate(cols):
                    if c in cols[:i]:
                        cols[i] = f"{c}_{cols[:i].count(c) + 1}"
                while cols and cols[-1].startswith("(unnamed"):
                    cols.pop()
                if not cols:
                    raise Stop(f"{src}: row {header} is empty")
            if all(map(blank, cells)):
                empty += 1
                continue
            if any(not blank(x) for x in cells[len(cols):]):
                wide += 1
            r = Row(zip(cols, list(cells) + [None] * (len(cols) - len(cells))))
            if path.startswith("data/clean/"):
                r.pop("raw_row", None), r.pop("raw_file", None)
            r.file, r.at = src, n
            new.append(r)
        if wide:
            raise Stop(f"{src}: {wide} rows have more cells than the header. Wrong delimiter, quotes or header row? Nothing was read")
        if path.startswith("data/clean/"):
            cols = [c for c in cols if c not in ("raw_row", "raw_file")]
        missing, extra = [c for c in self.cols if c not in cols], [c for c in cols if c not in self.cols]
        self.files.append(src)
        self.rows += new
        for r in self.rows if before and (missing or extra) else ():
            for c in missing + extra:
                r.setdefault(c, None)
        self.cols += extra
        say = [f"sha {sha(raw(path))}", f"{len(new)} rows"] + [f"{empty} empty rows skipped"] * bool(empty)
        if before:
            say += [f"not in this file: {missing}"] * bool(missing) + [f"only in this file: {extra}"] * bool(extra)
        return self._log("read", src, before, detail="; ".join(say))

    def rename(self, names, why="names without spaces or accents, to be able to calculate"):
        self._need(*names)
        after = [names.get(c, c) for c in self.cols]
        if len(set(after)) < len(after):
            raise Stop(f"{self.name} {self._next()}: two columns would have the same name")
        self.private |= {names[c] for c in names if c in self.private}
        for i, r in enumerate(self.rows):
            n = Row((names.get(k, k), v) for k, v in r.items())
            n.file, n.at = r.file, r.at
            self.rows[i] = n
        self.cols = after
        return self._log("rename", why, len(self.rows), detail="; ".join(f"{a} -> {b}" for a, b in names.items()), cols=names.values())

    def _cells(self, col, fn, why, action, examples=False, detail=""):
        self._need(col)
        self._why(why)
        seen, bad, new = defaultdict(list), Counter(), []
        for r in self.rows:
            try:
                v = fn(r)
            except (ValueError, decimal.InvalidOperation):
                bad[show(r[col])] += 1
                continue
            if show(v) != show(r[col]):
                seen[(show(r[col]), show(v))].append(self._ref(r))
            new.append(v)
        if bad:
            what = "(private values)" if col in self.private else ", ".join(f"'{k}' ({n})" for k, n in bad.most_common(30))
            raise Stop(f"{self.name} {self._next()} {action} '{col}': {sum(bad.values())} values don't follow the rule: {what}\n"
                       "Nothing was written. Look at each one in the raw file and decide: correct it with replace(), declare it in missing=[...], or change the rule")
        for r, v in zip(self.rows, new):
            r[col] = v
        self._pairs(col, seen, examples)
        return self._log(action, why, len(self.rows), sum(map(len, seen.values())), detail, [col])

    def trim(self, why="spaces at the ends or repeated"):
        """Spaces in every text cell"""
        n, t = Counter(), self._next()
        for r in self.rows:
            for c, v in r.items():
                if isinstance(v, str):
                    s = " ".join(v.replace("\u00a0", " ").replace("\u200b", "").split())
                    if s != v:
                        r[c] = s
                        n[c] += 1
        for c, k in n.items():
            self.changes.append([t, c, "(extra spaces)", "(one space, none at the ends)", k, ""])
        return self._log("trim spaces", why, len(self.rows), sum(n.values()), cols=n)

    def replace(self, col, pairs, why):
        """Exact values, one by one: {'Kenedy': 'Kennedy'}. Stops if one of them isn't in the column, because then the rule is out of date"""
        self._need(col)
        have = {show(r[col]) for r in self.rows}
        lost = [k for k in pairs if show(k) not in have]
        if lost:
            raise Stop(f"{self.name} {self._next()} replace '{col}': not in the column: {lost}")
        m = {show(k): v for k, v in pairs.items()}
        return self._cells(col, lambda r: m.get(show(r[col]), r[col]), why, "replace")

    def numbers(self, col, why, decimal_mark=".", missing=(), limits=False, strip=(), scale=None):
        """Text -> number. missing: what the file writes when there is no figure ('ND', 's/d'). limits: '<0,02' keeps 0.02 and its sign.
        strip: units to take off (' t'). scale: multiply by it, for a change of unit.
        The original of what wasn't a plain number stays in <col>_original"""
        self._need(col)
        gone, orig = {fold(x) if fold(x) else x.strip() for x in missing}, f"{col}_original"
        kept = {}

        def one(r):
            v = r[col]
            if blank(v):
                return None
            if isinstance(v, str):
                s = v.strip()
                if (fold(s) or s) in gone:
                    kept[id(r)] = s
                    return None
                if limits and s[:1] in "<>≤≥":
                    kept[id(r)] = s
                    s = s.lstrip("<>≤≥= ")
                for u in strip:
                    s = s[:-len(u)] if s.lower().endswith(u.lower()) else s
                v = s
            v = number(v, decimal_mark)
            return v * Decimal(str(scale)) if scale else v
        self._cells(col, one, why, "to number", True,
                    f"decimal '{decimal_mark}'" + (f"; no figure: {', '.join(missing)}" if missing else "") + ("; keeps the limit of values such as <0.02" if limits else "") + (f"; x {scale}" if scale else ""))
        if kept:
            if orig not in self.cols:
                self.cols.insert(self.cols.index(col) + 1, orig)
            self.private |= {orig} if col in self.private else set()
            for r in self.rows:
                r[orig] = kept.get(id(r), r.get(orig))
            self.steps[-1][-1] += f"; {len(kept)} originals kept in {orig}"
        return self

    def dates(self, col, formats, why, missing=()):
        """formats as in strptime: '%d/%m/%Y', '%d-%b-%y' (ene, feb... too), '%m/%Y'. With several, a value that fits two of them differently stops the recipe"""
        gone = {fold(x) or x.strip() for x in missing}
        native = Counter(isinstance(r.get(col), (dt.date, dt.datetime)) for r in self.rows if not blank(r.get(col)))
        mix = "; mixes Excel dates and dates written as text" if len(native) > 1 else ""
        return self._cells(col, lambda r: None if blank(r[col]) or (fold(show(r[col])) or show(r[col]).strip()) in gone else date(r[col], formats), why, "to date", True,
                           f"{formats}" + (f"; no date: {', '.join(missing)}" if missing else "") + mix)

    def change(self, col, fn, why):
        """Any other rule for a column: fn(row) -> new value. Every different change goes to the log"""
        return self._cells(col, fn, why, "change")

    def add(self, col, fn, why):
        """A new column calculated from the row"""
        self._why(why)
        if col in self.cols:
            raise Stop(f"{self.name} {self._next()}: '{col}' already exists; use change()")
        for r in self.rows:
            r[col] = fn(r)
        self.cols.append(col)
        return self._log("add column", why, len(self.rows), len(self.rows), cols=[col])

    def fill_down(self, col, why):
        """For merged cells: the value is written only in the first row of the group"""
        last = [None]

        def one(r):
            if not blank(r[col]):
                last[0] = r[col]
            return last[0]
        return self._cells(col, one, why, "fill down", True)

    def unpivot(self, keep, names_to, values_to, why):
        """One column per month or place -> one row for each. Empty cells stay as rows, because an empty cell is also information"""
        self._need(*keep)
        self._why(why)
        wide, before, out = [c for c in self.cols if c not in keep], len(self.rows), []
        for r in self.rows:
            for c in wide:
                n = Row({**{k: r[k] for k in keep}, names_to: c, values_to: r[c]})
                n.file, n.at = r.file, r.at
                out.append(n)
        self.rows, self.cols = out, [*keep, names_to, values_to]
        return self._log("columns to rows", why, before, detail=f"{len(wide)} columns: {', '.join(wide)}", cols=[names_to, values_to])

    def drop_rows(self, test, why):
        """Takes out the rows where test(row) is true. All of them stay in data/log/"""
        self._why(why)
        before, t, left = len(self.rows), self._next(), []
        for r in self.rows:
            if test(r):
                self.removed.append([t, r.file, r.at, why, json.dumps({k: show(v) for k, v in r.items() if k not in self.private}, ensure_ascii=False)])
            else:
                left.append(r)
        self.rows = left
        return self._log("remove rows", why, before, detail=f"{before - len(left)} removed")

    def drop_duplicates(self, why, key=None):
        """key: the columns that identify a row; None compares the whole row. Keeps the first.
        With a key, stops if the repeated rows aren't equal in the rest: which one is right is a decision, not a cleaning step"""
        self._need(*(key or []))
        first, bad = {}, []
        for r in self.rows:
            k = tuple(show(r[c]) for c in key or self.cols)
            if k in first and key and any(show(r[c]) != show(first[k][c]) for c in self.cols):
                bad.append(f"{self._ref(first[k])} and {self._ref(r)}")
            first.setdefault(k, r)
        if bad:
            raise Stop(f"{self.name} {self._next()}: same {key} but different content in rows {'; '.join(bad[:15])}{' ...' if len(bad) > 15 else ''}. Look at them and decide with drop_rows()")
        keep = {id(r) for r in first.values()}
        return self.drop_rows(lambda r: id(r) not in keep, why)

    def drop_columns(self, cols, why):
        self._need(*cols)
        self._why(why)
        for r in self.rows:
            for c in cols:
                r.pop(c, None)
        self.cols = [c for c in self.cols if c not in cols]
        return self._log("remove columns", why, len(self.rows), cols=cols)

    def group(self, by, values, why):
        """One row per group. values: {new column: fn(rows of the group)}, e.g. {'toneladas': lambda g: total(g, 'toneladas'), 'n': len}"""
        self._need(*by)
        self._why(why)
        groups, before, out = defaultdict(list), len(self.rows), []
        for r in self.rows:
            groups[tuple(show(r[c]) for c in by)].append(r)
        for g in groups.values():
            n = Row({**{c: g[0][c] for c in by}, **{c: fn(g) for c, fn in values.items()}})
            n.file, n.at = g[0].file, g[0].at
            out.append(n)
        self.rows, self.cols = out, [*by, *values]
        return self._log("group", why, before, detail=f"one row per {', '.join(by)}; raw_row is the first of each group", cols=values)

    def match(self, other, on, take, why):
        """Brings columns from another clean table ('D02-localidades'). on: {column here: column there}.
        Rows without a match stay, empty, and are listed. Stops if the key is repeated there, because rows would multiply"""
        self._need(*on)
        self._why(why)
        there, t = defaultdict(list), self._next()
        for r in load(other):
            there[tuple(r[c] for c in on.values())].append(r)
        twice = [k for k, x in there.items() if len(x) > 1]
        if twice:
            raise Stop(f"{self.name} {t}: {list(on.values())} is repeated in {other}: {twice[:10]}")
        clash = [c for c in take if c in self.cols]
        if clash:
            raise Stop(f"{self.name} {t}: these columns already exist: {clash}")
        lost = defaultdict(list)
        for r in self.rows:
            k = tuple(show(r[c]) for c in on)
            hit = there.get(k, [None])[0]
            if not hit:
                lost[k].append(self._ref(r))
            for c in take:
                r[c] = hit[c] if hit else None
        self.cols += take
        for k, at in sorted(lost.items(), key=lambda x: -len(x[1])):
            self.changes.append([t, ", ".join(on), "(private)" if self.private & set(on) else " · ".join(k), f"(no match in {other})", len(at), " ".join(at[:5])])
        n = sum(map(len, lost.values()))
        return self._log("match", why, len(self.rows), detail=f"with {other} by {on}: {len(self.rows) - n} of {len(self.rows)} rows matched", cols=take)

    def expect(self, what, got, want, tolerance=0):
        """A control: does the sum give the total the document states? It never stops the recipe, it leaves the answer in the log"""
        ok = abs(Decimal(str(got)) - Decimal(str(want))) <= Decimal(str(tolerance))
        return self._log("control", what, len(self.rows), detail=f"{'MATCHES' if ok else 'DOES NOT MATCH'}: calculated {show(got)}, stated {show(want)}")

    def total(self, col, test=lambda r: True):
        return total([r for r in self.rows if test(r)], col)

    def write(self):
        bad = [c for c in self.cols if c in self.private]
        if bad:
            raise Stop(f"{self.name}: personal data can't go in the clean table. Use drop_columns({bad}, why)")
        for d in ("clean", "log"):
            (OUT / d).mkdir(parents=True, exist_ok=True)
        several, target, seal = len(self.files) > 1, OUT / "clean" / f"{self.name}.csv", OUT / "log" / "written.csv"
        marks = {}
        if seal.exists():
            with open(seal, encoding="utf-8-sig", newline="") as f:
                marks = {r["table"]: r["sha"] for r in csv.DictReader(f)}
        if target.exists() and self.name not in marks and not os.environ.get("DATAKIT_OVERWRITE"):
            raise Stop(f"{self.name}: data/clean/{self.name}.csv exists, but data/log/written.csv doesn't say that a recipe wrote it (was data/log/ deleted?). Nothing was written. "
                       "If nobody edited the table, run again with DATAKIT_OVERWRITE=1 before the command (or data_tools.py run --overwrite)")
        if target.exists() and marks.get(self.name) != sha(target.read_bytes()) and not os.environ.get("DATAKIT_OVERWRITE"):
            raise Stop(f"{self.name}: data/clean/{self.name}.csv was edited by hand, and this would erase the edit. Nothing was written. "
                       "Turn the edit into a step of the recipe and then run it with --overwrite (or DATAKIT_OVERWRITE=1)")
        save(target, self.cols + ["raw_file"] * several + ["raw_row"],
             ([r.get(c) for c in self.cols] + [r.file] * several + [r.at] for r in self.rows))
        save(OUT / "log" / f"{self.name}-steps.csv", "step action columns why rows_before rows_after cells_changed detail".split(), self.steps)
        save(OUT / "log" / f"{self.name}-changes.csv", "step column before after times raw_rows".split(), self.changes)
        save(OUT / "log" / f"{self.name}-removed.csv", "step raw_file raw_row why content".split(), self.removed)
        save(seal, ["table", "sha"], sorted({**marks, self.name: sha(target.read_bytes())}.items()))
        print(f"{self.name}: {len(self.rows)} rows, {len(self.cols)} columns, {len(self.steps)} steps, {len(self.removed)} rows removed")


def save(p, head, rows):
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(head)
        w.writerows([show(v) for v in r] for r in rows)


# ---------- figures ----------

def load(name):
    """Rows of a clean table, by its name, or of any CSV of the folder, by its path. Everything is text; use num() or total() to calculate"""
    p = ROOT / name if "/" in name else OUT / "clean" / f"{name}.csv"
    if not p.exists():
        raise Stop(f"there is no {name}: is it the full name, such as D02-short-name, and was its recipe run?")
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def num(v):
    """'' -> None. An empty cell isn't zero"""
    return None if blank(v) else number(v)


def values(rows, col):
    return [x for x in (num(r[col]) for r in rows) if x is not None]


def total(rows, col):
    return sum(values(rows, col), Decimal(0))


FIGURES = []


def figure(id, what, unit, how, uses, decimals=None):
    """Over a function that returns the value, or (value, n), with n = how many rows or values it rests on"""
    def add(fn):
        if any(f[0] == id for f in FIGURES) or not re.fullmatch(r"N\d{2,}", id):
            raise Stop(f"figure {id}: repeated, or not like N01")
        got = fn()
        v, n = got if isinstance(got, tuple) else (got, "")
        if isinstance(v, (int, float, Decimal)) and decimals is not None:
            v = Decimal(show(v)).quantize(Decimal(1).scaleb(-decimals), decimal.ROUND_HALF_UP)
        FIGURES.append([id, what, "no data" if v is None else show(v), unit, n, how, " ".join(uses)])
        return fn
    return add


def write_figures():
    OUT.mkdir(parents=True, exist_ok=True)
    save(OUT / "figures.csv", "id figure value unit n how uses".split(), FIGURES)
    print(f"figures: {len(FIGURES)}")


def order(here, only=()):
    """The recipes in the order they need each other, and figures.py last. With only=['D03'], that one and the ones that use it"""
    ps = {p.stem: p for p in sorted(Path(here).glob("D[0-9]*-*.py"))}
    needs = {n: {o for o in re.findall(r"D\d{2,}-[a-z0-9-]+", re.sub(r"(?m)^\s*#.*", "", p.read_text("utf-8-sig"))) if o in ps and o != n} for n, p in ps.items()}
    done, wait = [], list(ps)
    while wait:
        n = next((n for n in wait if needs[n] <= set(done)), None)
        if not n:
            raise Stop(f"these recipes need each other in a circle: {wait}")
        done.append(n)
        wait.remove(n)
    if only:
        keep = {n for n in done if any(n == o or n.startswith(o + "-") for o in only)}
        for n in done:
            keep |= {n} if needs[n] & keep else set()
        done = [n for n in done if n in keep]
    return [ps[n] for n in done] + [p for p in [Path(here) / "figures.py"] if p.exists()]


def main():
    here = Path(__file__).resolve().parent
    for p in order(here):
        if subprocess.run([sys.executable, str(p)], env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}).returncode:
            sys.exit(f"{p.name} stopped. What comes after it was not redone")


if __name__ == "__main__":
    main()
