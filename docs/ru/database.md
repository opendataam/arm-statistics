# Структура баз данных

Публикации Армстата — это регулярные **серии отчётов**: один и тот же бюллетень выходит
ежемесячно, ежеквартально или ежегодно с одними и теми же таблицами. Поэтому данные
организованы на двух уровнях:

| База | Содержимое | Строится командой |
|---|---|---|
| `data/registry.duckdb` | **реестр**: серии, публикации, файлы, таблицы (только метаданные), шаблоны таблиц, метаданные показателей | `armstat build` |
| `data/series/<code>.duckdb` | **отдельная база на каждую серию**: длинные временные ряды (показатель × измерения × период → значение) с источником каждого значения | `armstat series <code>` |

Сырые результаты извлечения (тексты страниц, сетки таблиц, эвристическая нормализация ячеек)
остаются в `data/staging/*.parquet`: это входные данные для сборщиков серий, а не продукт.

Описания столбцов: [dictionary.md](dictionary.md). Список серий и их покрытие:
[series.md](series.md). Число строк: [statistics.md](statistics.md).

## Реестр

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

| Слой | Таблицы | Гранулярность |
|---|---|---|
| Каталог | `series`, `publication_types`, `themes`, `publications`, `publication_themes`, `publication_items`, `resources` | серия / публикация / раздел / ссылка |
| Файлы | `downloads`, `files` | URL / файл с содержимым (после распаковки архивов) |
| Таблицы | `documents`, `data_tables`, `table_templates` | файл / таблица / шаблон |
| Показатели | `indicators` | показатель базы серии |

Основные идеи:

- **Серии.** Каждая публикация относится к серии по правилам из
  [`series/series.toml`](../../series/series.toml) (регулярные выражения по английскому
  названию); отчётный период разбирается из названия (`period_type`, `period_start`,
  `period_end`). Около 40 серий покрывают 97% публикаций, остальное — разовые отчёты (`other`).
