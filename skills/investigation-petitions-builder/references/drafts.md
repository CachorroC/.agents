# Drafts

Always in Spanish. Short, firm and polite: the reader is an official with a pile of these, or a judge who will read it later. Each one must work on its own, without REQUESTS.md or the tracker beside it.

## Rules

- **Cite what the entity did, with its own words and number**: filing number, date, page. No adjectives. "No responde el numeral 3" is stronger than "evade maliciosamente".
- **Ask only for what is missing**, numbered, and say next to each item what was asked and what came back. Repeating questions that were answered lets the entity refer to its earlier answer.
- **Close the way out that was used.** Generality: ask for the figure, with unit and period. Link: ask for the file, or the exact record. Aggregate: name the columns of the table. Unusable format: name the format. Someone else's job: ask for the transfer and its proof. "It doesn't exist": ask for that to be certified, and for which office should produce it.
- **If the question was badly put, rewrite it** more narrowly, and don't blame the entity.
- **One draft per remedy.** An insistence that also asks for new things confuses the court.
- **Only law from `legal.md`**, and only the articles that do some work in this case.
- **Nothing that reveals the hypothesis or a source.** Ask for documents, don't argue the story. If a question needs context that would show what the journalist knows, warn the user.
- **Marks for whatever isn't in the folder**: `[POR CONFIRMAR: ...]`, `[FALTA: ...]`. They come out highlighted in the Word file. The journalist's own data never goes here: the template has it.
- The template already declares that the letter is presented in the exercise of journalism, so every letter says it. Don't repeat it in a draft, and don't add a request for priority handling (art. 20) unless the user asks.

## Fields

The script reads these fields from section 4 of `REQUESTS.md` and puts each one in its place in the template. The names are fixed, in bold and in Spanish. One paragraph or numbered item per line. The lines with a dash are ours and don't go in the letter; the script adds `Document` and `File at` under the title.

```markdown
### D2 · Petición de seguimiento · EAAB · P01.1, P01.2b
- Answers: G04, G05 · M02
- Type: general
- Radicar antes de: ... Why this route.
- Approved: 2026-12-28

**Entidad:** Empresa de Acueducto y Alcantarillado de Bogotá
**Ref:** Derecho de petición. Información pendiente del radicado E-2026-104512
**Petición:**
...
**Fundamentos:**
...
**Anexos:**
1. Copia de la petición con radicado E-2026-104512 `derechos-peticion/peticion-eaab.pdf`
```

`Answers` (`Responde a`) names the needs of section 2 and, for a letter that the tracker asked for, its move. `Type` (`Tipo`) is `general`, `documents` or `consultation`. `Approved` (`Aprobada`) exists only once the user said yes: without it there is no Word file. In the title, the questions (`P01.1`) go only in letters that follow a petition.

The second part of the title is the **short name of the institution**, and it becomes the name of its folder. Take it from the *Folder* column of `bogota-te-escucha.md`, which has the 61 entities of the portal, and use the same one in every petition, because the tracker uses it too: JBB, EAAB, SDA. For the ones that aren't there, the usual acronym (CAR) or a short name (`Alcaldia Local de Suba`). If `derechos_de_peticion/` already has a folder for that institution, use that name.

| Field          | What it is                                                                                                                                                                                                                                                                        |
| -------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `Entidad`      | Required. The full name, the one in `bogota-te-escucha.md` with normal capitals, and the office if the reply was signed by one                                                                                                                                                                                                            |
| `Ref`          | What follows "Ref: ". Without it, the template's "Derecho de Petición" stays                                                                                                                                                                                                      |
| `Petición`     | Required. The text under the title PETICIÓN                                                                                                                                                                                                                                       |
| `Fundamentos`  | Only the grounds to **add**. The template already has three (Constitution, arts. 13, 20, 23 and 74; Ley 1437, arts. 5 and 13 to 33; Ley 1755), and these are numbered from 4 on. For information requests: `Ley 1712 de 2014, de transparencia y acceso a la información pública` |
| `Anexos`       | Documents that are in the folder and go with the petition, one per line: what it is, then its path in backticks. The Word file shows the description and the file name, and the file is copied to `anexos/`. Without the field, "Ninguno." and no folder                          |
| `Título`       | Replaces the title PETICIÓN. Only for a recurso                                                                                                                                                                                                                                   |
| `Introducción` | Replaces "hago uso de mi derecho fundamental de petición" in the first sentence. Only for a recurso: `interpongo recurso de insistencia, previsto en el artículo 26 de la Ley 1437 de 2011`                                                                                       |

Don't write the date, the greeting, the name, the notification address or the closing: they are in the template.

## First petition

