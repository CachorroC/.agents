---
name: academic-paper-highlighter
description: Analyze an academic paper PDF and produce a colour-coded highlighted PDF plus a DOCX synthesis that opens with a narrative, APA 7-cited summary of the paper (thesis, hypotheses, arguments, key data and findings, conclusions), using a fixed ten-colour scheme (thesis, objectives, arguments, methodology, keywords, definitions, conclusions, results, limitations, theoretical framework). Use this skill whenever the user uploads or points to an academic paper, article, journal PDF, thesis chapter, or research document and asks to analyse, highlight, colour-code, mark up, dissect, break down, summarise by sections, or extract the key parts of it, even without saying "highlight" or naming colours. Also use it when the user asks for a structured reading of a paper's thesis, objectives, methodology, findings, or conclusions, or asks to prepare a paper for study, review, or a literature matrix. Also use it for a scholarly summary, síntesis or resumen of a paper with APA citations. Works in Spanish and English.
---

# Academic Paper Highlighter

Turn an academic paper into two artefacts: a highlighted PDF and a structured DOCX synthesis.

## Output

Create a folder named after the paper (from `<originalname>`, sanitized for filesystem safety — strip characters invalid on Windows/macOS/Linux and collapse whitespace) as a sibling of the source PDF. If the user names another output directory, create the folder there instead. If a folder with that name already exists, append `_v2`, `_v3`, and so on — never overwrite existing output.

Inside that folder, write:

1. `<originalname>_highlighted.pdf` — original PDF with real highlight annotations
2. `<originalname>_analysis.docx` — a narrative, APA 7-cited summary of the paper, followed by the structured condensation of everything highlighted

When done, report the **absolute path of the folder** and both files in chat. Open them with the system viewer (`xdg-open` on Linux, `open` on macOS, `start` on Windows) only if the user asks.

