**How the database is built.** This series is built by the generic bulletin builder
(`src/armstat/series/bulletin.py`), the same one as the monthly *Socio-economic situation* bulletin
— see [`series/sv/README.en.md`](../sv/README.en.md) for the dimensions (`section`, `table`, `item`,
`variable`, `unit`), the indicators (`value`, `pct_yoy`, `pct_prev`, `pct_dec`, `pct_ref`, `share`, `abs_yoy`, `abs_ref`),
units and shares, and how the same table is matched across issues. Differences from `sv`:

- **One section.** File names of this series carry no section codes (`2nish_1_06.pdf` is a 2006
  issue, not section 06), so the whole issue is one section `-` named after the series; tables are
  matched within the whole series.
- **Armenian and bilingual files.** Values come from the Armenian files of an issue; issues without
  them (since the mid-2010s many are bilingual Armenian-English workbooks) use the bilingual
  tables. Their labels are split into the Armenian part — used to match tables, rows and columns
  with the Armenian-only issues, so that a series continues across the change of format — and the
  English part, which gives `name_en` of tables, rows and columns (also from an English stub on
  the right of a table). Issues published only in English are not used.
- **Snapshot issues.** Publications "as of" a date (population as of 1 January, agricultural
  machinery as of 1 January) give values with `period_type = 'date'` and
  `period_start = period_end` = that date, unless a column names its own period. In other issues a
  table as of the day after their period ("as of 1 April" in January–March) has the period of the issue.
- **Titles with several periods.** The one compared with ("January–June 2016, in % to January–June
  2015") is not the period of the table.
- **Legacy fonts.** As in `sv`, labels of old PDF files left in 8-bit Armenian fonts
  (`ÎáõÉïÇí³ïáñÝ»ñ`) are decoded from ArmSCII-8 before matching.
- **Format of an issue.** Values come from the primary tables of the registry: Excel, else Word,
  else PDF, but a format with less than a third of the numbers of the richest one is passed over.
  Many industry issues of 2010–2023 come as a complete PDF and Word files with only the cover and
  contacts (the tables are embedded objects); their values come from the PDF.
- **Territory headings (`ind_nace2_marz`).** The PDF issues name a marz once, above the first
  table of its block; the tables of the following pages have only the row of column numbers as
  their title. Every table of a PDF or Word file takes the country, Yerevan or marz of the last
  heading before it as its title, which names the `table`.
- **Crop headings (`fsp`, `crop_harvest`).** The tables of sown areas, yield and harvest by marz have
  the same rows and columns for every crop, so the crop is read from the heading of each table: from
  the text of the PDF page, from the rows of the grid or from the caption. A sheet or a page with
  several tables is split at their headings ("3.2.1", "6.7 …"). One crop with one set of measures is
  one `table` in all issues; a table whose crop is not known gets a `table` of its own with a note
  and is joined with no crop. Rows of column numbers, and columns in which a PDF ran the figures of
  two years together, are left out.
- **Subjects of tables by marz (`fsp`).** Livestock, wages, unemployment, poverty and pest tables also
  have the same rows and columns, so the subject is read from their headings in the same way, and only
  tables of one subject are joined. "Table 3.9. continuation" takes the heading of table 3.9 of the
  same issue, or else of the table before. The livestock output is split into its products (animals
  sold for slaughter, milk, eggs, wool). A table whose heading is lost gets a `table` of its own with
  a note.
- **Cells of Word tables and sheets.** In some Word tables and sheets the cells of the rows do not stand under the cells of
  the header. A row without empty cells and with as many cells as the header has columns shows it: two
  of its figures stand under one heading, one stands under the heading of the row names, or a cell
  crosses the border of two headings. The cells of such a row go with the columns in their order, and
  so do the rows with empty cells that are laid out the same way. Every other row keeps the heading
  right above each figure. `observations.source_col` is always the place of the cell in the table.
  A sheet is read this way only when some of its figures take several columns, and each of its tables
  apart.
- **Several tables on one sheet.** Tables often stand one under another on a sheet. The figures of a
  lower table take the names, units and periods of its own header, a line over its rows ("II
  quarter", "in % to the previous year") or, when it prints only a new line of years, the names of the
  header above it. The sheet stays one `table`.
- **Numbers before a name.** A code before the name of a row ("10 Food") is left out of its key, because some
  issues print it and others do not. A number that is a part of the name stays: the size of an enterprise
  (`250 և ավելի մարդ`), an age (`9 տարեկան`), a share of a full-time post, a duration, an area.
- **Dates of `fsp`.** Livestock numbers are stocks as of 1 January, so in every issue they have
  `period_type = 'date'` and `period_start = period_end` = 1 January of the year over the column. "I
  եռ.", "I եռ./qrtr" and a word cut by the lines of a header ("I | եռամս- | յակ") are quarters. A
  year with the number of a footnote ("20261") is read as the year.
- **No Russian names.** These bulletins have no Russian version; `name_ru` is empty except for the
  units and the section.

Apart from the territory headings of `ind_nace2_marz`, the crop headings of `fsp` and `crop_harvest`
and the subjects and dates of `fsp`, the builder works without series-specific rules, so check the
results before use: a table whose layout changed may be split into several `table` values, and `v_revisions` shows periods
published with different values by several issues (revisions or a wrong match).
