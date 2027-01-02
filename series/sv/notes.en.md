**Source.** Monthly bulletin *Socio-economic situation of the Republic of Armenia* (≈320 issues
since 2000): Excel workbooks since late 2015, Word documents 2010–2015, PDF before 2010. Every
issue has ≈75 sections (file names `sv_MM_YYa_<section>.*`, e.g. `121` = 1.2.1 Industry) with
≈1,000 tables in total. Armenian files are the source of values; Russian files (`…r_…`) give
Russian names of tables, rows and columns.

**How values are organised.** The series database is built by the generic bulletin builder
(`src/armstat/series/bulletin.py`). Every numeric cell becomes a value of a time series
identified by:

| Dimension | Meaning |
|---|---|
| `section` | section of the bulletin (`121`, `126`, `310`, …) with its name |
| `table` | the same table across issues — tables of a section are matched by the similarity of titles and row labels (they differ slightly between issues and between Word and Excel versions) |
| `item` | row of the table (economic activity, region, product, …); `-` for tables with periods in rows |
| `variable` | what the column measures without periods and "in % to" phrases (e.g. "current prices") |
| `unit` | unit of measure (`mln_amd`, `th_usd`, `units`, …); `pct` for percentages published as levels; `-` for the `pct_*` and `share` indicators and when the table states no unit |

Indicators are the kind of value: `value` (level), `pct_yoy` (% of the same period of the
previous year), `pct_prev` (% of the previous period), `pct_dec` (% of December of the previous
year), `pct_ref` (% of another reference period, dimension `reference`), `share` (% of total),
`abs_yoy` (absolute change from the same period of the previous year) and `abs_ref` (absolute
change from another reference period, dimension `reference`).
Percentages are stored as published: 105.8 means +5.8%. The period type (`month`, `ytd` =
January to month, `quarter`, `half`, `year`) is in `observations.period_type`; a series can
contain monthly and year-to-date values — filter by `period_type`.

**Units and shares.** The unit of a level is taken from the column header, then from the unit
line above the table ("մլն դրամ"), the row label, a group row and the table title when the title
names exactly one unit (not for tables of "absolute and relative indicators"). When the unit line
names a measure ("in % to the previous month", "in % to total"), the values get that indicator
instead of `value`. In "structure" and "distribution" tables a column without a unit of its own is
a `share` when the table is in percent or its total row equals 100; "growth rate, %" columns are
never shares. A series whose unit is stated in some issues only is joined with its part without
unit when the values of common periods agree (or, without common periods, their magnitudes are
close). Shares are stored as published: the structure of deficit financing has values above 100
and below 0.

