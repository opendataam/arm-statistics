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
| `unit` | unit of measure (`mln_amd`, `th_t`, `mln_usd`, …); `-` for percentages |

Indicators are the kind of value: `value` (level), `pct_yoy` (% of the same period of the
previous year), `pct_prev` (% of the previous period), `pct_dec` (% of December of the previous
year), `pct_ref` (% of another reference period, dimension `reference`), `share` (% of total).
Percentages are stored as published: 105.8 means +5.8%. The period type (`month`, `ytd` =
January to month, `quarter`, `half`, `year`) is in `observations.period_type`; a series can
contain monthly and year-to-date values — filter by `period_type`.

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

**Checks.** For flow indicators with both monthly and year-to-date values, the sum of the months
equals the year-to-date value (±0.5%) in ≈85% of ≈12,000 checks; the differences are revisions
(year-to-date values of later issues include revised earlier months).

**Limitations.** Matching is automatic: when a table or a row label changes substantially, a
series is split in two. Many tables are one-off cross-sections (education by academic year,
crime, lists of countries or products) and give short series. PDF tables (2000–2009) are
detected only when ruled. Periods are read from headers; a small share of cells whose period
cannot be determined is skipped (see the build statistics).
