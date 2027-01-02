# Source data: Armstat publications

## Publisher and source

The **Statistical Committee of the Republic of Armenia** (Armstat, <https://armstat.am>) publishes
official statistical publications in the section *Publications → By Year*:

- English: <https://armstat.am/en/?nid=82>
- Russian: <https://armstat.am/ru/?nid=82>
- Armenian: <https://armstat.am/am/?nid=82>

The three language versions list **the same publications with the same files**; only titles and
section labels are translated. Publications are available from 1997 to the current year
(about 2,240 publications; 1998 is empty). Current numbers are in [statistics.md](statistics.md).

## How the catalog is organised

| Site page | URL pattern | What we take from it |
|---|---|---|
| Years list | `?nid=82` | list of years |
| Year listing | `?nid=82&year=YYYY` | publication id, title, publication date |
| Publication page | `?nid=82&id=N` | title and the *content table* with file links |
| By type | `?nid=80&ptid=T&year=0` | publication type (exactly one per publication) |
| By theme | `?nid=81&pthid=CODE&year=` | themes (a publication can have several) |

**Publication types** (4): *Statistics summary* (about 60%), *Statistics handbook*,
*Informational monthly report*, *Statistics report*.

**Themes** (18): agriculture, construction, demography, environment, external economic activity,
finances, gender, economic activity indicator, industry, labour market, poverty, prices,
social statistics, SMEs, national accounts, trade and services, transport and communication,
summary and other.

### The content table

Every publication page has a table with one row per section of the publication
(cover page, contents, foreword, chapters 1, 1.1, 1.1.1, ...) and three columns: **հայ**
(Armenian), **eng** (English) and **рус** (Russian). A cell contains a link to a file or a dash.

- The first rows (without label) usually hold **archives with the whole publication** in Word
  and/or Excel format (icons `word.gif`, `excel.gif`).
- The following rows hold **one PDF per section**.
- Rows without links (e.g. `1. Real sector`) are structural chapter headings.
- The same file is often linked in several language columns: such files are **bilingual**
  (e.g. Armenian-English yearbooks have both languages in one table).
- On the English site version section labels are sometimes shown in Russian (the site falls
  back to Russian when there is no English label).

### Census section

The results of the population censuses by marz and Yerevan are published only in the
*Population census* section of the site, outside the publications catalog. Each volume (one per marz,
Yerevan or the whole country) is a page with a list of file links. The crawler reads them from
the page of the results of each census (`CENSUS_RESULTS` in `src/armstat/config.py`):

| Census | Results page | Volumes | Files | Languages |
|---|---|---|---|---|
| 2001 | `?nid=22` | `?nid=188`–`198`, `?nid=6` (Armavir), `?nid=748` (Republic of Armenia) | one PDF per chapter 1–8 and the introductory chapters | the hy, ru and en pages link the same files |
| 2011 | `?nid=187` | `?nid=533`–`543` | one PDF per table: title page, contents, chapter headings, tables 1.1–8.12 | Armenian only (the ru/en pages say the information is not available) |
| 2022 | `?nid=944` (image map) | `?nid=945`–`957` | contents (PDF) and one 7z archive per chapter 1–9 | Armenian only |

Chapter 5 of every volume is the ethnic composition of the population (2011 and 2022 also mother
tongue, other languages and religion). The national volumes of 2011 (`?nid=532`) and 2022 are
catalog publications 1512 and 2623 and are not taken twice. The pages `?nid=664` (2001) redirect
to docs.armstat.am, which does not answer; they are not crawled.

In the registry every volume is a publication:

- `pub_id` = 1,000,000 + the nid of the page (1000533 = 2011, Yerevan), so it never meets a
  catalog id (the crawler stops if a catalog id ever reaches 1,000,000);
- the title joins the title of the results with the page heading, *The Results of 2011 Population
  Census of RA (Figures of Yerevan city)* (as for catalog publication 1512); its period is the census
  year. The volumes by marz and Yerevan form the series `population_census_marz` (no series
  database); the national volume of 2001 belongs to `population_census` with catalog publications
  1512 and 2623. Tables 1.1.1 and 1.1.2 of the 2022 marz volumes repeat the national tables that
  the `population_census` database reads, so keeping them in their own series leaves that database
  unchanged. `year` and `published_date` are empty (the site does not give them), `in_year_listing`
  is false and `url_*` are the census pages;
- every file link is an item (`publication_items`) with the labels of the language versions that
  link the file (matched by the order of the links) and `section_code` = the number of the table or
  chapter (`Աղյուսակ 5.1 …` → `5.1`, `ԲԱԺԻՆ 5. …` → `5`);
- every link is a resource per language version of the page that links it (2011 and 2022: `hy`
  only; 2001: `hy`, `en` and `ru` for the same file), with the format from the file extension.

The volume pages are cached like publication pages; the results pages are re-fetched like the listings.

## Report series

Publications are recurring **report series**: the monthly bulletin *Socio-economic situation of
RA* (≈320 issues), *Output of main commodities in kind* (≈280), *Consumer price index* (≈270),
industrial indicators by economic activity (≈450 in four series), *Food security and poverty*
(quarterly), *Construction*, *Population*, and annual handbooks (*Armenia in figures*, *Women and
men in Armenia*, *Demographic handbook*, *Environment and natural resources*, …). Within a series
the tables repeat from issue to issue, so their values can be joined into long time series.

The 41 series and the rules assigning publications to them are defined in
[`series/series.toml`](../../series/series.toml); the full list with coverage is in
[series.md](series.md). About 75 one-off reports (surveys, methodology) form the group `other`.

## Files

| Kind | Typical content | Notes |
|---|---|---|
| PDF | one section/chapter of a publication | the main format for all years; older files (before ~2010) use legacy fonts |
| 7z archive "word" | `.doc`/`.docx` files of the whole publication | the archive often contains Excel files too |
| 7z archive "excel" | `.xls`/`.xlsx` workbook(s) with all tables | from ~2010; the best source of structured data |
| zip / rar | rare, same purpose | |

File names follow informal conventions, e.g. `sv_09_26a_121.pdf` = *Socio-economic situation*
(`sv`), month `09`, year `26`, `a` = Armenian (`r` = Russian), section `1.2.1`. The conventions
changed over the years and are **not** used by the pipeline: the language comes from the
content table column, the format is detected from file contents.

### Document structure

Most documents are collections of **statistical tables** with a common layout:

```
1.2 Industrial output by marzes                   <- title (number + name)
mln. drams                                        <- unit of measure
|            | 2024 | 2025 | 2025 in % of 2024 |  <- header, often 2-3 merged levels
| Total      | 10.1 | 11.2 | 110.9            |  <- stub (row label) + values
|  including:|      |      |                  |  <- grouping row
| Yerevan    |  5.0 |  5.5 | 110.0            |
```

Specific features that the extraction handles:

- **multi-level merged headers** (years, months, "in % to ..." columns);
- **hierarchical stubs**: indentation and rows like *including / of which / այդ թվում /
  в том числе*;
- **code columns** (COICOP, NACE codes) left of the names;
- **numbers of the rows** (`1.`, `2.`, `3.`, the column «Հ/Հ» or `№`) are a part of the label
  (`1. Մանե`), not values (since `pdf=18`, `excel=9`, `word=8`). A column holds such numbers when they go up
  by one, a label follows each of them, and they are written with a point, have a header that says so,
  repeat the numbers of the table on the left or begin at 1 before the first label;
- **numbers of observation points** (the column «Դիտակետի համարը» or «Номер наблюдательного пункта» in the
  tables of water quality) are a part of the label too: `Մեծամոր 41 Վաղարշապատից 11 կմ հարավ` (since `pdf=19`,
  `excel=10`, `word=9`). The header decides: the number of points («դիտակետերի քանակը») stays a value;
- **tables side by side** (`1. | Մանե | 914 | 1. | Նարեկ | 1200`): the numbers of the rows right of the first
  figures begin the second table, and its figures take the labels next to them, not those at the left edge;
- **bilingual tables**: Armenian stub on the left and English/Russian stub on the right;
- **numbers stored as text** with spaces / non-breaking spaces as thousand separators,
  decimal commas, footnote marks (`12.3*`), the mark of a revised value (`793 602◊`, also as the
  Symbol font leaves it) and symbols for missing values (`-`, `x`, `...`);
- **English comma thousand separators**: `3,018,854` is always read as thousands; `387,501` is
  decided by its table: thousands when the table has no decimal comma (`12,5`, `0,255`,
  `1 203,161`) or has a number with several comma groups, otherwise a decimal comma
  (`cells.text` and `observations.value_text` keep the published text);
- **numbers of footnotes** set as superscript digits after a figure: `101.3¹` is 101.3, not 101.31
  (since extractor versions `pdf=16`, `excel=8`, `word=7`);
- **several numbers in one cell** (`armstat.extract.glued`): where a PDF table has no line between two
  rows or columns, or a line runs through a number, the numbers are set apart by their places on the
  page, if the labels of the rows or columns tell which is which. Otherwise the cell keeps its text
  (`38076 31245 121.9`) and gives no value to the time series; `build_info` counts such cells as
  `stats.cells_with_several_numbers`. A space out of place (`1 376 82.5`) is no value either, except in
  `sme` where the size classes add up with it;
- **numbers cut by a line** (`armstat.extract.glued`, since `pdf=17`): a line of a PDF table may run
  through a number and leave `101.` and `4` in two cells, or cut off its first digits or its minus
  (`853` of 4853). The number goes whole to one column, if the page has it as one, its row has a label
  and its column a heading. Otherwise, as with the captions of a chart, the piece gives no value:
  `cells.text` and `observations.value_text` mark it with `│` (`101.│`), `build_info` counts such
  cells as `stats.cells_with_a_piece_of_a_number`;
- **continuation rows** without a label (e.g. a second row with percentages);
- workbooks with technical, hidden or chart-only sheets.

### Known data quality issues

- **Legacy encodings.** Many files created before ~2012 use 8-bit Armenian fonts (*Arial
  Armenian*, *Times Armenian*) mapped to ArmSCII-8; extracted text looks like
  `Ð³Û³ëï³Ý`. Some Russian texts show cp1251 mojibake (`Ñîäåðæàíèå`) from 8-bit Cyrillic fonts
  (*Baltica Cyrillic*, *Times LatRus*). The pipeline repairs such fragments (span/cell/run level)
  and counts repairs in `documents.text_fixes`. Short labels cannot be told apart by their
  characters (`ìàðò` is `март` in cp1251 and `ՎՈՐՑ` in ArmSCII-8), so the font decides: a PDF
  table cell is repaired with the decoded text of the page spans that lie in it, each by its own
  font. A span replaces only a whole word, and a word cut by the edge of the cell takes the
  decoding of its span. The legacy Armenian fonts have the ligature `և` at 0xA8, where
  ArmSCII-8 has an em dash (extractor version `pdf=5`).
- **Scanned PDFs** have no text layer; they are flagged (`documents.scanned_pages`), OCR is
  not performed.
- **PDF tables** are detected only when drawn with ruling lines; older PDFs give text only.
  Excel/Word versions should be preferred for numbers. The PDFs of the 2001 and 2011 census
  volumes have no ruling lines: their tables stay text (the 2022 volumes are Excel).
- **Thousands separators.** Some PDFs (the 2001 and 2011 census volumes) write `235,537` for
  235537. The number parser reads a single comma as a decimal comma (`235.537`) and leaves
  `1,060,138` unparsed; the cell text is right.
- **Unreliable file extensions** (`.pdf.pdf`, Excel files inside "word" archives). Formats
  are detected by magic bytes.
- **Server**: armstat.am rejects `HEAD` requests (HTTP 400), is slow (often 5–50 KB/s) and
  drops long transfers. The downloader verifies `Content-Length`, resumes with HTTP `Range`
  and retries.
- Some links point to missing files (HTTP 404) or return an HTML page instead of a file; they
  are kept in `downloads` with `ok = false`.

## Licensing

Armstat publications are official statistical information of the Republic of Armenia. Check
the terms on armstat.am before redistribution and always cite the source
("Statistical Committee of the Republic of Armenia, armstat.am").