**Absolute changes.** A column "absolute change" ("բացարձակ փոփոխությունը", "բացարձակ ցուցանիշի
աճը / նվազումը") holds differences such as -17.65 million dollars, not percentages: its values are
`abs_yoy` when they compare with the same period of the previous year, else `abs_ref` with the
period compared with in `reference`; both have the unit of the level. The header names both
periods (the one followed by "նկատմամբ" is compared with: "2008թ. I կիսամյակի բացարձակ
փոփոխությունը 2007թ. I կիսամյակի նկատմամբ"), the relation ("նախորդ տարվա նկատմամբ") or neither;
then two level columns of the same months a year apart give both periods when the values of the
rows are their differences (the balance of payments: January-September 2019 against
January-September 2018), or else `reference` is `-`. In tables with months in rows each month is
compared with the same month of the year named. "Բացարձակ ցուցանիշի փոփոխությունը, %" of the
demographic tables is the change of the absolute number in percent and keeps its `pct_*`
indicator (so does such a column without "%" whose values are the ratios of the two columns);
"բացարձակ թվաքանակ" (absolute number) is a level.

**Russian names.** The Russian file of a section does not line up with the Armenian one by
position: about one matching table in five has another number, rows are often shifted by a title
row. The Russian table is the one of the same issue and section that shares most values with
the Armenian table; rows and columns are matched by their values (`src/armstat/series/align.py`),
and the Russian name of a row, column or table is the most frequent one over all issues. Tables
without a Russian counterpart keep `name_ru` empty. English names are not available: the bulletin
is published in Armenian and Russian. `v_series` has `*_name_hy` and `*_name_ru` columns.

**Section names.** Many sections change their subject from issue to issue (`112` is quarterly GDP
in one issue and value added by activity in another; the social block rotates topics). The name
of a section is its most frequent title without periods, in the three languages from the same
issue; `dimension_values.note` marks the sections whose subject varies.

**Legacy fonts.** About two thirds of the tables of the PDF issues before 2010 are set in
8-bit Armenian fonts that extraction did not decode (`ÎáõÉïÇí³ïáñÝ»ñ`). The builder decodes
such labels from ArmSCII-8 (`Կուլտիվատորներ`) before matching, so these tables join their
continuations in later issues. Labels in `data/registry.duckdb` and in the staging layer keep the
undecoded text.

**Table matching** (`src/armstat/series/matching.py`). Each table gets a signature: title words,
row labels and column headings (as loose keys), and the sheet name when it is meaningful. Words
frequent in a section (section headings, "total", units) get low IDF weight; rows that are only
periods (months, quarters) are ignored. Tables are first matched issue by issue (newest first,
one table per group per issue), then groups that never occur in the same issue are **stitched**
when their oldest/newest members are similar — this links the same table across the PDF → Word →
Excel changes (≈1,000 tables span the Word and Excel eras, ≈600 the PDF and Word eras). Tables
without row labels need similar titles (≥0.6), groups with row labels must share them (≥0.25).
Inside one table, cells that would map to the same series and period are told apart by the full
column text, then by column/row position, so no value is silently dropped. Quality metrics:
`uv run python scripts/series_metrics.py sv`.

In section 142 the tables of wages and of employees have the same rows and nearly the same headings,
so they are told apart by what they measure (`src/armstat/series/subjects.py`): average wages of all
employees, wages of part-time and contract workers, number of employees, ratio of the wages of women
and men. Tables that measure different things are never put together. The extraction keeps three
paragraphs of a Word heading; the beginning of a longer one is taken from the text of the file.

In the tables of water quality the rows are observation points, and the number of a point is a part of the
key of its row: `117 մակերևույթից` and `131 մակերևույթից` ("from the surface") are two points of a lake. A table
is known by the header «Դիտակետի համարը» in any of its issues. In all other tables a code before the name
("10 Food") is left out of the key, because some issues print it and others do not.

A number that is a part of the name stays in the key in every table: the size of an enterprise
(`31 և ավելի մարդ`, "31 and more persons"), an age (`9 տարեկան`), a share of a full-time post
(`0.75 դրույքով`), a duration, a number of rooms or children, a depth or an area, and the year in "as of
1 January 2008". So the old size classes (6–15, 16–30, 31 and more, figures up to 2015) and the new ones
(10–49, 50–249, 250 and more, figures from 2015) are different series.

**Column headings.** A PDF or Word table continued on the next page repeats only the row of
column numbers ("Ա | 1 | 2 | 3"); its columns take the headings of the last table before it in
the same file that ends with those numbers, or that stands over the same columns without them.
The column number then leaves the headings: the same column has another number in other editions.
A month takes the year printed under it ("հունվար | 2017թ." is January 2017), and one heading
cell over several columns that lists as many years one after another ("հունվար հունիս 2006թ.
2005թ.") gives the i-th year to the i-th column.

**Cells of Word tables and sheets.** In some Word tables, mostly of 2010–2015, and in some sheets the cells of the rows do not stand
under the cells of the header. A row without empty cells and with as many cells as the header has
columns shows it: two of its figures stand under one heading, one stands under the heading of the row
names, or a cell crosses the border of two headings. The cells of such a row go with the columns in
their order, and so do the rows with empty cells that are laid out the same way
(`src/armstat/series/headers.py`). Every other row keeps the heading right above each figure.
`observations.source_col` is always the place of the cell in the table.

A sheet is read this way only when some of its figures take several columns, and each of its tables
apart.

**Several tables on one sheet.** About 3,700 sheets have several tables one under another
(`src/armstat/series/stacked.py`). The figures of a lower table take the names, units and periods of
its own header. When it prints only a new line of years or units, the names come from the header above
it; a line over its rows ("II quarter", "in % to the previous month") goes to all its columns. A month
without a year takes the year printed over the column. A lower table titled for a whole past year ("…,
2021" in the issue for March 2022) holds the figures of that year; under the first header of a sheet
such a title does not date the figures, which have the period of the issue. When a header names a
period after the issue ("2019" in the issue for 2018), the figure has the period of the issue. The
sheet stays one `table`, and `observations.source_row` and `source_col` give the place of the cell on
it. Some lower tables print no name of their own: their figures differ from those of the table above
only by the row.

**Two titles in one table.** In some sheets an old title was left beside the right one ("Volume of
services … 2018 / Volume of services … 2024"). When the two differ only in their periods, the one
with the year of the issue gives the period.

**Months in rows, years over the columns.** In a table with "January, February …" in its rows and
"2012 | 2013" over its columns, the year of a figure comes from its column, not from the title. A column that
compares two years ("2019 / 2018") has the year that is compared, 2019. When such a pair is the only
one in the table and the title names the next year, the pair was left from an old issue and the title
gives the year. A row or a column such as "in % to GDP" is a `value` with the unit per cent, in a table
in drams and in a table of shares of the total alike.

When the months start again below and the columns name only one year, the next months are those of the
next year. In the lower tables a stock "as of 1 April" or "at the end of September" is a `value` of
that date or month, and a column under "+ / -" is a difference (`abs_yoy`, `abs_prev`), not a ratio. On
a sheet with several tables "2016=100" over a column is the base of the index: it gives `reference`,
not the year of the figure.

In the lower tables a year may also stand in a cell of its own beside the name of a row ("of them, in
Yerevan | 2014"): the figures of the row have that year. Columns of shares under one name without a
period ("2014 | Share, % | 2015 | Share, %") have the period of the amounts to their left.

**Revised values.** The bulletin marks a figure revised since the previous issue with a lozenge
(`793 602◊`); it is read as a number, and `observations.value_text` keeps the mark. A year among
the figures is left out only when it is one: a column of years, a heading repeated between the rows
(also with a footnote, "20052") or the names of the lines of a chart after the figures of a row.
Tables Armstat put into an issue by mistake are replaced by the right ones of the same issue, listed
with the reason in [`series/corrections.toml`](../corrections.toml).

The same file corrects the periods of three tables where the publisher left the header of an old issue and
the figures prove another period. In issue 1939 the shares of receivables printed as of the end of
September 2016 are those of the end of 2016: 452,546.9 of 873,503.8 million drams is 51.8 %. In issue
2558 the ratios of January and February 2023 stand under "2022 / 2021": 573 persons are 87.2 % of the 657
of January 2022. In issue 1131 the wages of January and February 2010 in euros and roubles stand under 2009:
185 euros are 79.7 % of the 232 of January 2009.

On the sheet of issue 2485 on demand for labour the figures stand one column to the left of their headers and the
last share is there twice. The `[[columns]]` entries put the figures under their headers, the repeated ones are not read.

**Checks.** For flow indicators with both monthly and year-to-date values, the sum of the months
equals the year-to-date value (±0.5%) in ≈85% of ≈20,200 checks; the differences are revisions
(year-to-date values of later issues include revised earlier months).

**Limitations.** Matching is automatic: when a table or a row label changes substantially, a
series is split in two. Many tables are one-off cross-sections (education by academic year,
crime, lists of countries or products) and give short series. PDF tables (2000–2009) are
detected only when ruled. Periods are read from headers; a small share of cells whose period
cannot be determined is skipped (see the build statistics). A table "as of 1 April" in the issue of
January–March is the state at the end of that issue and has its period. When a title names several
periods, the one compared with ("September 2012, in % to December 2011") is not the period of the table.
