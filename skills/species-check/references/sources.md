# Sources for plants and animals: what each one says and where it misleads

Plants checked on 2026-12-26 and animals on 2026-12-29, with real records. If a list returns nothing for species that it should have, its dataset may have moved: look for it by title in gbif.org and tell the user.

## Contents
1. The lists that the script asks
2. What to believe when they differ
3. Traps
4. Sources to read by hand
5. Without access to GBIF

## 1. The lists

All are published in GBIF, which is the library and not the author. Credit the list. The script asks each one only about the species it deals with.

### Plants

| Key | What it is | Good for | Its silence means |
|---|---|---|---|
| CATALOGO | Catálogo de Plantas y Líquenes de Colombia, Universidad Nacional (v. 1.3, 2023) | Origin (`Nativa`, `Endémica`, `Cultivada`, `Naturalizada`), departments, elevation | Not catalogued. Recent ornamentals are often missing |
| KEW | World Checklist of Vascular Plants, Kew: the data behind Plants of the World Online | Accepted name, synonyms, native range by country | For Colombia, that it isn't native and not established. It doesn't list plants that are only cultivated |
| HUMBOLDT | Exotic and transplanted plants, Instituto Humboldt (2024) | Origin, status and risk level | Not compiled. It leaves out common food crops |
| JBB | Native and exotic plants present in Bogotá, Jardín Botánico de Bogotá (2021) | What the city's own botanical garden published | Nothing. It is a selection of about 560 species, chosen because they may invade |
| HUMEDALES | Aquatic and edge flora of Bogotá's wetlands, Jardín Botánico (2024) | Wetland plants | Nothing: only wetland plants |

### Plants and animals

| Key | What it is | Good for | Its silence means |
|---|---|---|---|
| RES0067 | Official list of Resolution 0067 of 2023, published by MinAmbiente | The only one with legal effect on invasive species. Six plants and algae, and animals such as the bullfrog, the red swamp crayfish and the hippopotamus | Not declared, as of that resolution |
| PLAN | Exotic, transplanted and invasive species of the national plan, MinAmbiente (2025). It isn't the `PLAN.md` of the folder | Degree: `Exótica`, `Potencial invasora`, `Invasora` | Not compiled |
| GRIIS | Global Register of Introduced and Invasive Species, Colombia (2022) | `Alien`, and `Invasive` for some | Not compiled. Without `isInvasive` it only says introduced |
| GISD | Global Invasive Species Database, IUCN | Invades somewhere in the world | Little |
| RES0126 | Official list of threatened species, Resolution 0126 of 2024, MinAmbiente | National category: `VU`, `EN`, `CR` | Not on the list. It doesn't say that it was assessed |
| IUCN | Red List of the IUCN | World category | Not assessed |

### Animals

| Key | What it is | Good for | Its silence means |
|---|---|---|---|
| ACO | Birds of Colombia, Asociación Colombiana de Ornitología (2022) | `Residente`, `Endémica`, `Migratorio`, `Exótica establecida` | For a bird, that it wasn't documented in the country, or that it has another name |
| MAMIFEROS | Mammals of Colombia, Sociedad Colombiana de Mastozoología (2025) | Being there means wild and native: it leaves out rats, mice, dogs, pigs and hippos. Departments | Not a wild mammal of Colombia |
| PECES | Freshwater fishes of Colombia, Asociación Colombiana de Ictiólogos (2026) | The same: it leaves out trout, carp and tilapia. `Endémico`, basins | Not a native freshwater fish |
| ODONATA | Dragonflies and damselflies of Colombia (2025) | `native`, `nativeEndemic` | Not recorded |
| FAUNAINV | Invasive fauna, Instituto Humboldt (2018) | 44 species. Its title says "invasora" and its description "con potencial invasor", so it counts as potential | Little: it is short and old |

**There is no national list in GBIF for bees, butterflies, amphibians or reptiles** (searched on 2026-12-29). Their origin comes out as `unresolved` even for the most common ones. Read a source by hand (section 4) and explain the code with a judgement. That isn't a doubt about the animal; it is a gap in the lists, and it shouldn't be told as a finding.

The records behind **In this area** for an animal are sightings and specimens in GBIF, from eBird, iNaturalist and collections. Few give the elevation, so in Bogotá any record in the city counts.

Where a plant was bought or approved by the Jardín Botánico, or it answers a petition about it, the JBB row deserves attention: it is what the same institution had already published, and when.

## 2. What to believe when they differ

- **Origin**: CATALOGO and KEW do their own botanical work, so they weigh most. HUMBOLDT and PLAN are compilations that draw on earlier lists; HUMBOLDT says that it uses the other two. If they repeat them, that is one opinion and not three.
- **KEW and CATALOGO against each other** is a real dispute. Look for a monograph or ask a herbarium.
- **`Alien` in GRIIS against the rest saying native** is usually a plant that is native to one region of the country and moved to others. Say it that way, if CATALOGO's departments support it.
- **`Trasplantada`** (PLAN, HUMBOLDT) is a Colombian species taken out of its natural area. It counts as native in origin, and it is a warning about the area.
- **Origin of an animal**: ACO, MAMIFEROS, PECES and ODONATA are made by the specialists of each group, and weigh more than PLAN or GRIIS.
- **`Exótica` in PLAN without `Introducida` or `Trasplantada`** doesn't count as introduced. *Bombus pauloensis*, a bumblebee native to the Andes for the specialists, is there like that.
- **Invasive**: only RES0067 declares. `Invasora` in PLAN and `Invasive` in GRIIS are technical judgements that don't prohibit anything. JBB's "riesgo de invasión evaluado en el país" says that someone assessed it, not that the result was high.

