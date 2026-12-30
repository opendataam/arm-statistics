Data on cities, communities and regions are spread over many series, each with its own spelling
of the names (`ք. Արտաշատ`, `ք.Արտաշատ (մարզկենտրոն)`, `Ալավերդի համայնք[1]`, `Արագածոտնի մարզ3`,
`t.Ashtarak`). The territorial reference [`series/territories.toml`](../../series/territories.toml)
gives every territory one code; `armstat territories` (also run at the end of `armstat series`)
links the series databases to it and collects their values in `data/territories.duckdb`.

Codes: `AM` (the country), `AM-<marz>` ([ISO 3166-2:AM](https://en.wikipedia.org/wiki/ISO_3166-2:AM):
`AM-ER` Yerevan, `AM-AG` Aragatsotn, ...), then `<marz>.<type>.<name>`: `AM-AG.city.ashtarak`
(the city), `AM-AG.community.ashtarak` (the enlarged community), `AM-AG.region.ashtarak` (the
pre-reform region), `AM-ER.district.kentron` (a district of Yerevan). The city slugs are those of
the `city` dimension of `cpi`. A city has its `community_code` and `region_code`.

How names are matched (`armstat.territories`): footnote marks (`[1]`, `3`, `*`), notes in
parentheses (`(մարզկենտրոն)`, `(marz centre)`) and `որից՝` / `including:` are dropped; `ք.`,
`c.`, `t.`, `town` mark a city, `մարզ` a marz, `համայնք` / `community` a community,
`տարածաշրջան` / `district` a region; Armenian genitive forms (`Աշտարակի`, `Ալավերդու`,
`Ամասիայի`) are generated; upper-case `ԵՎ` = `և`. A bare name is a marz first (`Արարատ`), a city
in tables of cities. Rows "rural settlements" / "գյուղեր" under a marz or a community are its
rural part (`area = 'rural'`); columns "urban" / "rural" give `area` too.

What is linked:

| Database | Territory dimension | Linked |
|---|---|---|
| `population` | `item` (row labels) | country, marzes, Yerevan districts, 48 cities, 37 regions, 70 communities (from 1 January 2023); `variable` gives the area |
| `population_census` | `territory` (codes) | census 2022 tables 1.1.1 / 1.1.2: present and permanent population by sex, communities with their cities and rural settlements, as of 10.10.2001, 12.10.2011 and 13.10.2022 (2022 boundaries); population by ethnicity of the country, Yerevan and the marzes (2001, 2022; 2011: the country) |
| `marzes_in_figures` | `territory` (codes) | cities: permanent population as of 1 January, average market price of 1 m² of apartments, street gas network and gasified dwellings; districts of Yerevan (prices) |
| `housing` | `territory` (codes) | marzes with their urban and rural parts and cities: housing stock, apartments of multi-apartment buildings, detached houses, gas network and gasified dwellings, apartment prices |
| `agri_census_2024` | `territory` (codes) | agricultural census 2024, table 11: holdings with non-agricultural activities (processing, trade, agritourism) of the marzes, the 70 communities, Yerevan and its districts |
| `cpi` | `city` | the observed cities |
| `sv` and other generic bulletins | `item` | rows that are territories |

Every linked series database has a table `territory_map` (dimension value -> territory code or
area) and a view `v_territory_values` (territory_code x area x period x value).
`data/territories.duckdb` has the reference (`territories`, `territory_names`), all links
(`territory_links`), all linked values (`territory_values`) and the view `v_population`: the
population of every territory from every source, in persons, with the census the value is based on
(`census_base`). The population bulletin was not recomputed backwards after a census: its series
break between 1 October 2012 and 1 January 2013 (2001 -> 2011 census) and between 1 October 2023
and 1 January 2024 (2011 -> 2022 census). The issue of 1 January 2013 gives that date on both bases;
`v_population` takes the value closest to the next date (`n_values` > 1 marks such dates). The
population of a community in all sources is one query:

```sql
-- duckdb data/territories.duckdb
SELECT date, source, population, sex, area, value
FROM v_population
WHERE territory_code = 'AM-LO.community.alaverdi'
ORDER BY date, source;
```

Limitations:

* Communities before the enlargement (about 900, 2016-2022) are not in the reference, and there is
  no mapping "old communities -> new communities"; a row "X համայնք" is always the enlarged
  community, so in tables published before the reform it may be the smaller old community. Villages
  are not in the reference.
* A bare name in a generic bulletin (`Արմավիր` in a table of cities of `sv`) is taken as the marz:
  the generic `item` dimension is shared by all tables.
* `marzes_in_figures` and `housing` are read by rules (`armstat.series.territorial`): selected
  tables only, from Excel and Word files (PDF tables are skipped); values published in thousands
  are converted (persons, m²), the published text stays in `value_text`.
