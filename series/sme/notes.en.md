**Source.** *Small and medium entrepreneurship in the Republic of Armenia*, nine annual issues of
2018–2026 with the data of the previous year (2017–2025). Each issue has an Armenian and an English
Word file, the last three also Excel files by chapter. Only the tables **by section of NACE** are
read; the parallel tables by marz (x.2), the structures, the shares in GDP and the large groups of
activities are not.

**Dimensions.** `nace`: sections B–J, L, M, N and the division S95. `total` is the sum of these rows:
agriculture (A), finance (K), public administration (O), education (P), health (Q), arts (R), S94 and
S96 are outside the collection. `size`: the class by the number of wage-earners.

| Indicators | Sizes |
|---|---|
| `enterprises`, `turnover` | total, micro, of which without wage-earners (`emp_0`), small, medium, large |
| `employees` | total, micro, small, medium, large |
| `wage_average`, `tax_*` | total, `sme`, micro, small, medium, large |
| `value_added` | the same since 2020; 2017–2019: total, `micro_small`, medium, large |
| `enterprises_new`, `enterprises_closed`, `survived_1y` … `survived_3y` | total, micro, `emp_0`, `emp_1_4`, `emp_5_9`, `emp_10_19`, `emp_20plus` |

Taxes assessed (`tax_profit`, `tax_vat`, `tax_turnover`, `tax_excise`, `tax_income`) are published since
the data of 2022.

**How tables are recognised.** By the caption, not by the number. In the Word files the caption of a
table can stand after it, so a table by activity without a caption of its own takes the one of the next
table. The year is the one in the caption or in the heading of the chapter, not the year of the issue.

**The same value in several files.** Armenian and English, Word and Excel repeat one table. One value is
stored, the others are compared with it. Where they differ, the file whose totals add up is taken:

- closed enterprises of 2024 (table 8.3): in Excel the column "20 and more" is shifted by a row; the
  Word files are right (15,749 + 51 + 27 = 15,827);
- misprints of one file: employees in construction in 2023 (28,959, not 2,959), profit tax of large
  manufacturers in 2023 (22,049.5, not 2,049.5), turnover of manufacturing in 2018 (1,063,118.8).

**How to read the values.** `-` (absent) is stored as 0 with the dash in `value_text`; in average wages it
is skipped. Sums of employees can differ by 1–2 persons (averages of the year).

**Break in value added.** The values of 2024 and 2025 equal those of `sbs`, while for 2023 the two differ
(manufacturing 797,628.0 here, 971,959.8 in `sbs`); the handbooks do not say why. Until this is known,
do not read the growth from 2023 to 2024 from this series.