Example, on 2026-12-26: *Hedera helix* is `Invasive` in GRIIS (2022) and only `Exótica | Cultivada` in PLAN (2025), and it isn't in RES0067. The honest sentence has all three.

## 3. Traps

- **GBIF's own page simplifies.** For *Quercus humboldtii* it shows no origin, though the original record says `Nativa | Cultivada`; for *Ulex europaeus* it drops `Invasora`. The script reads the original record. When you open the page to check, press "verbatim" or go to `api.gbif.org/v1/species/<number>/verbatim`.
- **Cultivada isn't native**, but `Nativa | Cultivada` is: it grows wild and is also planted.
- **Departments and elevations are where it has been recorded**, and for `Nativa | Cultivada` that can include plantings. "Recorded in Cundinamarca" doesn't prove that it grew wild in Bogotá, and Cundinamarca goes from the Magdalena valley to the páramo. For a plant that carries the story, look at the herbarium specimens, or ask.
- **Names change.** *Tibouchina urvilleana* is now *Pleroma urvilleanum*, *Eichhornia crassipes* is *Pontederia crassipes*, and the resolution still uses old names. An old name in a contract isn't an error.
- **Hybrids and cultivars** have no native range. Give the origin of the parents and say that it is a garden plant.
- **A genus isn't a species.** If the genus has no native species in Colombia (*Lavandula*), any of them is introduced. If it has (*Festuca*), nothing can be said until the species is known.
- **RES0067 includes a native plant.** The water hyacinth is native to the Amazon basin in CATALOGO, and is on the official list of exotic invasives. Say both.
- **Native doesn't mean suitable, and introduced doesn't mean harmful.** Those are other claims, with other sources.

**With animals**

- **A sighting isn't an origin.** It may be an escaped pet, a release or an animal seized elsewhere. In a base of rescues, the place is where it was picked up.
- **National and world categories differ.** The Bogotá rail (*Rallus semiplumbeus*) is `EN` on the national list and `VU` for the IUCN. Say both, with their year.
- **Lists split names differently.** *Bombus pauloensis* and *Bombus atratus* are the same bumblebee in GBIF, and the IUCN files it under the second. Older papers from Bogotá say *atratus*.
- **A subspecies isn't its species.** *Canis lupus familiaris* is the dog, and what is said about the wolf doesn't apply. A threatened subspecies may belong to a species that isn't.
- **Managed isn't wild.** *Apis mellifera* is introduced and is kept for honey: "bees are disappearing" with figures from hives says nothing about native bees.
- **Migratory birds are native.** They are part of the wild fauna though they don't breed here.

## 4. Sources to read by hand

| Source | For | Where |
|---|---|---|
| Plants of the World Online | Range map, to check KEW | powo.science.kew.org |
| Catálogo de Plantas y Líquenes | The original page of CATALOGO | catalogoplantasdecolombia.unal.edu.co |
| Herbario JBB en línea | Specimens collected in Bogotá, with place, date and notes such as "Pl. exótica" | herbario.jbb.gov.co |
| Catálogo de plantas invasoras de los humedales de Bogotá (Universidad Nacional and Secretaría de Ambiente, 2012) | Plants near wetlands | oab.ambientebogota.gov.co, search the title |
| GISD, full account | Impacts elsewhere | iucngisd.org |
| MinAmbiente and SUIN-Juriscol | Whether there is a later resolution | search "adiciona listado especies exóticas invasoras Resolución 848 de 2008" |
| Batrachia, Universidad Nacional | Amphibians of Colombia, with departments and elevation | batrachia.com |
| Amphibian Species of the World | Accepted name and range of an amphibian | amphibiansoftheworld.amnh.org |
| The Reptile Database | Accepted name and range of a reptile | reptile-database.org |
| Checklist of the butterflies of Colombia (Garwood, Huertas, Ríos-Málaver and others) | Butterflies | A PDF: search the title. The home page of butterflycatalogs.com gave an error on 2026-12-29 |
| Discover Life, bee species guide | Range of a bee | discoverlife.org (it did not answer on 2026-12-29) |
| Studies of the bees of Bogotá (LABUN, Universidad Nacional) | Which bees are native and present in the city | Search the name with "abejas silvestres Bogotá" |
| Red List, full account | Countries where a species is native, and why it is threatened | iucnredlist.org |
| eBird | Birds, by place and month | ebird.org |

**The wetland catalogue** separates `invasora` and `potencialmente invasora` (Table 4) and keeps a section of `especies de precaución`. It includes native plants among the invasive ones, such as *Bidens laevis*. So "it is in the catalogue of invasive plants" isn't enough: say in which category. *Hedera helix* is there as `potencialmente invasora`, in one wetland, with an invasion degree of "muy bajo" (Tables 3 and 4). Check it on the page before publishing.

**Resolution 0126 of 2024** was the latest one for threatened species found on 2026-12-29.

**Resolution 0067** was the latest one for invasive species found on 2026-12-29. A 2025 draft proposed adding a fish. The autoridades ambientales and the District may have their own rules on some species: search them if the story depends on what is allowed.

## 5. Without access to GBIF

`lookup` saves nothing and prints the pages to open. Then:

1. If there is a browser tool, open `https://api.gbif.org/v1/species/match?name=<name>&verbose=true` and the search page that the script printed, and read the records of the lists above.
2. Without a browser, search the web for the name with "Catálogo de Plantas y Líquenes de Colombia", "Plants of the World Online" for a plant, or with the list of its group for an animal, and with "Resolución 0067 de 2023" and "Resolución 0126 de 2024", and open the pages.
3. Write the cards by hand, with source, words, URL and date, and mark each row `[POR CONFIRMAR]`. In the copy column write `—`. `check` accepts them that way.
4. Say in section 5 which lists weren't consulted, and suggest running the skill again where there is access.
