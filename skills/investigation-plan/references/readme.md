# README.md

Written after `PLAN.md`, in the root of the investigation, in the language of the plan. Read this file when you write it.

**Who reads it.** The journalist months later, or a collaborator who opens the folder for the first time. After five minutes they should know what is being investigated and why, how, how far it has got, and which file to open. They haven't read the plan and don't know the skills, so explain each code and term the first time.

**How it differs from the plan.** The plan is a working document with every question and shot. The README explains the investigation and links to the section of the plan for the detail. Don't copy the plan's tables: say what they contain and why. If the README needs more than about 1,500 words, it is copying.

**Three limits**

- **No findings.** The plan holds a question and guesses. The hypothesis is presented as unproven, with what would make it fall. Never "the canal receives discharges", but "we want to know whether...".
- **Protected sources only by code** (`FP1`), or by role when many people have it, and no place, date or detail that would identify them. The same for the exact location of a nest or a vulnerable species.
- **Nothing that isn't in the plan, the brief or the folder.** Keep the marks `[POR CONFIRMAR]`, `[POR REPORTEAR]` and `[POR DEFINIR]`. Leave out a section with nothing to say, or give it one line saying that it isn't decided.

## Structure

Translate the headings into the language of the README. The two `status` comments stay exactly as they are, each on its own line, because `investigation-context` finds the block by them.

```markdown
# <working title>

<Two or three sentences: what is being investigated, where, and why it matters to whoever lives there. No jargon.>

<!-- status -->
## Status
> Updated <date>
- **Stage:** planning | collecting | writing | checking | ready to publish | published
- **What there is:** <counts with a link to each guide that exists. Right after planning, only PLAN.md; TODO.md and AGENTS.md don't count>
- **Waiting for:** <replies with their legal date, interviews and visits agreed; or nothing yet>
- **Next step:** <one action>
<!-- /status -->

## What we are investigating
### The question
The central question, word for word, and in plain words what answering it would take.
### Why it matters
The objective: what the story should achieve and for whom.
### The hypothesis
**Unproven.** What we suspect, what would support it and what would make it fall.
### The angle
The one chosen and why, the thread the reader follows, and what happens with the other angles.
### What is in and what is out
Places, period, actors, and what stays out.

## Background to understand it
The system behind the subject: where the water, waste, money or decision comes from, who touches it, where it ends. Terms and acronyms. As a working assumption, with its marks, not as an established fact.

## Who is involved
Institutions, communities, experts, companies: what each does here and why they are needed. Link to the points of view in the plan, and say that they are expected positions.

## How we investigate it
The phases in order, each with what it produces and what depends on it. Then a short paragraph for each method the plan uses:
### Web research
When it was done, on which questions, how many finds it left and what wasn't public. No findings.
### Petitions to the State
What is asked, to whom and what for. Say which are only drafted: a petition that wasn't filed hasn't been asked.
### Interviews
### Fieldwork
### Data and public contracts
### How each claim is checked
Every fact goes back to a file; a fact-check and the right of reply come before publication.

## Where it could go wrong
The three to five traps of this story that a collaborator must know, and how each is avoided.

## Solutions to test
Which ones, who has the power to carry them out, and what would show that they are viable.

## What will be published
Outlet, format, pieces planned: photography, maps, audio, video, social media.

## Protecting people
Confidentiality, consent, places that aren't published, and what must not be pushed to a public repository.

## Calendar and team
Dates, dependencies and who does what. Only what was decided.

## How this folder is organised
One line per folder with material; if all are empty, say so and link to section 6 of `AGENTS.md`. Then a table "If you want to know... / open...", with the guides that exist and what each one's codes mean (`P01` a petition, `S01` a source...). Say that guides summarise and that the evidence is in the folders. For the skills and working rules, link to `AGENTS.md`.

## Decisions still open
Those of section 6 of the plan, and the link to `TODO.md`.

## Marks
The three marks, one line each.
```

## Updating

When the plan changes, correct only the sections that depend on what changed. Compare with the plan section by section. Text that someone added by hand stays; if it contradicts the new plan, show it to the user. Set the status block again from what exists.
