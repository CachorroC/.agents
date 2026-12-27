# SECOP open data: what each table says and where it misleads

Checked against datos.gov.co on 2026-12-26, with real contracts. If a dataset returns an error, its ID or columns may have changed: look for it by name in the portal ("SECOP II - Adiciones") and tell the user.

## Contents
1. How the numbers connect
2. Tables
3. Traps
4. Reading in a browser
5. When the portal isn't enough

## 1. How the numbers connect

SECOP II uses several IDs for one trail:

| ID | What it is | Where it appears |
|---|---|---|
| `CO1.BDOS.n` | The process file (*portafolio*) | `proceso_de_compra` in contracts, `id_del_portafolio` in processes, `proceso` in files |
| `CO1.REQ.n` | One **phase** of the process | `id_del_proceso` in processes, `id_procedimiento` in proponents |
| `CO1.NTC.n` | The public notice | Only in the link of the process page (`noticeUID=`) |
| `CO1.PCCNTR.n` | The contract | `id_contrato` everywhere |
| `CO1.CTRMOD.n` | One modification | `identificador` in additions, `identificador_modificacion` in modifications |

From a contract: contract → `CO1.BDOS` → its phases `CO1.REQ` → the proponents of each phase. `fetch --contract` prints the process, and `fetch --process` does the rest.

If you only have the page link (`CO1.NTC`), open it and copy the process reference, or search by the entity and the object.

**One process, several contracts.** A tender by groups or lots (*grupos*, *lotes*) has one `CO1.BDOS` and one contract per lot. The proponents and the base price are those of the whole tender. Don't assign them to a single contract without saying so.

SECOP I uses the *constancia* (`21-15-12242613`) for the process, and `id_adjudicacion` for each contract.

## 2. Tables

| Question | SECOP II | SECOP I |
|---|---|---|
| Contract, value, dates, contractor, supervisor | Contratos Electrónicos `jbjy-vk9h` | Procesos de Compra Pública `f789-7hwg` |
| Process, phases, base price, award | Procesos de Contratación `p6dx-8zbt` | the same `f789-7hwg` |
| Bidders | Proponentes por Proceso `hgi6-6wh3` | Proponentes `tauh-5jvn` (has *calificación*) |
| Value of each offer | Ofertas Por Proceso `b28v-edj8` (2023-2024), `wi7w-2nvm` (2025-2026) | only in the documents |
| Members of a consortium | Grupos de Proveedores `ceth-n4bn` (`codigo_grupo` = `codigo_proveedor`) | only in the documents |
| Additions and changes | Modificaciones a contratos `u8cx-r425` and Adiciones `cb9c-h8sn` | Adiciones `7fix-nd37` |
| Suspensions | `u99c-7mfm` | only in the documents |
| Progress, invoices, payments, guarantees | `mfmm-jqmq`, `ibyt-yi2f`, `uymx-8p3j`, `gjp9-cutm` | only in the documents |
| Documents and their links | Archivos Descarga, one table per period | Archivos Descarga, `74ni-nmpe`, `8kpz-m6cc`, `ps88-5e3v` |
| Fines | on the contract page and in the documents | Multas y Sanciones `4n4q-k399` |

## 3. Traps

Each of these produces a wrong figure that looks right.

- **`valor_modificacion` is the new total, not the amount added.** Contract IDU-1791-2021 shows 36.376.559.963 and then 45.173.559.963: the second change added 8.797.000.000, not 45 thousand million. `additions` does the subtraction.
- **`valor_del_contrato` is today's value and includes the additions.** The initial value is in the signed contract. The award value is a reference, not a substitute.
- **`dias_adicionados` isn't a reliable sum.** In the contracts checked it repeated the last extension: three changes of 45 days still showed 45. Add up the signed extensions.
- **Only `Publicado` counts.** The table also keeps modifications that are cancelled, rejected, in draft or waiting for the contractor, with their values.
- **The type of change is unreliable.** Real additions of value appear as `Modificacion General`. Decide from the change in the total and from the document, never from `tipo`.
- **`1` means "not filled in".** Values of `1` or `1.000000` are placeholders.
- **`No definido`, `No Definido`, `0`** mean that the entity didn't fill in the field. A supervisor `No definido` doesn't mean there was none, and `valor_pagado` 0 doesn't mean that nothing was paid. The finding, if any, is that the entity doesn't publish it.
- **Consortia have no NIT here.** Use `codigo_proveedor` and the members table. The same consortium can appear with two names: `C CICLORUTAS BOG` in contracts and `CONSORCIO CICLORUTAS BOG GRUPO 5` in the award.
- **NITs may include the check digit** (`8001136727` for `800113672`). Compare the first nine digits.
- **Proponents are listed by phase.** The observations phase shows zero; look at the phase in which offers were presented. That someone is on the list doesn't mean that the offer was valid.
- **The offers tables start in 2023.** For earlier tenders, the values are in the evaluation report.
- **The tables are updated on their own schedule**, so two of them can disagree for days. The document signed on the platform prevails.
- **Some contracts are only in the processes table.** On 2026-12-27 the contracts table had none of the EAAB signed after June 2023. `search` looks in both; `fetch --process` brings what there is.
- **An empty table isn't proof** that there were no suspensions, fines or invoices. Write "none registered in SECOP on <date>".

## 4. Reading in a browser

When `fetch` prints `NO ACCESS`, it lists the links. Open them in a browser and gather the rows with a script on a datos.gov.co page (`fetch('/resource/<id>.json?...')` works there). Some tools cut long strings or block results that contain links: ask for fewer columns, or leave the link columns out.

Write the rows exactly as they come to a file **outside** the investigation folder:

```json
{"contrato": [{"id_contrato": "CO1.PCCNTR.1", "...": "..."}], "modificaciones": [], "adiciones": []}
```

`[]` means that you looked and it was empty. Leave out what you didn't look at. Then `fetch <folder> --contract <id> --from <file>` removes personal data, compares with the previous copy and saves it. Don't save the raw table in the folder: it publishes people's ID and bank account numbers.

If there is no browser either, give the user the links.

## 5. When the portal isn't enough

The tables have no specifications, no reasons for an addition and often no supervisor. Those are in the documents: *estudios previos*, *anexo técnico*, *informe de evaluación*, *minuta*, *otrosí*, *acta de inicio*, *informes de supervisión o interventoría*, *acta de recibo* and *liquidación*. The snapshot of the process lists them by name, with `n_mero_de_contrato` when they belong to one contract.

Choose the ones that answer a gap, tell the user which and why, and ask before downloading. Save them in `secop/documentos/`. A document that isn't on the list may be on the process page or never published; that goes in section 8 and in a petition.
