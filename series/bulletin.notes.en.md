**How the database is built.** This series is built by the generic bulletin builder
(`src/armstat/series/bulletin.py`), the same one as the monthly *Socio-economic situation* bulletin
— see [`series/sv/README.en.md`](../sv/README.en.md) for the dimensions (`section`, `table`, `item`,
`variable`, `unit`), the indicators (`value`, `pct_yoy`, `pct_prev`, `pct_dec`, `pct_ref`, `share`),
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
  `period_start = period_end` = that date, unless a column names its own period.
- **Legacy fonts.** As in `sv`, labels of old PDF files left in 8-bit Armenian fonts
  (`ÎáõÉïÇí³ïáñÝ»ñ`) are decoded from ArmSCII-8 before matching.
- **No Russian names.** These bulletins have no Russian version; `name_ru` is empty except for the
  units and the section.

The builder works without series-specific rules, so check the results before use: a table whose
layout changed may be split into several `table` values, and `v_revisions` shows periods published
with different values by several issues (revisions or a wrong match).
