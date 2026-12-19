# Database design

Armstat publications are recurring **report series**: the same bulletin is released every
month, quarter or year with the same tables. The data is therefore organised in two levels:

| Database | Content | Built by |
|---|---|---|
| `data/registry.duckdb` | **registry**: series, publications, files, tables (metadata only), table templates, indicator metadata | `armstat build` |
| `data/series/<code>.duckdb` | **one database per report series**: long time series (indicator × dimensions × period → value) with the source of every value | `armstat series <code>` |
| `data/territories.duckdb` | **territory layer**: the territorial reference (`series/territories.toml`) and the values of all series databases linked to it - one code per city, community, region or marz in every source ([series.md#territories](series.md#territories)) | `armstat territories` (also at the end of `armstat series`) |

Raw extraction results (page texts, table grids, heuristic cell normalisation) stay in
`data/staging/*.parquet`: they are the input of the series builders, not a product.

Column-level descriptions: [dictionary.md](dictionary.md). List of series and their coverage:
[series.md](series.md). Row counts: [statistics.md](statistics.md).

## Registry

```mermaid
erDiagram
    series ||--o{ publications : series_code
    publication_types ||--o{ publications : type_id
    publications ||--o{ publication_themes : pub_id
    themes ||--o{ publication_themes : theme_code
    publications ||--o{ publication_items : pub_id
    publication_items ||--o{ resources : "pub_id, item_no"
    resources }o--|| downloads : url
    downloads ||--o{ files : url
    files }o--|| documents : sha256
    documents ||--o{ data_tables : sha256
    table_templates ||--o{ data_tables : template_id
    series ||--o{ indicators : series_code
```

| Layer | Tables | Grain |
|---|---|---|
| Catalog | `series`, `publication_types`, `themes`, `publications`, `publication_themes`, `publication_items`, `resources` | series / publication / section / link |
| Files | `downloads`, `files` | URL / content file (after unpacking archives) |
| Tables | `documents`, `data_tables`, `table_templates` | file / table / template |
| Indicators | `indicators` | indicator of a series database |

Key ideas:

- **Series.** Every publication is assigned to a series by rules in
  [`series/series.toml`](../../series/series.toml) (regular expressions on the English title);
  the reporting period is parsed from the title (`period_type`, `period_start`, `period_end`).
  About 40 series cover 97% of the publications; the rest are one-off reports (`other`).
- **Census volumes.** The census results by marz and Yerevan (2001, 2011, 2022) are published
  outside the catalog, in the census section of the site. Each volume is a publication of the
  series `population_census_marz` with `pub_id` = 1,000,000 + the nid of its page, an item per file
  link (`section_code` = table number, e.g. `5.1`) and no `year` ([data.md](data.md#census-section)).
- **Content addressing.** Documents and tables are keyed by the SHA-256 of the file, so the same
  file linked several times is stored once.
- **Primary tables.** Most issues are published in Excel, Word and PDF with the same tables.
  `data_tables.is_primary` marks tables from the best format available for the publication
  (Excel > Word > PDF). A format counts only when its tables hold at least a third of the numbers
  of the richest format of the issue: some issues have Word files with only the cover and
  contacts (the tables are embedded objects) or an Excel file for one section, next to a complete PDF.
- **Table templates.** `table_templates` groups "the same table" across issues of a series: the
  key is the series, the script of the document, the section code from the file name
  (`sv_09_26a_121.xlsx` → `121`), the sheet name and the title without periods and numbers. This
  is the starting point for writing a series builder.
- **No cell contents.** The registry describes tables (`title`, `unit`, `header_text`,
  `row_labels`) but does not store their values.

Views: `v_publication_files` (every file of every publication), `v_tables` (tables with series,
publication and template), `v_series_coverage` (series × year), `v_archive_members` (files from
archives matched to publication sections), `v_indicators`.

## Series databases

All series databases share one schema ([`sql/series_schema.sql`](../../sql/series_schema.sql)):

```mermaid
erDiagram
    indicators ||--o{ timeseries : indicator_code
    timeseries ||--o{ observations : ts_id
    releases ||--o{ observations : pub_id
    dimensions ||--o{ dimension_values : dimension_code
```

| Table | Content |
|---|---|
| `indicators` | what is measured: name (hy/ru/en), unit, measure, frequency, dimensions |
| `dimensions`, `dimension_values` | classifications (e.g. COICOP products, cities) with names in three languages |
| `timeseries` | one row per indicator × combination of dimension values; first/last period |
| `observations` | values: period, value, release (`pub_id`), source cell (file, sheet, row, column) |
| `releases` | issues of the series used as sources |

Two kinds of builders exist: a **specific** builder knows the semantics of its tables (the CPI
builder maps rows to COICOP codes and columns to well-defined measures); the **generic bulletin
builder** works for any periodic bulletin and keeps the bulletin's own structure as dimensions
(see [series/sv/README.en.md](../../series/sv/README.en.md)).

Every period is usually published by several releases (monthly bulletins repeat the year to
date; later issues revise earlier values). All of them are kept; `observations.is_latest` marks
the value of the most recent release. Views:

- `v_series` — latest values with one column per dimension and its names (`<dimension>_name_hy`,
  `_name_ru`, `_name_en`): **the main entry point**;
- `v_revisions` — periods whose value differs between releases.

### Example: consumer price index

```sql
-- data/series/cpi.duckdb: inflation (December on December) since 2009
SELECT year(period_start) AS year, value
FROM v_series
WHERE indicator_code = 'cpi_yoy' AND product = '00' AND city IS NULL AND month(period_start) = 12
ORDER BY 1;

-- food prices in Yerevan, change on the same month of the previous year
SELECT period_start, value
FROM v_series
WHERE indicator_code = 'cpi_yoy' AND product = '01' AND city = 'yerevan'
ORDER BY 1;

-- products with names in English and Armenian
SELECT value_code, name_en, name_hy, level FROM dimension_values
WHERE dimension_code = 'product' AND value_code LIKE '01.1%' ORDER BY 1;
```

### Example: socio-economic situation (generic bulletin)

The `sv` database is built by the generic bulletin builder: dimensions `section`, `table`
(the same table across issues), `item` (row), `variable` (column without periods), `unit`;
indicators `value`, `pct_yoy`, `pct_prev`, `pct_dec`, `pct_ref`, `share`, `abs_yoy`, `abs_ref`; `period_type`
distinguishes months, year-to-date values, quarters and years.

```sql
-- data/series/sv.duckdb: long series (5+ years of values)
SELECT ts_id, indicator_code, dim_key, n_periods, first_period, last_period
FROM timeseries WHERE n_periods >= 60 ORDER BY n_periods DESC LIMIT 20;

-- monthly retail trade turnover by type of outlet, million drams
SELECT period_start, item_name_hy, item_name_ru, value
FROM v_series
WHERE section = '126' AND indicator_code = 'value' AND period_type = 'month' AND unit = 'mln_amd'
  AND lower(table_name_hy) LIKE '%մանրածախ առևտրի շրջանառությունն ըստ առևտրի օբյեկտների%'
ORDER BY period_start, item_name_hy;
```

### Example: registry

```sql
-- data/registry.duckdb: which series have Excel files and since when
SELECT series_code, min(year), count(*) FROM publications
WHERE 'excel' = ANY(file_formats) GROUP BY 1 ORDER BY 3 DESC;

-- the most stable tables of the monthly socio-economic bulletin
SELECT template_id, section_key, n_publications, first_period, last_period, example_title
FROM table_templates WHERE series_code = 'sv' ORDER BY n_publications DESC LIMIT 20;

-- indicators available in series databases
SELECT * FROM v_indicators;

-- descriptions are stored in the database itself
SELECT table_name, column_name, comment FROM duckdb_columns() WHERE table_name = 'data_tables';
```

## Exports

`make export` writes every table and view of the registry and of each series database to Parquet
(`data/export/registry/*.parquet`, `data/export/series/<code>/*.parquet`); `v_series.parquet` is the
flat table for tools that do not read DuckDB types such as MAP. Published builds are attached to the
[releases](https://github.com/opendataam/arm-statistics/releases) of the repository.
