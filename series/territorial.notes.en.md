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
- **Handbooks** (`marzes_in_figures`, `housing`): measures are defined by rules on the table
  title and the column headers (`Measure` in `territorial.py`); only Excel and Word files are
  read, PDF tables are skipped. A table is skipped when fewer than half of its rows are
  territories (several tables in one sheet).

Check the results before use: the rules select tables by their titles, and one value per release
is kept (exact values before values in thousands, Excel before Word).
