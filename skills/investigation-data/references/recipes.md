# Writing a recipe

One recipe per clean table, in `data/recipes/D01-short-name.py`. The name of the file is the name of the dataset, and never changes. Paths are relative to the investigation folder.

```python
from datakit import Dataset

d = Dataset("D01-toneladas", private=["Nombre operario"])
d.read("crudos/toneladas 2024.xlsx", "2024", header=3)
stated = next(r for r in d.rows if r["Localidad"] == "TOTAL")                  # keep it before taking it out
d.drop_rows(lambda r: r["Localidad"] == "TOTAL", why="total row, not an observation")
d.drop_columns(["Nombre operario"], why="personal data")
d.trim()
d.rename({"Localidad": "localidad"})
d.fill_down("localidad", why="merged cells")
d.replace("localidad", {"Kenedy": "Kennedy"}, why="same district, misspelled")
d.unpivot(["localidad"], "mes", "toneladas", why="one column per month")
d.dates("mes", "%b-%y", why="'ene-24' to 2024-01")
d.numbers("toneladas", decimal_mark=",", missing=["ND"], why="decimal comma; ND means no report, note under the table")
d.expect("January against the TOTAL row", d.total("toneladas", lambda r: r["mes"] == "2024-01"), stated["Ene-24"])
d.write()
```

`why` is read by whoever checks the investigation. Give the evidence (a note in the file, page 3 of the reply), not only the intention. Write it in the language of `DATA.md`.

## Reading

| | |
|---|---|
| `read(path, sheet, header=1, names, delimiter, encoding)` | CSV, TSV, XLSX, JSON, GeoJSON (points give `lon`, `lat`), SQLite, and any of them inside a ZIP: `"anexos.zip!/tabla.csv"`. `header` is the row number in the file, `[3, 4]` for a header in two rows, or `0` with `names=[...]` if there is none |
| `read()` again | Adds the rows of another file underneath, matching columns by name. For the same table split by year or month. Rename first if the names differ |
| `d.rows`, `d.cols` | To look, not to edit: what is changed there leaves no trace |

## Steps

| | |
|---|---|
| `trim()` | Extra spaces |
| `rename({old: new})` | Short names, without accents or spaces |
| `replace(col, {old: new}, why)` | One by one, exact. Stops if an old value isn't there |
| `numbers(col, why, decimal_mark, missing, limits, strip, scale)` | `limits=True` for `<0,02`. `strip=[" t"]` takes the unit off. `scale=1000` converts it: say from what to what. What wasn't a plain number stays in `<col>_original` |
| `dates(col, formats, why, missing)` | Codes of `strptime`; `%b` understands *ene*, *enero*, *Jan*. The result is as precise as the original: `%m/%Y` gives `2024-03` |
| `change(col, fn, why)` | Any other rule: `lambda r: ...` receives the row |
| `add(col, fn, why)` | A new column |
| `fill_down(col, why)` | Merged cells |
| `unpivot(keep, names_to, values_to, why)` | Columns to rows |
| `drop_rows(test, why)` | They stay in `data/log/` |
| `drop_duplicates(why, key)` | With a key, stops if the repeated rows differ |
| `drop_columns(cols, why)` | |
| `match("D02-name", on={here: there}, take=[...], why)` | Brings columns from another clean table. Rows without a match stay, and are listed |
| `group(by, {new: fn}, why)` | One row per group: `{"toneladas": lambda g: total(g, "toneladas"), "n": len}` (import `total`) |
| `expect(what, got, want, tolerance)` | A control against a figure the document states |

Several of them stop with a list of the values that don't fit the rule. That is their purpose: a value nobody expected has to be looked at. Don't get round it with a `try`, or with a `change` that turns whatever fails into an empty cell. If a rule isn't in the table, write it with `change`, `add` or `drop_rows`, so that it goes to the log.

Empty is `None` inside the recipe and an empty cell in the CSV. Numbers are `Decimal`, so that money doesn't lose cents.

## What the log keeps

| File in `data/log/` | |
|---|---|
| `D01-name-steps.csv` | Each step: what, why, rows before and after, cells changed |
| `D01-name-changes.csv` | Each different value before and after, how many times, and in which rows of the raw file. For numbers and dates, the first 40 and how many more |
| `D01-name-removed.csv` | Each row taken out, whole, with its row in the raw file |

The clean table carries `raw_row` (and `raw_file` if there are several), so any row can be looked up in the original. Columns declared `private` never reach the logs.

## Figures

All in `data/recipes/figures.py`, one function each, in the order of their ID:

```python
from datakit import figure, load, num, total, values, write_figures

@figure("N01", "Toneladas recogidas, ene-abr 2024", "t", "suma de toneladas; 2 celdas sin reporte quedan fuera", uses=["D01"], decimals=1)
def _():
    rows = [r for r in load("D01-toneladas") if r["mes"] < "2024-05"]
    return total(rows, "toneladas"), len(values(rows, "toneladas"))

write_figures()
```

It returns the value, or `(value, n)`, where *n* is what it really rests on, without the empty cells. The cells `load` gives are text: `num(r["toneladas"])` gives a `Decimal` or `None`, and `None` isn't zero. `load("fieldwork/data/records.csv")` opens a table of another skill.

A ranking or a series is one figure per value that will be cited, or a small table: another recipe with its own `D##`, which reads `data/clean/D01-toneladas.csv` and uses `group`.
