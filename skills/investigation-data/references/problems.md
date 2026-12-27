# What goes wrong in a table

What `inspect` points out, what it can't see, and what to do. The rule behind them all: change how a thing is written, never what it says. If a correction can move a figure, it is a decision, and it goes in section 5.

## Numbers

| You see | What to do |
|---|---|
| `1.234` in a table that also has `1.234,50` | Decimal comma: 1234. In one that has `1234.5`, 1.234. If nothing settles it, compare with a total, a unit or the magnitude of the thing. If still unclear, ask |
| Text and numbers in one column of Excel | Excel converted what it understood with the computer's settings. A `1,204` meant as one thousand may already be the number 1.204. Compare with a printed total |
| `ND`, `s/d`, `N.A.`, `-`, `999`, `0` | They don't mean the same: not measured, not applicable, not reported, below the limit, zero. Look for the note or the dictionary. If there is none, empty and a question in section 7. Never zero |
| `<0,02` | Below the detection limit. Keep the limit (`limits=True`). For an average, say how it is treated, and whether half the limit or zero changes the result |
| A value a hundred times the rest | Another unit, a lost comma, or the news. Look at the row and its neighbours. It stays as it is until a document explains it, and the figure is given with it and without it |
| Units that change along the table | One unit, with `scale` and a factor whose source is cited |

## Dates

| You see | What to do |
|---|---|
| Excel dates and text dates in one column | Typical of a day/month file opened with American settings: 03/04 became 4 March, and 25/04 stayed as text. Check that the dates fall inside the period and in the order of the rows. If they are swapped, correct them with `change`, and explain it in section 5 |
| No day above 12 | The order can't be known from the column. Look for it in the document |
| Only the month or the year | It stays like that. A day 1 that nobody wrote is an invention |

## Names and categories

| You see | What to do |
|---|---|
| `Kenedy`, `KENNEDY` | `replace`, to the official spelling, from a list in the folder if there is one |
| Similar names that may be different (`Consorcio Aseo 21`, `Consorcio Aseo 2021`; two people with the same surname) | Don't join them without a NIT, a contract or an address. Joining two companies is an accusation. Section 5 |
| Categories that change between years | Don't stretch the new ones over the old ones. A break in the series goes under limits, and the comparison is made only with what stayed the same |
| Districts, basins and stretches used as if they were the same | One river crosses several districts, and a district has several basins. A table by district says nothing about a stretch |

## Rows

| You see | What to do |
|---|---|
| Totals and subtotals | Out, after using them as a control. If the sum doesn't match, that is a finding about the document, not something to adjust: section 5 with both figures |
| Exact duplicates | With an identifier, one is left over. Without one, two equal rows can be two collections on the same day: ask what a row is before removing |
| Same identifier, different content | Correction, addition or error? Look for a date or a status. Section 5 |
| Exactly 1,000, 5,000, 10,000, 50,000 or 65,536 rows | A download that was cut. Don't calculate totals: get the rest |
| A month with much less than the rest | A quiet month, or one that wasn't reported? The table doesn't say. A fall in the records isn't a fall in the thing |
| Hidden rows, sheets or columns, comments | They are part of the document. Read them, and say in section 2 that they were hidden |

## Tables that aren't files

A table in a PDF, a Word document, an email or a photo is copied to `data/extracted/<document>-<page>.csv` **as it is**: same words, same commas, same errors, totals included, and two columns at the end, `page` and `row_in_page`. The cleaning is done afterwards, in the recipe, so that a copying mistake can be told apart from a correction.

- With text in the PDF, take it from `pdftotext -layout` with a script. Without it, copy it from the image, and read every figure twice.
- Compare rows, columns and totals with the original. A total that doesn't match is first a doubt about the copy.
- What can't be read is `[ilegible]`, never the figure that would make the sum work.
- Section 2 names the original document and its page. The copy goes next to it.

## Joining tables

Before `match`: do both mean the same by that name, in the same period, with the same boundaries? After it, look at who was left out. If the rows without a match aren't random (the poor districts, one operator, one year), the result is biased even with 90 % matched.

Two tables made from the same records aren't two sources, even if two entities publish them.

## Figures that mislead

- **Counts of complaints, reports or visits** measure who complains, reports and visits.
- **A total without its denominator.** Per kilometre, per inhabitant or per month, whichever the question asks.
- **Averages of averages, and percentages of percentages.** Go back to the rows. With few cases or an extreme value, use the median, and say so.
- **A percentage over fewer than about 30 cases.** Give the count: 3 of 8.
- **A trend between two points**, or between years with a different coverage.
- **A sum with empty cells.** It is *at least* that much.
- **Money of different years.** In constant pesos, with the source of the index, or without comparing.
