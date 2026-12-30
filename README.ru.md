# База данных публикаций Армстата

[English](README.md) · **Русский** · [Հայերեն](README.hy.md)

Сборщик и база данных [DuckDB](https://duckdb.org) официальных публикаций (бюллетеней,
докладов, ежегодников и других документов) **Статистического комитета Республики
Армения**, размещённых на <https://armstat.am/ru/?nid=82> на армянском, русском и английском
языках в форматах PDF, MS Word и MS Excel, а также итогов переписей населения по марзам и Еревану
(2001, 2011, 2022) из раздела переписей сайта.

Публикации Армстата — это регулярные **серии отчётов** (ежемесячный бюллетень о
социально-экономическом положении, индекс потребительских цен, промышленность, население,
ежегодные сборники и др.). Поэтому репозиторий создаёт:

- **`data/registry.duckdb` — реестр**: 41 серия отчётов, ≈2 240 публикаций с 1997 года (названия
  на трёх языках, отчётные периоды, типы, темы), все файлы (≈77 000 файлов с содержимым после
  распаковки архивов), все извлечённые таблицы с метаданными и шаблоном («одна и та же таблица» в
  разных выпусках серии) и метаданные опубликованных показателей. Без содержимого таблиц.
- **`data/series/<code>.duckdb` — отдельная база на каждую серию** с длинными временными рядами
  (показатель × измерения × период → значение), всеми версиями значений (пересмотрами) и
  ячейкой-источником каждого значения. Построены: индекс потребительских цен (`cpi`, месячные
  ряды с января 2009 года по ≈350 товарным группам COICOP и наблюдаемым городам) и ежемесячный
  бюллетень «Социально-экономическое положение» (`sv`, все разделы, 2000–2026,
  универсальный сборщик бюллетеней); тем же сборщиком построены ещё 11 бюллетеней: промышленность
  (`ind_commodities`, `ind_nace2`, `ind_nace2_marz`, `ind_nace5`, `ind_size`), строительство,
  население, продовольственная безопасность и бедность (`fsp`) и сельское хозяйство
  (`agri_realization`, `crop_harvest`, `agri_machinery`); три базы по видам экономической деятельности
  (секции ВЭД, ред. 2): структурная статистика предприятий (`sbs`, 2023–2025), малое и среднее
  предпринимательство (`sme`, 2017–2025: число, размер, оборот, создание и закрытие предприятий, налоги) и
  рынок труда (`labour_market`, занятые по обследованию рабочей силы за 2012–2025, часы, расходы на труд,
  занятые в туризме); хозяйства сельскохозяйственной переписи 2024 года с несельскохозяйственной деятельностью, в том
  числе агротуризмом, по общинам (`agri_census_2024`) — см. [series.md](docs/ru/series.md).

Конвейер собирает каталог и все файлы, распаковывает архивы, извлекает текст и таблицы из PDF,
Word (`.doc`/`.docx`) и Excel (`.xls`/`.xlsx`), исправляя устаревшие армянские (ArmSCII-8) и
кириллические кодировки, строит реестр, а затем базы серий.

## Скачать данные

