**Source.** The 2024 agricultural census: 12 volumes (the country, Yerevan, the ten marzes), an Excel sheet per
table in Armenian, Russian and English. The census has 14 sections with over a hundred tables on
land, crops, livestock and machinery; the database has **table 11 only**: holdings engaged in non-agricultural activities.

| Indicator | Territories | Other dimensions |
|---|---|---|
| `holdings_non_agricultural` | the country, 10 marzes, 70 communities, Yerevan and its 12 districts | `activity`: `total`, `processing`, `trade`, `agritourism`; `status`: `individual`, `legal` |

- **Period.** 11 October 2023 to 10 October 2024 (`period_type = 'period'`), one census, no series in time.
- **Activities do not add up.** A holding with two or more activities is counted in each of them and once in `total`.
- **Agritourism.** 965 holdings without legal status and 16 with it: two columns of the table, two values here. Of
  the holdings with legal status the census publishes those engaged in agritourism only.
- **Territories.** The first row of a volume is its territory, the rows below are its parts, so "Armavir" under the
  marz of Armavir is the community. The parts add up to the marz, and the marzes to the country, in every column.
- `-` is stored as 0 with the dash in `value_text`. Counts are whole: the sheets keep the traces of weights
  (2.0000000000000004).

The Armenian sheet gives the value; the Russian and the English ones are compared with it and agree in every cell.
Two spellings of theirs are added to the reference: "Ачапняк" (Ajapnyak) and "Araqs" (Araks).
