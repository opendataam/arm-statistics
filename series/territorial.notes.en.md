**How the database is built.** This series is built by a territorial builder
(`src/armstat/series/territorial.py`): it reads selected tables whose rows are territories and
resolves every row to a code of the territorial reference [`series/territories.toml`](../territories.toml)
(`ք. Աշտարակ`, `ք.Աշտարակ (մարզկենտրոն)`, `Ashtarak town` -> `AM-AG.city.ashtarak`). The same
codes are used by every series database, see [Territories](../../docs/en/series.md#territories).

- **Dimensions.** `territory` - a code of the reference (names in `dimension_values`, the type in
  `note`); `area` - `total`, `urban` or `rural` (columns "քաղաքային" / "գյուղական", rows
  "գյուղեր" / "գյուղական բնակավայրեր" under a marz or a community, parts "բ) քաղաքներ" /
  "գ) գյուղեր" of a split table); the census also has `sex`.
- **Indicators.** One indicator per measure with its own unit (persons, km, units, m², drams).
  Values published in thousands are converted (`value_text` keeps the published text); stocks have
  `period_type = 'date'` (1 January or 31 December), annual flows and prices `year`.
- **Census** (`population_census`): tables 1.1.1 (present population) and 1.1.2 (permanent
  population) of the 2022 census, by sex: the country, the marzes and Yerevan with their urban and
  rural parts, the districts of Yerevan, the 70 communities with their cities and rural
  settlements, as of the census dates 10.10.2001, 12.10.2011 and 13.10.2022 (2001 and 2011 in the
  boundaries of 2022).
- **Population by ethnicity** (`population_by_ethnicity`, dimension `ethnicity`): the permanent
  population by the ethnicity declared at the census, read from the cells of every table with a
  Yezidi row or column in the census volumes, the demographic handbook and the monthly bulletin.
  The country by sex and urban / rural part comes from table 5.1 of the census volumes (2011 and
  2022; the age groups show that the table covers the whole population). The same table of the
  volumes of the marzes and Yerevan (series `population_census_marz`, from the census section of
  the site) is read the same way, and the marz is taken from the volume title. Yerevan and the marzes
  come from tables of other series: 2001 from annex 2 of the January–March 2004 bulletin, in the
  boundaries of 2001 (Aragatsotn and Kotayk differ from table 1.1.2 by 1,627 persons), and 2022
  from table 8.8 of the 2024 demographic handbook (no year in the title: the last census before
  the publication). `ethnicity = total` is the population of the table. A group (territory ×
  area × sex of one file) is kept only if its ethnicities add up to its total (±2 persons), so a
  page, row or header lost by the extraction drops the group instead of leaving it incomplete.
  When a PDF page has lost its header, the first column is taken as the total if it is the sum of
  the age groups. `other` is whatever the table does not list, so in 2001 it includes Indians,
  Persians and Georgians. Communities by ethnicity are not published.
- **Handbooks** (`marzes_in_figures`, `housing`): measures are defined by rules on the table
  title and the column headers (`Measure` in `territorial.py`); only Excel and Word files are
  read, PDF tables are skipped. A table is skipped when fewer than half of its rows are
  territories (several tables in one sheet).

Check the results before use: the rules select tables by their titles, and one value per release
is kept (exact values before values in thousands, Excel before Word).
