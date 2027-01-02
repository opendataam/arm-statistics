# Pipeline and maintenance

## Requirements

- Python ≥ 3.11 and [uv](https://docs.astral.sh/uv/)
- [7-Zip](https://www.7-zip.org/) (`7zz` or `7z`) for archives; without it only `.zip` and most
  `.7z` archives can be read (via `py7zr`), `.rar` cannot
- [LibreOffice](https://www.libreoffice.org/) (`soffice`) to convert legacy `.doc`/`.rtf` to `.docx`
- ~40 GB of free disk space (raw files ~13 GB, unpacked archives and converted documents ~16 GB, staging and database ~5 GB)

```bash
uv sync --extra dev        # or: make install
```

## Stages

```
armstat catalog   →  data/raw/html/…, data/catalog/*.jsonl
armstat download  →  data/raw/files/…, data/catalog/downloads.jsonl
armstat unpack    →  data/work/unpacked/…, data/work/files.jsonl
armstat extract   →  data/work/converted/…, data/staging/<dataset>/part-*.parquet
armstat build     →  data/registry.duckdb                (registry of series, files, tables)
armstat series    →  data/series/<code>.duckdb           (one time-series database per series)
armstat territories → data/territories.duckdb            (one territory code in all series databases)
armstat docs      →  docs/<lang>/{dictionary,series,statistics}.md, series/<code>/README.<lang>.md
```

`make all` runs everything. Each stage is **idempotent and incremental**:

| Stage | Incremental behaviour | Force full refresh |
|---|---|---|
| catalog | listing pages and census results pages are always re-fetched, publication and census volume pages are cached | `--refresh` |
| download | downloaded URLs are skipped; partial files are resumed (HTTP Range) | delete `data/catalog/downloads.jsonl` |
| unpack | archives already unpacked (by SHA-256) are skipped | delete `data/work/unpacked` |
| extract | files whose SHA-256 is in staging are skipped | `--force` |
| build | always rebuilds the registry into a temp file and swaps it | — |
| series | always rebuilds the selected series databases (default: all with `series_db = true`) and then `data/territories.duckdb` | — |
| territories | links every series database to `series/territories.toml` (`territory_map`, `v_territory_values`) and rebuilds `data/territories.duckdb` | — |

Useful options:

```bash
uv run armstat catalog --workers 4 --interval 0.2     # be gentle with the server
uv run armstat download --formats excel,word          # structured data first
uv run armstat download --retry-failed                # retry 404/HTML failures too
uv run armstat extract --only excel --workers 8
uv run armstat extract --limit 100                    # quick test
uv run armstat extract --retry-errors                 # retry files that failed (e.g. LibreOffice timeouts)
uv run armstat series cpi                             # rebuild one series database
```

Set `ARMSTAT_DATA_DIR=/path/to/data` to keep data outside the repository.

## Directory layout

```
arm-statistics/
├── src/armstat/            Python package
│   ├── cli.py              command line entry point (armstat …)
│   ├── config.py           URLs, languages, data layout
│   ├── http.py             polite HTTP client: rate limit, retries, resumable downloads
│   ├── catalog.py          crawler + HTML parsers of the publication catalog and the census section
│   ├── download.py         file downloader and manifest
│   ├── filetypes.py        format detection by magic bytes
│   ├── unpack.py           archive extraction, inventory of content files
│   ├── extract/            content extraction
│   │   ├── pdf.py          PyMuPDF: page text, ruled tables
│   │   ├── excel.py        openpyxl (.xlsx) / xlrd (.xls)
│   │   ├── word.py         python-docx, LibreOffice conversion of .doc/.rtf
│   │   ├── grid.py         table model + heuristic normalisation to observations
│   │   ├── textfix.py      ArmSCII-8 / cp1251 repair
│   │   ├── numbers.py      number parsing
│   │   └── run.py          orchestration, Parquet staging
│   ├── db/registry.py      registry build (data/registry.duckdb)
│   ├── series/             report series
│   │   ├── registry.py     series rules, table templates
│   │   ├── periods.py      reporting periods from titles, title normalisation
│   │   ├── labels.py       months, quarters, years, cities in row/column labels
│   │   ├── phrases.py      period phrases in table headers (hy/ru/en)
│   │   ├── build.py        framework of series databases (schema, revisions, summaries)
│   │   ├── bulletin.py     generic builder of periodic bulletins (used for sv)
│   │   ├── matching.py     matching the same table across issues (signatures, stitching)
│   │   ├── subjects.py     whole headings and subjects of the wage tables of sv
│   │   ├── activity.py     builders of the tables by economic activity (sbs, sme, labour_market)
│   │   └── cpi.py          builder of the consumer price index series
│   └── docs.py             generated documentation
├── series/                 specifications of report series (data, not code)
│   ├── series.toml         list of series and rules assigning publications to them
│   ├── corrections.toml    tables published by mistake and the right ones of the same issue, wrong periods in titles of issues and over columns, figures not under their headers
│   └── <code>/             per-series files: crosswalks (*.csv), notes.<lang>.md, README.<lang>.md
├── sql/
│   ├── registry_schema.sql registry tables
│   ├── registry_views.sql  registry views
│   ├── series_schema.sql   common schema of series databases
│   └── dictionary.json     table/column descriptions in EN/RU/HY (single source of truth)
├── docs/{en,ru,hy}/        documentation
├── tests/                  unit tests with HTML fixtures
├── scripts/                helper scripts (export)
└── data/                   all data (only data/catalog is versioned)
    ├── raw/html/           cached HTML pages
    ├── raw/files/          downloaded files, byte-exact
    ├── catalog/            parsed metadata, JSON Lines (versioned in git)
    ├── work/               unpacked archives, converted documents, files.jsonl
    ├── staging/            extracted content, Parquet (input of the series builders)
    ├── registry.duckdb     the registry
    └── series/<code>.duckdb  series databases
```

## Updating the database

Armstat publishes new releases every month. A regular update is:

```bash
make catalog download unpack extract build series docs
```

Only new pages and files are fetched and processed. Because `data/catalog/*.jsonl` is
versioned, `git diff data/catalog` shows exactly which publications and links changed.

## Changing the code

- **Site markup changed** — fix the parsers in `catalog.py`; tests in `tests/test_catalog.py`
  use saved HTML fixtures (update them from `data/raw/html`).
- **Census volumes** (census results by marz and Yerevan, outside the catalog, see
  [data.md](data.md#census-section)) — the results page of every census is listed in
  `CENSUS_RESULTS` (`config.py`); add a new census there. A page holding a volume that is also a
  catalog publication goes to `CENSUS_IN_CATALOG`, so it is not taken twice.
- **Better extraction** — change `extract/*.py`, bump the version of the format family in
  `EXTRACTOR_VERSIONS` (`extract/run.py`) and run `armstat extract`: only files of that family
  extracted by an older version are re-processed. A file missing on disk is skipped and keeps
  its earlier extraction (`armstat extract` reports `missing_files`).
- **New column or table** — update `sql/registry_schema.sql` (or `sql/series_schema.sql`), the
  loader in `db/registry.py` (or `series/build.py`) and the descriptions in
  `sql/dictionary.json`, then run `armstat build`, `armstat series` and `armstat docs`.
- **A publication lands in the wrong series** — fix the rules in `series/series.toml`.

## Adding a series database

1. Look at the series in the registry: `SELECT * FROM table_templates WHERE series_code = '<code>'
   ORDER BY n_publications DESC` shows the recurring tables, their titles and years;
   `v_series_coverage` shows which years have Excel files.
2. Write a builder `src/armstat/series/<code>.py`: a subclass of `SeriesBuilder` declaring its
   `indicators` and `dimensions` and implementing `collect()`, which reads the tables of the series
   (`ctx.tables()`, `ctx.staging_observations()`) and yields `Obs` records (indicator, dimension
   values, period, value, release, source cell). `cpi.py` is the reference implementation.
   For a periodic bulletin start with the generic builder: `class XBuilder(BulletinBuilder):
   code = "x"` gives a working database at once (as for `sv`); for a bulletin whose file names
   carry no section codes, or that is published as bilingual Armenian-English workbooks, subclass
   `SimpleBulletinBuilder` instead (as for `ind_nace2`, `fsp`, `population`; the shared notes are
   `series/bulletin.notes.<lang>.md`). Write a specific builder only when the domain semantics
   (classifications, measures) should be modelled explicitly.
3. Register the builder in `_builders()` (`series/build.py`), set `series_db = true` in
   `series/series.toml`, put crosswalks and `notes.<lang>.md` into `series/<code>/`.
4. Run `armstat series <code>` and `armstat docs`; check `v_revisions` and consistency
   identities of the domain (e.g. sums of components, index chains). For bulletin databases
   `uv run python scripts/series_metrics.py <code>` reports the number of tables and series,
   long series, the month-sum check and the share of conflicting releases — compare it before
   and after changing the matching rules.
- Run `make test lint` before committing.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `Connection reset by peer`, `read timed out` | armstat.am is overloaded; the client retries. Lower `--workers`, raise `--interval`. |
| `truncated: got N of M bytes` | the server dropped the transfer; the next attempt resumes from the partial `.part` file. |
| `no extractor for rar` | install 7-Zip (`brew install sevenzip` / `apt install 7zip`). |
| `conversion to docx failed` | install LibreOffice; check that `soffice --headless` works. |
| extraction worker crashed | re-run `armstat extract` (finished files are skipped); try `--workers 1` to isolate the file. |