- **Тома переписей.** Итоги переписей по марзам и Еревану (2001, 2011, 2022) опубликованы вне
  каталога, в разделе переписей сайта. Каждый том — публикация серии `population_census_marz` с
  `pub_id` = 1 000 000 + nid её страницы, строкой содержания на каждую ссылку на файл
  (`section_code` = номер таблицы, напр. `5.1`) и без `year` ([data.md](data.md#раздел-переписей)).
- **Адресация по содержимому.** Документы и таблицы привязаны к SHA-256 файла, поэтому один и
  тот же файл, на который есть несколько ссылок, хранится один раз.
- **Основные таблицы.** Большинство выпусков публикуется в Excel, Word и PDF с одинаковыми
  таблицами. `data_tables.is_primary` отмечает таблицы из лучшего доступного формата публикации
  (Excel > Word > PDF). Формат учитывается, только если в его таблицах не меньше трети чисел самого
  полного формата выпуска: у некоторых выпусков рядом с полным PDF есть Word-файлы только с обложкой
  и контактами (таблицы вставлены объектами) или Excel-файл одного раздела.
- **Шаблоны таблиц.** `table_templates` объединяет «одну и ту же таблицу» в разных выпусках
  серии: ключ — серия, письменность документа, код раздела из имени файла
  (`sv_09_26a_121.xlsx` → `121`), имя листа и заголовок без периодов и чисел. С этого
  начинается написание сборщика серии.
- **Без содержимого ячеек.** Реестр описывает таблицы (`title`, `unit`, `header_text`,
  `row_labels`), но не хранит их значения.

Представления: `v_publication_files` (все файлы всех публикаций), `v_tables` (таблицы с серией,
публикацией и шаблоном), `v_series_coverage` (серия × год), `v_archive_members` (файлы из
архивов, сопоставленные с разделами публикаций), `v_indicators`.

## Базы серий

Все базы серий имеют одну схему ([`sql/series_schema.sql`](../../sql/series_schema.sql)):

```mermaid
erDiagram
    indicators ||--o{ timeseries : indicator_code
    timeseries ||--o{ observations : ts_id
    releases ||--o{ observations : pub_id
    dimensions ||--o{ dimension_values : dimension_code
```

| Таблица | Содержимое |
|---|---|
| `indicators` | что измеряется: название (hy/ru/en), единица, вид значения, периодичность, измерения |
| `dimensions`, `dimension_values` | классификации (напр. товарные группы COICOP, города) с названиями на трёх языках |
| `timeseries` | одна строка на показатель × сочетание значений измерений; первый/последний период |
| `observations` | значения: период, значение, выпуск (`pub_id`), ячейка-источник (файл, лист, строка, столбец) |
| `releases` | выпуски серии, использованные как источники |

Сборщики бывают двух видов: **специализированный** знает смысл своих таблиц (сборщик ИПЦ
сопоставляет строки с кодами COICOP, а столбцы — с чётко определёнными мерами);
**универсальный сборщик бюллетеней** подходит для любого периодического бюллетеня и сохраняет
собственную структуру бюллетеня в виде измерений (см.
[series/sv/README.ru.md](../../series/sv/README.ru.md)).

Каждый период обычно публикуется в нескольких выпусках (месячные бюллетени повторяют данные с
начала года, более поздние выпуски уточняют ранние значения). Хранятся все версии;
`observations.is_latest` отмечает значение самого свежего выпуска. Представления:

- `v_series` — последние значения со столбцом и названиями для каждого измерения
  (`<измерение>_name_hy`, `_name_ru`, `_name_en`): **основная точка входа**;
- `v_revisions` — периоды, значение которых различается в разных выпусках.

### Пример: индекс потребительских цен

```sql
-- data/series/cpi.duckdb: инфляция (декабрь к декабрю) с 2009 года
SELECT year(period_start) AS year, value
FROM v_series
WHERE indicator_code = 'cpi_yoy' AND product = '00' AND city IS NULL AND month(period_start) = 12
ORDER BY 1;

-- цены на продукты питания в Ереване, изменение к тому же месяцу прошлого года
SELECT period_start, value
FROM v_series
WHERE indicator_code = 'cpi_yoy' AND product = '01' AND city = 'yerevan'
ORDER BY 1;

-- товарные группы с названиями на английском и армянском
SELECT value_code, name_en, name_hy, level FROM dimension_values
WHERE dimension_code = 'product' AND value_code LIKE '01.1%' ORDER BY 1;
```

### Пример: социально-экономическое положение (универсальный бюллетень)

База `sv` строится универсальным сборщиком бюллетеней: измерения `section`, `table` (одна и та
же таблица в разных выпусках), `item` (строка), `variable` (столбец без периодов), `unit`;
показатели `value`, `pct_yoy`, `pct_prev`, `pct_dec`, `pct_ref`, `share`, `abs_yoy`, `abs_ref`; `period_type`
различает месяцы, значения с начала года, кварталы и годы.

```sql
-- data/series/sv.duckdb: длинные ряды (5+ лет значений)
SELECT ts_id, indicator_code, dim_key, n_periods, first_period, last_period
FROM timeseries WHERE n_periods >= 60 ORDER BY n_periods DESC LIMIT 20;

-- месячный оборот розничной торговли по типам торговых объектов, млн драмов
SELECT period_start, item_name_hy, item_name_ru, value
FROM v_series
WHERE section = '126' AND indicator_code = 'value' AND period_type = 'month' AND unit = 'mln_amd'
  AND lower(table_name_hy) LIKE '%մանրածախ առևտրի շրջանառությունն ըստ առևտրի օբյեկտների%'
ORDER BY period_start, item_name_hy;
```

### Пример: реестр

```sql
-- data/registry.duckdb: у каких серий есть файлы Excel и с какого года
SELECT series_code, min(year), count(*) FROM publications
WHERE 'excel' = ANY(file_formats) GROUP BY 1 ORDER BY 3 DESC;

-- самые устойчивые таблицы ежемесячного бюллетеня «Социально-экономическое положение»
SELECT template_id, section_key, n_publications, first_period, last_period, example_title
FROM table_templates WHERE series_code = 'sv' ORDER BY n_publications DESC LIMIT 20;

-- показатели, доступные в базах серий
SELECT * FROM v_indicators;

-- описания хранятся в самой базе
SELECT table_name, column_name, comment FROM duckdb_columns() WHERE table_name = 'data_tables';
```

## Экспорт

`make export` выгружает все таблицы и представления реестра и каждой базы серии в Parquet
(`data/export/registry/*.parquet`, `data/export/series/<code>/*.parquet`); `v_series.parquet` —
плоская таблица для инструментов, не читающих типы DuckDB вроде MAP. Опубликованные сборки
приложены к [релизам](https://github.com/opendataam/arm-statistics/releases) репозитория.
