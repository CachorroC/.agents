# Visualizations and multimedia

## Contents
1. Decide what deserves a visual
2. Choose the form from the data
3. Specification of each piece
4. Data traps
5. Photo, audio, video and documents

## 1. Decide what deserves a visual

Start from the plan's visuals and check each against the data that arrived. Then look at the evidence for visuals the plan didn't foresee. For each, choose one outcome:

- **Build**: the data is in the folder and answers a question of the route.
- **Build in part**: say what it can show today and what is missing.
- **Replace**: the planned data never arrived. Propose a form that fits what did.
- **Drop**: a sentence or a small table says it better. Two or three figures don't need a chart.

One visual, one question. If you can't write its headline as a finding, the visual isn't ready. Prefer a few that carry the argument over one per dataset, and order them as they appear in the story.

## 2. Choose the form from the data

First establish what one row is, how many rows there are, the type of each variable, the period, and the gaps. Then:

| The evidence is | And the reader must see | Use | Avoid |
|---|---|---|---|
| Values over regular dates | Trend, before and after | Line, with events annotated | Bars for many dates |
| Dated events: cleanings, visits, complaints | Frequency, gaps, silence | Event strip or calendar heatmap; the empty space is the finding | Monthly averages that hide gaps |
| Amounts by category | Which is larger | Horizontal bars, sorted | Pie with more than 3 parts |
| Two moments per item | Who improved or worsened | Slope or dumbbell | Two separate charts |
| Promised and done, budget and spending | Distance between both | Paired bars or bullet, same scale | Percentages without the amounts |
| Parts of a total | Composition | Stacked bar, waffle for small counts | 3D, gauges |
| Measurements with a legal limit | Which ones exceed it | Dots or line, with the limit drawn and named | Colour alone, without the limit |
| Distribution | Spread and extreme cases | Dot strip, histogram | Only the average |
| Two measured variables | Whether they move together | Scatter, with a note that it doesn't prove cause | Dual axis |
| Coordinates | Where, and near what | Point map with the river, basin or limits | Heatmap with few points |
| Rates by area | Unequal burden | Choropleth of **rates**, plus bars to compare | Choropleth of raw counts |
| Points along a river or canal | Change downstream | Profile by distance, linked to a map | Only a map |
| Contracts, companies, officials | Who is connected to whom, documented links only | Table first; network if links are the finding | Lines that suggest an unproven relation |
| Money or material moving between stages | Where it goes or is lost | Sankey, only if the totals balance | Sankey with estimated flows |
| Petitions and responses | Who answered, who didn't, how late | Table or matrix: entity by question, with status | Percentage of a handful |
| Laws, decisions, historical documents | Sequence, change | Timeline; annotated facsimile | Decorative timeline |
| Interviews and focus groups | Agreements and dissent | Quotes by theme, matrix of positions, audio clips | Word cloud; percentages from a small group |
| Same place, two dates | Physical change | Before/after slider with the same framing | Different framings presented as equal |
| A process or a responsibility chain | How it works, where it breaks | Annotated diagram | Long text in boxes |

## 3. Specification of each piece

Someone should be able to build it without asking anything. Write for each:

- **Number, working headline** (the finding, in one sentence) and the outcome from section 1
- **Question of the route** it answers, and where it goes in the story
- **Form, and why it suits this data**
- **Data**: source ID, file, sheet, columns, filters, number of rows. If the final series has about 20 values or fewer, include the table with real values, ready to paste
- **Preparation**, in steps: cleaning, date and decimal format, joins, grouping, formula, coordinate system
- **Encoding**: what goes on x, y, colour, size; units; scale (bars start at zero); order
- **Annotations**: the events, limits or outliers that make it understandable without the text
- **Interaction**: only if it adds something. On a phone, what stays visible without touching
- **Tool**: suggest one that fits the piece and the user's stack. As a guide: Datawrapper or Flourish for standard charts, QGIS or MapLibre for maps, D3 or Observable Plot for custom pieces, Python or R for heavy processing
- **Caveat to print below it**: gaps, sample size, method, and the source line in words the reader understands
- **Alternative text**: one sentence with the finding
- **Accessibility**: readable without distinguishing colours, direct labels rather than a distant legend

If the user asks you to build one, use whatever chart skill is available in the session.

## 4. Data traps

- Missing isn't zero. Show months without data as gaps, and say whether there was no event or no record.
- Values below the detection limit (`<0.02`) need a stated treatment.
- `1.234` can be a thousand or a decimal. Check in the original file.
- More complaints can mean more problems or more people complaining.
- Budgets of different years need the same base: say if they are nominal or adjusted for inflation.
- Don't join series whose method, points or definition changed. Mark the break.
- Don't show precise points that would expose a person, a nest or a threatened species. Aggregate or displace them, and say so.

## 5. Photo, audio, video and documents

- **Photos**: propose a sequence using the files in the folder. For each: path, what it shows, what it proves or adds, caption with only confirmed data, credit, and consent if there are recognizable people. List the planned shots that nobody took.
- **Audio and video**: the exact clip (file, start and end), what it adds that text can't, position, and subtitles. Say if the material is from a third party and needs permission.
- **Documents**: the page or paragraph worth showing as a facsimile, what to highlight, and what personal data to cover.