Keep intermediate artefacts (extracted text dumps, test renders, helper scripts written for this run) in a temporary directory created with `mktemp -d` (or Python's `tempfile.mkdtemp()`), not in the user's folders. Delete it at the end unless the user wants to inspect it.

## Step 0 — Check the environment

This skill runs on the user's own machine, so dependencies may be missing. Before anything else, run the bundled checker:

```bash
python3 ~/.claude/skills/academic-paper-highlighter/scripts/check_env.py
```

It reports which Python packages and system binaries are available and prints the exact install commands for anything missing. Required: `pymupdf`, `python-docx`. OCR only: `pytesseract`, `pdf2image`, plus the `tesseract` binary (with the `spa` language pack for Spanish papers) and `poppler` (`pdftoppm`).

If something is missing, show the user the install command and let them approve it. Don't silently install into the system Python. Choose where to install in this order:

1. If the working directory has an active or obvious virtual environment (`.venv/`, `venv/`, `$VIRTUAL_ENV` set, or a `uv` project), install there.
2. If `uv` is available, use `uv pip install` into a dedicated venv, e.g. `~/.claude/skills/academic-paper-highlighter/.venv`, and run the scripts with that venv's Python.
3. Otherwise run `python3 -m pip install --user <pkg>`. If pip refuses with an "externally-managed-environment" error (PEP 668, common on Debian/Ubuntu), create a venv instead of reaching for `--break-system-packages`.

Use the same interpreter for every script in the run. Mixing interpreters is the most common cause of "module not found" errors partway through.

## Language

Work in the paper's own language. If the paper is in Spanish, write the DOCX in Spanish and recognise Spanish structural cues (`Resumen`, `Palabras clave`, `Planteamiento del problema`, `Marco teórico`, `Metodología`, `Hallazgos`, `Discusión`, `Conclusiones`). Never translate quoted passages — quotes are always verbatim in the source language.

## Step 1 — Read the whole paper before highlighting anything

Extract the full text and read it end to end first. Do not highlight incrementally while reading. The thesis cannot be identified correctly until the conclusions have been seen, and an argument cannot be told from a finding until it is clear what the study actually measured.

Then give the user a short orientation note (5–10 lines) before touching the PDF: what kind of paper this is (empirical, theoretical, review, case study, methodological), its disciplinary field, its structure, and where the thesis appears to sit. This is a checkpoint — a misidentified thesis propagates into every downstream category, so give the user the chance to correct it.

While reading, also collect the bibliographic metadata the DOCX will need for APA 7: every author (surname and initials), year, full title, journal or book, volume, issue, page range, and DOI or URL. It is usually on the first page, in the header/footer, or on the journal's cover page. Note too whether the printed page numbers match the PDF page index — most journal articles start at a page like 213, not 1, and citations must use the printed numbers.

If the PDF has no text layer (scanned images), stop and say so. Highlighting is impossible without a text layer; offer to OCR it first with `pytesseract` + `pdf2image`. OCR also needs the `tesseract` and `poppler` system binaries, which pip cannot install (use `apt install tesseract-ocr tesseract-ocr-spa poppler-utils`, `brew install tesseract tesseract-lang poppler`, or the Windows installers). A better route is to produce a searchable PDF with `ocrmypdf -l spa+eng input.pdf input_ocr.pdf` if it is installed, because it creates a real text layer that PyMuPDF can then highlight.

## Step 2 — Categories

| Category | Colour | Hex | RGB (0–1) | Opacity |
|---|---|---|---|---|
| Thesis / central claim | Purple | `#9966CC` | `(0.60, 0.40, 0.80)` | 0.40 |
| Objectives, research questions, hypotheses | Pink | `#FF7FBF` | `(1.00, 0.50, 0.75)` | 0.40 |
| Arguments / main explanations | Green | `#7FD97F` | `(0.50, 0.85, 0.50)` | 0.40 |
| Methodology | Yellow | `#FFE14D` | `(1.00, 0.88, 0.30)` | 0.40 |
| Keywords & main topics | Light blue | `#8FD8F2` | `(0.56, 0.85, 0.95)` | 0.40 |
| Definitions | Dark blue | `#1F3D99` | `(0.12, 0.24, 0.60)` | 0.28 |
| Conclusions | Dark orange | `#CC5500` | `(0.80, 0.33, 0.00)` | 0.28 |
| Results / findings | Teal | `#3FBFB0` | `(0.25, 0.75, 0.69)` | 0.40 |
| Limitations, gaps, future research | Salmon | `#FF9E80` | `(1.00, 0.62, 0.50)` | 0.40 |
| Theoretical framework & key sources | Tan | `#C8A96E` | `(0.78, 0.66, 0.43)` | 0.40 |

The two dark colours use lower opacity deliberately — at 0.40 they render nearly opaque over black text in most viewers and make the passage unreadable. Do not raise them.

### What each category means

- **Thesis** — the single central claim the paper defends. Usually 1–3 sentences across the whole document. More than three purple passages means arguments are being mislabelled as thesis.
- **Objectives** — what the study set out to do, including research questions and hypotheses (grammatical variants of the same move). Distinguished from thesis by tense and function: objectives are what the author *intends*, the thesis is what the author *asserts*.
- **Arguments** — reasoning connecting evidence to the thesis. Claims, justifications, interpretive moves, explanations of *why*.
- **Methodology** — design, sample, instruments, procedures, analytical techniques, corpus, period covered, inclusion criteria, ethics statements.
- **Keywords & main topics** — the declared keyword list plus recurring core concepts that organise the paper. Short spans only, never full sentences.
- **Definitions** — passages explicitly defining or delimiting a term, including definitions the author borrows and attributes.
- **Conclusions** — what the author concludes, including implications and recommendations. Not the same as results.
- **Results** — what was observed or found, before interpretation. In a theoretical paper this may legitimately be empty; say so rather than forcing it.
- **Limitations** — acknowledged weaknesses, scope restrictions, gaps in the literature, explicit calls for future research.
- **Framework & key sources** — the theoretical tradition the paper thinks with, and the authors doing load-bearing work (not every citation).

### Overlap rule

Never apply two highlights to the same span; layered translucent colours produce unreadable mud. When a passage fits two categories, the more specific wins. Precedence, highest first:

**Definitions → Keywords → Thesis → Objectives → Conclusions → Results → Methodology → Limitations → Framework → Arguments**

Green is residual and yields to everything. If a long sentence contains a definition inside a broader argument, split the span: defining clause dark blue, remaining clause green.

## Step 3 — Highlight

Use **PyMuPDF** (package `pymupdf`; import as `pymupdf`, or `fitz` on versions older than 1.24). Do not use pypdf — it cannot create highlight annotations.

Highlight *spans*, not whole paragraphs. A highlight covering an entire page teaches nothing. Target 15–25% of the document; above 35% it is over-marked and should be tightened to the sentences that actually carry meaning.

```python
import pymupdf

doc = pymupdf.open(src)
page = doc[i]                          # hold the page in a variable — see below
quads = page.search_for(snippet, quads=True)
annot = page.add_highlight_annot(quads)
annot.set_colors(stroke=(0.60, 0.40, 0.80))
annot.set_opacity(0.40)
annot.set_info(title="THESIS", content="short note on why this span matters")
annot.update()
doc.save(out)
```

### Three failure modes that are silent

- **Never write `doc[i].add_highlight_annot(...)` inline.** The page object is garbage-collected immediately, the annotation unbinds from its page, and it either raises `annotation not bound to any page` or saves a file with the highlight missing. Always bind the page to a variable that stays alive.
- **`set_info(title=...)` is what labels the annotation.** Mutating `annot.info` in place does not persist. Use the category name in caps — it turns the annotation sidebar in Acrobat/Preview into a navigable index.
- **`annot.update()` must be called** after setting colours and opacity, or the appearance stream is not regenerated.

### Text matching is where this task actually fails

`search_for` needs a character-exact match against the PDF's text layer, which often differs from the extracted text: hyphenated line breaks, ligatures (fi, fl), double spaces in justified two-column layouts, non-breaking spaces, smart quotes, en-dashes.

- Search short distinctive fragments (6–12 words), not whole sentences. Long strings fail far more often.
- On zero quads: retry with a shorter fragment, then with the fragment split at the likely line break, then with quotes and dashes normalised.
- Still failing: locate the passage via `page.get_text("words")` and build the rect from word coordinates.
- **Never fabricate a rectangle from estimated coordinates.** A highlight in the wrong place is worse than a missing one.

### Legend page

Append a final page to the output PDF with a swatch of each colour, its category name, and the count of highlights in that category, so the file is self-explanatory months later.

## Step 4 — Verify before delivering

Reopen the saved PDF, count annotations actually present per page, compare against what was intended. Then report in chat:

- total highlights applied, by category
- approximate percentage of document highlighted
- **every passage intended but not matched**, quoted, with page number and reason

That last item is not optional. Silent partial failure is the main way this task goes wrong; a short honest list beats discovering gaps later.

## Step 5 — The DOCX

Use `python-docx`. The document has two parts, in the paper's own language: a **narrative summary** written as continuous scholarly prose, then the **categorised extraction** of verbatim highlights. The summary comes first because it is what the reader will actually read to understand the paper; the extraction beneath it is the evidence base they can check it against.

```
[Paper title]
[Authors] — [year] — [publication]

Narrative summary  (Síntesis narrativa)
[6–12 paragraphs of continuous prose, every claim cited in APA 7]
Reference  (Referencia)
[full APA 7 reference of the paper, hanging indent]

Thesis:
[verbatim passage] (p. X)

Objectives:
A: [verbatim passage] (p. X)
B: [verbatim passage] (p. X)

Methodology:
A: ...

Critical observations
```

Use the paper's printed page numbers everywhere in the DOCX — in the summary and in the extraction — so both parts agree with each other and with the published article.

### 5a — Narrative summary

This is the most demanding part of the whole task and the one the user will judge the work by. The standard is a magisterial summary: the kind of synthesis a senior scholar writes for a literature review or a *reseña* — it reconstructs the paper's reasoning so that someone who has not read it understands what it claims, why, on what evidence, and what follows from it. It is not a list of the highlights rewritten as sentences.

**What it must cover.** Weave all of the following into the prose rather than presenting them as labelled blocks:

- the problem or debate the paper intervenes in, briefly, and why it matters to the author
- the **thesis** — the central claim, stated precisely
- the **hypotheses** or research questions. If the paper has no formal hypothesis (common in qualitative, theoretical and humanities work), say so and state the guiding question or implicit wager instead. Never invent a hypothesis to fill the slot.
- the method, in one or two sentences — just enough for the reader to know what kind of evidence supports what follows
- the **arguments**, in the order of their logical dependence, showing how each step leads to the next
- the **relevant data and findings**: figures, sample sizes, percentages, effect sizes, significant cases, notable quotations from informants, patterns observed. Reproduce numbers exactly as the paper gives them, with their units and context.
- the **key affirmations or discoveries** — the claims the author presents as original or that a reader would most likely cite
- the **conclusions**, including implications and recommendations, and how they answer the opening question
- a closing paragraph on the paper's contribution and the limits the author acknowledges

**Narrative flow.** Write paragraphs, never bullets or sub-headings inside the summary. The structure should follow the argument's logic — problem → thesis → evidence → conclusion — rather than the paper's section order, when those differ. Each paragraph opens with a sentence that links it to the previous one and announces its move ("Para sostener esta tesis, la autora…", "This argument rests on…", "Los datos confirman, aunque con matices, …"). Transitions should express the actual logical relation — consequence, contrast, concession, specification — not just sequence ("además", "also", "another point" are signs the prose is listing instead of reasoning).

**Register.** Formal academic prose in the third person. Use precise reporting verbs and choose them to match the strength of what the author actually does: *sostiene, argumenta, demuestra, sugiere, matiza, advierte, reconoce, propone* / *argues, contends, shows, suggests, qualifies, concedes, proposes*. The verb is a claim about the paper: writing "demuestra" when the author only "sugiere" overstates the evidence. Keep the author's hedges. Prefer paraphrase; reserve direct quotation for formulations whose exact wording matters (a definition, a coined concept, the thesis itself), and keep quotations short — aim for no more than three or four in the whole summary and no block quotations.

**Fidelity.** Every sentence in the summary should be traceable to a specific passage. When the paper reports someone else's view, attribute it to that person rather than to the author. Keep the analyst's evaluation out of the summary entirely — it belongs in Critical observations at the end.

**Length.** Scale to the paper: roughly 600–900 words for a short article, 1,000–1,600 for a long article or chapter, up to about 2,000 for a thesis chapter or monograph section. Density matters more than length; cut sentences that restate earlier ones.

### 5b — APA 7 citations in the summary

Every sentence that conveys content from the paper carries a citation with a page number. APA 7 only strictly requires page numbers for direct quotes, but here they are required for paraphrase too, because the point of the summary is that each claim can be checked against the source.

- **Vary citation form** to keep the prose readable: narrative citations ("Pérez y Gómez (2021) sostienen que… (p. 45)") at the start of a new line of argument; parenthetical citations at the end of sentences elsewhere ("…en las zonas rurales (Pérez y Gómez, 2021, p. 47)"). Once the author is clearly established within a paragraph, a page-only citation "(p. 48)" is acceptable for subsequent sentences in that same paragraph; restate the full citation at the start of each new paragraph.
- **Authors:** one or two authors — name both every time; three or more — first surname plus *et al.* from the first citation. In Spanish use "y" between two authors in both narrative and parenthetical citations; in English use "and" in narrative and "&" in parenthetical citations.
- **Pages:** "p. 45" for one page, "pp. 45–47" (en dash) for a range. Documents without page numbers: use a paragraph or section locator ("párr. 4", "para. 4", "sección Discusión"). No date: "s.f." / "n.d.".
- **Direct quotes** of fewer than 40 words go in quotation marks within the sentence, with the page number immediately after — Spanish texts use «comillas angulares» or "comillas inglesas" consistently, matching the paper's own convention.
- **Secondary sources:** when summarising an idea the paper attributes to someone else, cite it as "(Bourdieu, 1979, como se citó en Pérez y Gómez, 2021, p. 50)" / "(as cited in …)". Do not cite the original as if it had been read.

After the summary, add the heading **Referencia** / **Reference** and the full APA 7 reference of the paper, with a 1.27 cm hanging indent. Journal article pattern:

Apellido, A. A., Apellido, B. B., y Apellido, C. C. (Año). Título del artículo en tipo oración. *Nombre de la Revista*, *volumen*(número), pp–pp. https://doi.org/xxxx

(In English, "&" before the last author.) The journal name and volume are italic; the issue number is not. The DOI goes as a full https URL. Adapt the pattern for book chapters, theses and reports following APA 7. If a metadata field could not be found, leave it out, and say which one in the chat report rather than guessing.

### 5c — Formatting

- Summary paragraphs: left-aligned (not justified, per APA), first-line indent 1.27 cm, 1.5 line spacing, same body font as the rest of the document. The summary heading uses a neutral dark colour — it spans every category, so it should not borrow one of the category colours.
- Italics in the reference and for titles of books or journals mentioned in the prose must be real italic runs, not markdown asterisks.

```python
from docx.shared import Cm

# Hanging indent for the reference entry
ref = doc.add_paragraph()
ref.paragraph_format.left_indent = Cm(1.27)
ref.paragraph_format.first_line_indent = Cm(-1.27)
ref.add_run("Pérez, L., y Gómez, M. (2021). Título del artículo. ")
ref.add_run("Revista de Estudios Sociales").italic = True
ref.add_run(", ")
ref.add_run("78").italic = True
ref.add_run("(2), 40–62. https://doi.org/10.xxxx/xxxxx")
```

### 5d — Check the summary before saving

Re-read the summary against the paper once, specifically for:

- any sentence with paper content but no citation, or a page number that does not contain what the sentence says
- numbers that differ from the source in any digit, unit, or decimal
- reporting verbs stronger than the author's own claims
- a hypothesis or finding that the paper does not actually state
- paragraphs that list rather than connect — rewrite them with transitions that express logic

### 5e — Categorised extraction

Follows the summary. Rules:

- Each category is a heading, font-coloured to match its highlight colour so the two files read together.
- Entries lettered A, B, C within each category, each with a page reference.
- Entries are **verbatim quotes**. Where a quote needs context to stand alone, add one bracketed line beneath it clearly marked as the analyst's own — never blend paraphrase into quoted text.
- Empty categories are still listed and marked empty, with one line explaining why (e.g. "No explicit limitations section; the author does not acknowledge scope restrictions"). Absence is a finding.
- End with **Critical observations**: 5–10 lines on internal coherence — does the stated methodology support the conclusions drawn, do the conclusions answer the objectives as posed, are claims presented as findings actually assumptions. Label this as the analyst's reading, not the paper's.

## Limits

- Paths: accept `~`, relative paths, and paths with spaces or accents (common in Spanish filenames like `Módulo 3/Lectura – Pérez.pdf`). Always quote paths in shell commands and use `pathlib.Path(...).expanduser().resolve()` in Python.

- Requires a text-layer PDF. Scanned documents need OCR first.
- Highlight placement depends on the PDF text layer; heavy two-column layouts and ligature-rich typesetting produce more match failures. Expect a non-empty match report on those.
- The APA reference depends on the metadata printed in the PDF. Missing fields (issue, DOI, page range) are reported, not invented.
- Category assignment is interpretive. The orientation note in Step 1, the narrative summary, and the critical observations in Step 5 are the places where the user should push back if the reading is wrong.
