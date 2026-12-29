**Source.** *Labour market in Armenia*, an annual handbook: Word files until the 2023 issue, Excel files
since 2024 (Armenian and English). The database has the tables **by section of NACE Rev. 2**; the
handbook has many more (by age, education, occupation, marz). The older issues use NACE Rev. 1 and are
not read.

| Indicators | Years | Activities | Other dimensions |
|---|---|---|---|
| `employed` | 2012–2024 | A–U | sex since 2014, `area` (urban / rural) since 2016 |
| `hours_usual` | 2014–2017, 2019–2024 | A–U | sex and `area` in 2023 and 2024 |
| `hours_actual` | 2014–2017, 2019–2022 | A–U | sex, `area` |
| `labour_cost` | 2010–2017, 2019–2024 | A–S | `component`: wages with four parts, five other costs, `total` |
| `trained`, `internships`, `trainings`, `training_cost` | 2023, 2024 | groups of sections (`B-E`, `F`, `HJ`, `K-N`, `O-Q`, `AGIRS`) | sex, `sector` |
| `conditions_structure`, `conditions_employees` | 2023, 2024 (end of year) | A–F, H, Q and parts of J, O, R | sex, `sector`, `conditions` |

The year is the one of the column or of the title: an issue has the data of the previous year, the Word
issues also of the year before it.

**Employed persons are not employees.** `employed` comes from the survey of households and includes the
self-employed and informal work; it cannot be compared with the number of employees in the monthly
bulletin or in `sbs`.

**Breaks.**

- The method of the labour force survey was revised in 2018. Construction goes from 36.1 thousand in
  2017 to 98.4 thousand in 2018, agriculture from 317.1 to 266.2 thousand: draw a break.
- In 2013 the labour cost changes its composition: `social` falls from 18,542 to 1,182 AMD and `wages` rise
  from 118,190 to 154,973 AMD. Do not compare the components before and after.

**Working conditions.** `conditions_structure` is the composition by activity in per cent (each column adds
up to 100), not the share of an industry's employees who work in harmful conditions. The numbers behind the
100% are in `conditions_employees`. Transport is without postal services; J covers divisions 58, 59, 61,
O the classes 84.24 and 84.25, R the division 91.

**Defects of the source, kept as published or avoided.**

- 2021, education, rural: 18.0 thousand is printed in two issues, while the total less urban gives 48.0.
- 2015, hours actually worked: in the table "usual and actual" of the 2017 issue the column is shifted by a
  row; the values are taken from the table by sex and residence of the same issue.
- Labour cost of 2021 in manufacturing (221,956) is 10,000 more than the sum of its components, and the total
  (240,772) is 1,000 more; small differences for K, Q (2017) and M (2011).
- The issue of 2019 has the employed of 2018 without a year in the header: they are taken from the next one.
- 2024, conditions: a row of publishing (J 58) carries the code of O; it is recognised by its name.

`-` (absent) is stored as 0 with the dash in `value_text`, except in hours.
