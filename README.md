# Armstat publications database

**English** · [Русский](README.ru.md) · [Հայերեն](README.hy.md)

Collector and [DuckDB](https://duckdb.org) database of the official publications (bulletins,
reports, yearbooks and other documents) of the **Statistical Committee of the Republic of
Armenia** published at <https://armstat.am/en/?nid=82> in Armenian, Russian and English as PDF,
MS Word and MS Excel files, and of the population census results by marz and Yerevan (2001, 2011,
2022) from the census section of the site.

Armstat publications are recurring **report series** (monthly socio-economic bulletin, consumer
price index, industry, population, annual handbooks, …). The repository therefore produces:

- **`data/registry.duckdb` — the registry**: 41 report series, ≈2,240 publications since 1997
  (titles in three languages, reporting periods, types, themes), every file (≈77,000 content files
  after unpacking archives), every extracted table with its metadata and template ("the same table"
  across issues of a series), and the metadata of published indicators. No table contents.
- **`data/series/<code>.duckdb` — one database per report series** with long time series
  (indicator × dimensions × period → value), all releases (revisions) and the source cell of
  every value. Built so far: the consumer price index (`cpi`, monthly series from January 2009
  for ≈350 COICOP products and the observed cities) and the monthly *Socio-economic situation*
  bulletin (`sv`, all sections, 2000–2026, generic bulletin builder); the generic bulletin builder
  also builds 11 other bulletins: industry (`ind_commodities`, `ind_nace2`, `ind_nace2_marz`,
  `ind_nace5`, `ind_size`), construction, population, food security and poverty (`fsp`) and
  agriculture (`agri_realization`, `crop_harvest`, `agri_machinery`); three databases by type of
  economic activity (NACE Rev. 2 sections): structural business statistics (`sbs`, 2023–2025), small and
  medium entrepreneurship (`sme`, 2017–2025: number, size, turnover, birth and death of enterprises, taxes)
  and the labour market (`labour_market`, employed persons of the labour force survey 2012–2025, hours,
  labour cost, the employed in tourism); and the holdings of the 2024 agricultural census with non-agricultural
  activities, agritourism among them, by community (`agri_census_2024`) — see [series.md](docs/en/series.md).

The pipeline collects the catalog and all files, unpacks archives, extracts text and tables from
PDF, Word (`.doc`/`.docx`) and Excel (`.xls`/`.xlsx`) — repairing legacy Armenian (ArmSCII-8) and
Cyrillic encodings — builds the registry and then the series databases.

## Download the data

The built databases are attached to the [releases](https://github.com/opendataam/arm-statistics/releases/latest) of this repository (they are
too large for git):

- `registry.duckdb.zst`, one `<code>.duckdb.zst` per series database (`sv.duckdb.zst`,
  `cpi.duckdb.zst`, `fsp.duckdb.zst`, … — 20 in all, see [series.md](docs/en/series.md)) and
  `territories.duckdb.zst` (one territory code in all series) — DuckDB databases compressed with
  [zstd](https://facebook.github.io/zstd/): `zstd -d sv.duckdb.zst`, then `duckdb sv.duckdb`;
- `<db>__<table>.parquet` — every table and view as Parquet, e.g. `sv__v_series.parquet` (latest
  values with dimension names in Armenian, Russian and English) or `registry__publications.parquet`;
- `SHA256SUMS` — checksums.

The territory codes are those of [arm-territories](https://github.com/opendataam/arm-territories), the shared directory of Yerevan districts, communities and cities for all Open Data Armenia repositories; it also records changes of the community composition (with dates) and links to the codes of other sources.

Parquet files can be queried in place, without downloading:

```sql
SELECT period_start, value FROM 'https://github.com/opendataam/arm-statistics/releases/latest/download/cpi__v_series.parquet'
WHERE indicator_code = 'cpi_yoy' AND product = '00' AND city IS NULL ORDER BY 1;
```

## Quick start

```bash
uv sync --extra dev                 # install (needs Python ≥ 3.11, uv; 7-Zip and LibreOffice recommended)
make all                            # catalog → download → unpack → extract → build → series → docs
duckdb data/series/cpi.duckdb       # explore a series database
duckdb data/territories.duckdb      # one territory code for all series: SELECT * FROM v_population
```

```sql
-- inflation, December on December
SELECT year(period_start) AS year, value FROM v_series
WHERE indicator_code = 'cpi_yoy' AND product = '00' AND city IS NULL AND month(period_start) = 12;
```

The full download takes several hours: armstat.am is slow. All stages are resumable and
incremental — run `make all` again to continue or to pick up new publications.

## Documentation

| | English | Русский | Հայերեն |
|---|---|---|---|
| Source data | [data.md](docs/en/data.md) | [data.md](docs/ru/data.md) | [data.md](docs/hy/data.md) |
| Database design | [database.md](docs/en/database.md) | [database.md](docs/ru/database.md) | [database.md](docs/hy/database.md) |
| Report series (generated) | [series.md](docs/en/series.md) | [series.md](docs/ru/series.md) | [series.md](docs/hy/series.md) |
| Data dictionary (generated) | [dictionary.md](docs/en/dictionary.md) | [dictionary.md](docs/ru/dictionary.md) | [dictionary.md](docs/hy/dictionary.md) |
| Statistics (generated) | [statistics.md](docs/en/statistics.md) | [statistics.md](docs/ru/statistics.md) | [statistics.md](docs/hy/statistics.md) |
| Pipeline and maintenance | [pipeline.md](docs/en/pipeline.md) | [pipeline.md](docs/ru/pipeline.md) | [pipeline.md](docs/hy/pipeline.md) |

## Repository layout

```
src/armstat/     Python package (crawler, downloader, extractors, registry, series builders)
series/          report series: series.toml (rules) and per-series specs, notes and READMEs
sql/             registry_schema.sql, registry_views.sql, series_schema.sql, dictionary.json (EN/RU/HY)
docs/            documentation in en/ru/hy
tests/           unit tests and HTML fixtures
scripts/         helper scripts (Parquet export)
data/catalog/    publication metadata as JSON Lines (versioned)
data/…           raw files, staging, registry and series databases (not versioned)
```

## Databases at a glance

| Database | Main tables / views |
|---|---|
| `registry.duckdb` | `series`, `publications`, `publication_items`, `resources`, `files`, `documents`, `data_tables`, `table_templates`, `indicators`; `v_series_coverage`, `v_tables` |
| `series/<code>.duckdb` | `indicators`, `dimensions`, `dimension_values`, `timeseries`, `observations`, `releases`; **`v_series`**, `v_revisions` |

See [docs/en/database.md](docs/en/database.md) for the design and example queries and
[series/cpi/README.en.md](series/cpi/README.en.md) for the CPI database.

## Source and license

Data: © Statistical Committee of the Republic of Armenia, <https://armstat.am>. Cite the
source when reusing the data. Code: MIT.