`### D1 · Derecho de petición · JBB`. The numbered requests, written as `questions.md` says, whether they come from the plan or from a gap in the folder. Leave out the plan's working notes ("purpose", "what the answer could show"), since they reveal the hypothesis, and our own numbers (`G01`). Two letters to one institution need a subject in the title, `### D3 · Derecho de petición contratos · IDU`, so that their folders can be told apart (`D3_nueva_contratos/`). If the title names the petition that the letter follows (`· P03.1`), the folder says so: `D4_sigue-P03_contratos/`. Without one, the folder takes its name from `Ref`.

```text
**Petición:**
Solicito la siguiente información y copia de los siguientes documentos:
1. <Documento o base de datos>, <período>, <lugar>, con <campos>, en formato <.xlsx/.csv/PDF legible>.
2. ...
Si alguna información no existe, solicito que se indique expresamente y se informe qué dependencia o entidad debe tenerla. Si otra entidad es competente, solicito el traslado previsto en el artículo 21 de la Ley 1437 de 2011 y copia del oficio remisorio. Si alguna parte se considera reservada, solicito que se indique la norma y se entregue la parte restante (artículo 25 de la Ley 1437 de 2011 y artículo 21 de la Ley 1712 de 2014).
```

## A. Follow-up petition

```text
**Petición:**
El <fecha> radiqué la petición <no.>. El <fecha> la entidad respondió con el oficio <no.>, que no resolvió los puntos que se indican a continuación. Esta petición no es reiterativa en los términos del artículo 19 de la Ley 1437 de 2011, porque se limita a lo que no fue resuelto.
Solicito:
1. <Qué se pide, período, lugar, campos y formato>. Se pidió en el numeral <n>. La respuesta indicó: «<cita breve>» (p. <n>), lo cual no contiene <lo que falta>.
2. ...
Si la información no existe, solicito que se indique expresamente y se informe qué dependencia o entidad debe tenerla. Si otra entidad es competente, solicito el traslado previsto en el artículo 21 de la Ley 1437 de 2011 y copia del oficio remisorio. Si alguna parte se considera reservada, solicito que se indique la norma y se entregue la parte restante (artículo 25 de la Ley 1437 de 2011 y artículo 21 de la Ley 1712 de 2014).
```

## B. Requerimiento: the term is over

`Ref`: `Requerimiento de respuesta. Radicado <no.>, término vencido el <fecha>`. `Petición`:

1. Filing number, date received, type, and date on which the term ended.
2. That no reply has been received, or the extension that wasn't valid and why.
3. **If documents were asked for**: that under art. 14, num. 1, the request is understood as accepted, that delivery can no longer be refused, and that the copies had to be delivered within the following three days. List the documents.
4. The request: an answer on the substance, immediately, and the name of the office in charge of the petition.
5. One sentence, without threats: that otherwise the petitioner will use the constitutional and disciplinary mechanisms the law provides.

Before drafting it, tell the user to check the spam folder, the entity's portal and the email address given for notifications. A requerimiento for a reply that had already arrived costs credibility.

## C. Insistencia: refusal by reserve

`Entidad` is the entity, not the court. `Título`: `Recurso de insistencia`. Use `Introducción`. `Ref`: `Recurso de insistencia (art. 26 de la Ley 1437 de 2011). Respuesta <no.> al radicado <no.>`. `Petición`:

1. **Lo pedido**: the exact request that was refused.
2. **La negativa**: what the entity said, quoted, with the provision it invoked, or the fact that it invoked none. Date of notification, to show that the insistence is in time.
3. **Razones**, only those that apply: it cites no precise provision; the provision doesn't cover this information; the harm isn't shown (art. 28 of Ley 1712); no partial version was given (art. 21); the information is already public elsewhere, with the file that proves it.
4. **Interés público**: one or two sentences, from the subject of the petition and without the hypothesis.
5. **Solicitud**: that the file be sent to the competent court, naming it, for it to decide; that the petitioner receive proof of it; and, in any case, that the part that isn't reserved be delivered.

If defence, national security or international relations are invoked: `Recurso de reposición y, en subsidio, de insistencia`, citing also art. 27 of Ley 1712, and within 3 days.

## D. Reposición, or apelación en subsidio

Only against a decision that admits it. State the act, its number and date of notification, the reasons, what should be decided instead, the evidence, and the notification address (CPACA arts. 74 to 77). If the reply itself said which recursos it admits, quote it.

## E. Tutela

Only if the user asks. It goes to a judge, so it doesn't use the template: write it apart. Facts in order with their documents, the right that was breached, the request, the evidence, and the statement under oath that no other tutela has been filed over the same facts, which only the petitioner can make. Recommend that a lawyer or a consultorio jurídico review it.
