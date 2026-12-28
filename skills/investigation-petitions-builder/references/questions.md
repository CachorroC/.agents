# From a gap to a question

Contents: 1 What makes a question hard to evade · 2 What to ask for · 3 Weak and strong · 4 What to avoid · 5 The type and its term · 6 Order and size of a letter · 7 Before showing it

## 1. What makes a question hard to evade

A reply is judged later by comparing it with the question. If the question has edges, a gap in the reply shows. Each request names:

1. **The thing**: a document or a dataset with the name the entity uses. Look for it in the folder: contracts name their own reports (*informe mensual de interventoría*, *acta de recibo final*, *formato de inventario*). A name taken from the entity's own paper leaves no room for "no es claro lo solicitado".
2. **The period**: from which date to which date, or "for contract X, from its start to its liquidation".
3. **The place**: stretch, canal, localidad, with the limits the entity uses.
4. **The fields**: which columns, so that a total can't stand in for the table. "Discriminado por especie, cantidad, tramo y fecha de siembra."
5. **The format**: `.xlsx` or `.csv` for tables, with coordinates if they exist; legible PDF for signed documents.

And one thing per item. If two things belong together, use a), b), c): a reply that skips b) then shows it.

Close every letter with what to do when it doesn't exist, isn't theirs, or is reserved; `drafts.md` has the text. "It doesn't exist" is an answer, and sometimes the finding.

## 2. What to ask for

Work back from what the story must be able to say.

| To establish | Ask for | Who tends to hold it |
| --- | --- | --- |
| What was promised | Technical annex, specifications, approved designs and their changes | Whoever signed the contract |
| What was delivered | Actas de recibo, inventory, supervision reports with photos | Supervisor or interventoría, through the contracting entity |
| What it cost | Payments made with date and concept, additions with their justification, unit prices | Contracting entity |
| Who decided, and why | The document that holds the reason: technical concept, minutes of the committee, justification study | Whoever signed the decision |
| Whether it was allowed | Permits, resolutions, conditions imposed and their follow-up visits | The authority that grants it |
| Whether anyone checked | Visits, reports, findings, sanction proceedings opened and closed | The authority that controls |
| Whether they knew | Complaints received by date and place, and how each was closed; internal alerts | Each entity that received them |
| What happened later | Maintenance logs, replacements, volumes, monitoring results with points and dates | Whoever maintains |
| What a table means | Data dictionary, method, date of the cut, office in charge | Whoever keeps the table |

It is a starting point: the best question is usually the one that the documents of *this* folder suggest, such as the annex that a report mentions and nobody attached.

## 3. Weak and strong

**A purpose instead of a document**
Weak: `Informar cómo se seleccionaron las especies de las materas.`
Strong: `Copia del documento técnico que sustentó la selección de las especies vegetales instaladas en las materas del contrato <número>, con su fecha, sus autores y los conceptos emitidos por otras entidades.`
The weak one is answered with a paragraph on biodiversity.

**Three questions in one**
Weak: `Informar los contratos, los pagos y los sitios intervenidos.`
Strong: `Relación de los contratos de mantenimiento de <canal> vigentes entre 2022 y 2024, en formato .xlsx, con: a) número de contrato y de proceso en SECOP; b) valor inicial, adiciones y pagos realizados con su fecha; c) puntos intervenidos con coordenadas, fecha y volumen retirado en m³.`

**A yes or no**
Weak: `¿La entidad hace seguimiento a la mortalidad de las plantas?`
Strong: `Registros de mortalidad y reposición de plantas de <lugar> desde <fecha>, por especie, cantidad, tramo y fecha. Si no se lleva ese registro, que se indique expresamente y se informe qué dependencia debe llevarlo.`

**An accusation**
Weak: `Explicar por qué se plantaron especies invasoras.`
Strong: `Listado de las especies plantadas, con nombre científico, cantidad y proveedor, y copia del concepto de la autoridad ambiental sobre ellas, si existe.`
The weak one announces the story, assumes what has to be proven, and asks for an opinion.

**Something the folder already has**
Weak: `Informar el valor del contrato <número>.`
Strong: `El contrato <número> fue adicionado el <fecha>. Copia de la justificación técnica y del concepto del supervisor que sustentaron esa adición.`
Showing what is already known, when it is public, tells the official that a vague reply will be noticed.

Never fill in these models from imagination: numbers, dates and names come from the folder or stay as marks.

## 4. What to avoid

- **Opinions and legal interpretations**: "qué opina", "es legal", "por qué". They can turn the petition into a *consulta*, with 30 days. Ask for the document that holds the reason.
- **Work the entity has no duty to do**: an analysis, a comparison, a map that doesn't exist. Ask for the raw records and do the analysis yourself, in `investigation-data`.
- **"Toda la información sobre..."**: invites a refusal for being too broad, or a box of irrelevant paper.
- **Personal data that the story doesn't need.** If a table has some, say that names and documents can be redacted, so that they can't be the reason to refuse the rest.
- **What gives the story away**: the hypothesis, what a source said, what a visit saw. If the question can't be understood without it, tell the user before proposing it. A trick that works: ask for the series or the whole set (all the planters of the avenue), not only for the case you suspect.
- **Right of reply disguised as a petition.** Putting a finding to an entity for its version is another moment, near publication, and `investigation-factcheck` says who is owed it.

## 5. The type and its term

The type picked in the portal should match what the letter asks for, because the term depends on it. Write it in the draft (`- Type:` / `- Tipo:`).

| Type | Term | When |
| --- | --- | --- |
| `general` | 15 business days | The general rule, and most letters: they ask for information of several kinds |
| `documents` | 10 | Only documents or information that exist and can be copied. Silence makes them due |
| `consultation` | 30 | An opinion or interpretation. Avoid it |

If a letter mixes them, the longer term will end up governing in practice. When a few documents are urgent, a separate `documents` letter gets them sooner: propose it.

## 6. Order and size of a letter

- First what can be answered with a file, then what needs somebody to look for it. If the first item is hard, the whole letter waits for it.
- Group by the office that would answer, because inside the entity the letter is divided by office.
- There is no legal maximum, but past some 10 or 12 requests replies get thinner. Propose a division.
- State the subject in the *Ref* neutrally: `Información sobre el contrato <número>`, not `Irregularidades en...`.

## 7. Before showing it

Read each question three times:

1. **As the official**: which is the shortest reply that technically answers? If it is useless to the story, the question is still open somewhere. Close it.
2. **As the tracker**: with the reply in hand, could anyone tell *answered* from *partial* without arguing?
3. **As the journalist**: if they send exactly this, what sentence of the story could be written? If none, drop it.