Собранные базы приложены к [релизам](https://github.com/opendataam/arm-statistics/releases/latest) репозитория (в git они не помещаются):

- `registry.duckdb.zst`, по одному `<code>.duckdb.zst` на каждую базу серии (`sv.duckdb.zst`,
  `cpi.duckdb.zst`, `fsp.duckdb.zst`, … — всего 20, см. [series.md](docs/ru/series.md)) и
  `territories.duckdb.zst` (единый код территории во всех сериях) — базы DuckDB, сжатые
  [zstd](https://facebook.github.io/zstd/): `zstd -d sv.duckdb.zst`, затем `duckdb sv.duckdb`;
- `<база>__<таблица>.parquet` — каждая таблица и представление в Parquet, напр.
  `sv__v_series.parquet` (последние значения с названиями измерений на армянском, русском и
  английском) или `registry__publications.parquet`;
- `SHA256SUMS` — контрольные суммы.

Коды территорий совпадают с [arm-territories](https://github.com/opendataam/arm-territories) — общим справочником районов Еревана, общин и городов для всех репозиториев Open Data Armenia; там же изменения состава общин с датами и связи с кодами других источников.

Файлы Parquet можно читать по ссылке, не скачивая:

```sql
SELECT period_start, value FROM 'https://github.com/opendataam/arm-statistics/releases/latest/download/cpi__v_series.parquet'
WHERE indicator_code = 'cpi_yoy' AND product = '00' AND city IS NULL ORDER BY 1;
```

## Быстрый старт

```bash
uv sync --extra dev                 # установка (Python ≥ 3.11, uv; рекомендуются 7-Zip и LibreOffice)
make all                            # catalog → download → unpack → extract → build → series → docs
duckdb data/series/cpi.duckdb       # работа с базой серии
duckdb data/territories.duckdb      # один код территории во всех сериях: SELECT * FROM v_population
```

```sql
-- инфляция, декабрь к декабрю
SELECT year(period_start) AS year, value FROM v_series
WHERE indicator_code = 'cpi_yoy' AND product = '00' AND city IS NULL AND month(period_start) = 12;
```

Полная загрузка занимает несколько часов: armstat.am работает медленно. Все этапы
возобновляемы и инкрементальны — повторный `make all` продолжит работу или добавит новые
публикации.

## Документация

| | English | Русский | Հայերեն |
|---|---|---|---|
| Исходные данные | [data.md](docs/en/data.md) | [data.md](docs/ru/data.md) | [data.md](docs/hy/data.md) |
| Структура базы | [database.md](docs/en/database.md) | [database.md](docs/ru/database.md) | [database.md](docs/hy/database.md) |
| Серии отчётов (генерируется) | [series.md](docs/en/series.md) | [series.md](docs/ru/series.md) | [series.md](docs/hy/series.md) |
| Словарь данных (генерируется) | [dictionary.md](docs/en/dictionary.md) | [dictionary.md](docs/ru/dictionary.md) | [dictionary.md](docs/hy/dictionary.md) |
| Статистика (генерируется) | [statistics.md](docs/en/statistics.md) | [statistics.md](docs/ru/statistics.md) | [statistics.md](docs/hy/statistics.md) |
| Конвейер и сопровождение | [pipeline.md](docs/en/pipeline.md) | [pipeline.md](docs/ru/pipeline.md) | [pipeline.md](docs/hy/pipeline.md) |

## Структура репозитория

```
src/armstat/     пакет Python (обход сайта, загрузка, извлечение, реестр, сборщики серий)
series/          серии отчётов: series.toml (правила) и спецификации, примечания, README серий
sql/             registry_schema.sql, registry_views.sql, series_schema.sql, dictionary.json (EN/RU/HY)
docs/            документация на en/ru/hy
tests/           модульные тесты и HTML-образцы
scripts/         вспомогательные скрипты (экспорт в Parquet)
data/catalog/    метаданные публикаций в JSON Lines (в git)
data/…           исходные файлы, staging, реестр и базы серий (не в git)
```

## Кратко о базах

| База | Основные таблицы / представления |
|---|---|
| `registry.duckdb` | `series`, `publications`, `publication_items`, `resources`, `files`, `documents`, `data_tables`, `table_templates`, `indicators`; `v_series_coverage`, `v_tables` |
| `series/<code>.duckdb` | `indicators`, `dimensions`, `dimension_values`, `timeseries`, `observations`, `releases`; **`v_series`**, `v_revisions` |

Подробности и примеры запросов — в [docs/ru/database.md](docs/ru/database.md), база ИПЦ —
[series/cpi/README.ru.md](series/cpi/README.ru.md).

## Источник и лицензия

Данные: © Статистический комитет Республики Армения, <https://armstat.am>. При повторном
использовании указывайте источник. Код: MIT.
