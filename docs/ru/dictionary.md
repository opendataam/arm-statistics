# Словарь данных

_Сгенерировано командой `armstat docs` из `sql/dictionary.json`, файлов схем и баз данных. Не редактируйте вручную._

## База-реестр `data/registry.duckdb`

### Таблицы

- [`publication_types`](#registry-publication_types)
- [`themes`](#registry-themes)
- [`series`](#registry-series)
- [`publications`](#registry-publications)
- [`publication_themes`](#registry-publication_themes)
- [`publication_items`](#registry-publication_items)
- [`resources`](#registry-resources)
- [`downloads`](#registry-downloads)
- [`files`](#registry-files)
- [`documents`](#registry-documents)
- [`data_tables`](#registry-data_tables)
- [`table_templates`](#registry-table_templates)
- [`indicators`](#registry-indicators)
- [`build_info`](#registry-build_info)

### Представления

- `v_publication_files` — Все файлы всех публикаций с подписью раздела, статусом загрузки и извлечения.
- `v_archive_members` — Файлы из архивов Word/Excel, сопоставленные с разделом публикации, PDF которого имеет то же базовое имя.
- `v_tables` — Таблицы с публикацией, серией и шаблоном.
- `v_series_coverage` — Покрытие серий по годам: публикации, доступные форматы, извлечённые таблицы.
- `v_indicators` — Показатели баз серий с названиями серий.

<a id="registry-publication_types"></a>

### registry.publication_types

Типы публикаций по классификации armstat.am (статистический сборник, справочник, доклад, ежемесячный информационный доклад).

| Столбец | Тип | Описание |
|---|---|---|
| `type_id` | INTEGER | Идентификатор типа (параметр ptid на сайте). |
| `name_hy` | VARCHAR | Название типа на армянском. |
| `name_ru` | VARCHAR | Название типа на русском. |
| `name_en` | VARCHAR | Название типа на английском. |

<a id="registry-themes"></a>

### registry.themes

Статистические темы, по которым классифицируются публикации (сельское хозяйство, цены, демография, ...).

| Столбец | Тип | Описание |
|---|---|---|
| `theme_code` | VARCHAR | Код темы (параметр pthid на сайте), напр. 'agr', 'pri'. |
| `name_hy` | VARCHAR | Название темы на армянском. |
| `name_ru` | VARCHAR | Название темы на русском. |
| `name_en` | VARCHAR | Название темы на английском. |

<a id="registry-series"></a>

### registry.series

Серии отчётов: регулярные публикации (один и тот же отчёт, выходящий ежемесячно, ежеквартально или ежегодно). Определены в series/series.toml.

| Столбец | Тип | Описание |
|---|---|---|
| `series_code` | VARCHAR | Код серии; 'other' — разовые публикации. |
| `name_hy` | VARCHAR | Название серии на армянском. |
| `name_ru` | VARCHAR | Название серии на русском. |
| `name_en` | VARCHAR | Название серии на английском. |
| `frequency` | VARCHAR | Периодичность выпуска: monthly, quarterly, semiannual, annual, irregular. |
| `kind` | VARCHAR | bulletin (бюллетень), handbook (сборник), census, survey, catalogue или other. |
| `title_regex` | VARCHAR | Правило отнесения публикаций к серии (регулярное выражение по английскому названию в нижнем регистре). |
| `series_db` | BOOLEAN | True, если строится отдельная база временных рядов data/series/<code>.duckdb. |
| `note` | VARCHAR | Примечания. |

<a id="registry-publications"></a>

### registry.publications

Официальные публикации (бюллетени, доклады, ежегодники и др.) из раздела «Публикации по годам» сайта armstat.am и тома итогов переписей населения из раздела переписей сайта. Одна строка на публикацию.

| Столбец | Тип | Описание |
|---|---|---|
| `pub_id` | INTEGER | Идентификатор публикации на armstat.am (параметр id); для томов переписей — 1 000 000 + nid страницы раздела переписей (1000533 = ?nid=533). Первичный ключ. |
| `series_code` | VARCHAR | Серия отчётов, см. series. |
| `year` | SMALLINT | Год, под которым публикация размещена на сайте (год выпуска); NULL для томов переписей (на сайте не указан). |
| `published_date` | DATE | Дата публикации на сайте; NULL для томов переписей. |
| `period_type` | VARCHAR | Тип отчётного периода из названия: month, ytd (с января по месяц), quarter, half, year, years, date. |
| `period_start` | DATE | Начало отчётного периода. |
| `period_end` | DATE | Конец отчётного периода (для 'date' — дата, на которую даны данные). |
| `period_label` | VARCHAR | Читаемое обозначение периода, напр. 2026-01..2026-09, 2025, 2026-Q1. |
| `type_id` | INTEGER | Тип публикации, см. publication_types. |
| `title_hy` | VARCHAR | Название на армянском. |
| `title_ru` | VARCHAR | Название на русском. |
| `title_en` | VARCHAR | Название на английском. |
| `url_hy` | VARCHAR | URL страницы публикации, армянская версия сайта (тома переписей: страница раздела переписей). |
| `url_ru` | VARCHAR | URL страницы публикации, русская версия сайта (тома переписей: страница раздела переписей). |
| `url_en` | VARCHAR | URL страницы публикации, английская версия сайта (тома переписей: страница раздела переписей). |
| `in_year_listing` | BOOLEAN | True, если публикация есть в списке по годам (false — найдена только в списках по типам/темам или это том переписи). |
| `n_items` | INTEGER | Число строк (разделов) в таблице содержания публикации. |
| `n_resources` | INTEGER | Число ссылок на файлы у публикации. |
| `file_languages` | VARCHAR[] | Языки (hy/ru/en), на которых предоставлены файлы. |
| `file_formats` | VARCHAR[] | Форматы файлов по значкам на сайте (pdf, word, excel); для томов переписей — по расширению файла (pdf, archive). |

<a id="registry-publication_themes"></a>

### registry.publication_themes

Связь «многие ко многим» между публикациями и темами.

| Столбец | Тип | Описание |
|---|---|---|
| `pub_id` | INTEGER | Публикация, см. publications. |
| `theme_code` | VARCHAR | Тема, см. themes. |

<a id="registry-publication_items"></a>

### registry.publication_items

Строки таблицы содержания публикации (титульный лист, содержание, главы и разделы) с подписями на трёх языках; для томов переписей — одна строка на ссылку на файл страницы раздела переписей.

| Столбец | Тип | Описание |
|---|---|---|
| `pub_id` | INTEGER | Публикация, см. publications. |
| `item_no` | INTEGER | Номер строки в таблице содержания (с 1, в порядке сайта). |
| `label_hy` | VARCHAR | Подпись раздела из армянской версии сайта. |
| `label_ru` | VARCHAR | Подпись раздела из русской версии сайта; NULL, если сайт показывает армянский текст вместо перевода. |
| `label_en` | VARCHAR | Подпись раздела из английской версии сайта; NULL, если вместо перевода сайт показывает русский или армянский текст. |
| `section_code` | VARCHAR | Номер раздела, выделенный из подписи, напр. '1.2.1'; для томов переписей — номер таблицы или главы ('Աղյուսակ 5.2-1' -> '5.2-1'). |
| `depth` | INTEGER | Уровень вложенности по section_code (1 — глава). |

<a id="registry-resources"></a>

### registry.resources

Ссылки на файлы в таблицах содержания публикаций: одна строка на (публикация, раздел, языковая колонка, ссылка). Один URL может встречаться в нескольких строках.

| Столбец | Тип | Описание |
|---|---|---|
| `resource_id` | INTEGER | Суррогатный ключ. |
| `pub_id` | INTEGER | Публикация, см. publications. |
| `item_no` | INTEGER | Раздел, см. publication_items. |
| `link_no` | INTEGER | Порядок ссылки в строке раздела. |
| `lang` | VARCHAR | Языковая колонка ссылки: hy, en или ru (тома переписей: языковая версия страницы со ссылкой на файл). |
| `url` | VARCHAR | Абсолютный URL файла. |
| `file_name` | VARCHAR | Имя файла из URL. |
| `extension` | VARCHAR | Расширение файла из URL (в нижнем регистре). |
| `icon_format` | VARCHAR | Формат по значку на сайте: pdf, word, excel (архивы помечены по содержимому); на страницах переписей значков нет — по расширению файла (pdf, archive). |

<a id="registry-downloads"></a>

### registry.downloads

Журнал загрузки: одна строка на уникальный URL с результатом HTTP и контрольной суммой файла.

| Столбец | Тип | Описание |
|---|---|---|
| `url` | VARCHAR | URL файла. Первичный ключ. |
| `ok` | BOOLEAN | True, если файл загружен полностью. |
| `http_status` | INTEGER | Код ответа HTTP. |
| `size` | BIGINT | Размер файла в байтах. |
| `sha256` | VARCHAR | Контрольная сумма SHA-256 загруженного файла. |
| `detected_type` | VARCHAR | Формат, определённый по содержимому файла (pdf, 7z, zip, rar, doc, docx, xls, xlsx, html, ...). |
| `content_type` | VARCHAR | Заголовок Content-Type от сервера. |
| `content_length` | BIGINT | Content-Length, объявленный сервером. |
| `last_modified` | VARCHAR | Заголовок Last-Modified (для инкрементальных обновлений). |
| `etag` | VARCHAR | Заголовок ETag. |
| `fetched_at` | TIMESTAMP | Время загрузки (UTC). |
| `local_path` | VARCHAR | Путь к сохранённому файлу относительно каталога данных. |
| `error` | VARCHAR | Сообщение об ошибке для неудачных загрузок. |

<a id="registry-files"></a>

### registry.files

Файлы с содержимым: загруженные файлы, не являющиеся архивами, и все файлы, распакованные из архивов 7z/zip/rar (включая вложенные архивы).

| Столбец | Тип | Описание |
|---|---|---|
| `file_id` | INTEGER | Суррогатный ключ. |
| `url` | VARCHAR | URL загруженного файла (архива или самого файла). |
| `member_path` | VARCHAR | Путь внутри архива ('' для файлов, загруженных напрямую; '!' разделяет вложенные архивы). |
| `file_name` | VARCHAR | Имя файла. |
| `format` | VARCHAR | Формат по содержимому: pdf, doc, docx, xls, xlsx, rtf, ... |
| `size` | BIGINT | Размер в байтах. |
| `sha256` | VARCHAR | SHA-256 содержимого файла; связь с documents/pages/data_tables. |
| `local_path` | VARCHAR | Путь относительно каталога данных. |

<a id="registry-documents"></a>

### registry.documents

Результат извлечения для каждого уникального файла (ключ — SHA-256).

| Столбец | Тип | Описание |
|---|---|---|
| `sha256` | VARCHAR | Хеш содержимого. Первичный ключ. |
| `run_id` | VARCHAR | Запуск извлечения в data/staging, создавший страницы и таблицы документа. |
| `format` | VARCHAR | Формат обработанного файла (старые doc/rtf сначала конвертируются в docx). |
| `extractor` | VARCHAR | Использованная библиотека: pymupdf, openpyxl, xlrd, python-docx. |
| `extractor_version` | VARCHAR | Версия кода извлечения. |
| `status` | VARCHAR | ok или error. |
| `error` | VARCHAR | Сообщение об ошибке, если извлечение не удалось. |
| `n_pages` | INTEGER | Число страниц PDF. |
| `n_sheets` | INTEGER | Число листов электронной таблицы. |
| `n_tables` | INTEGER | Число извлечённых таблиц (листы, таблицы Word, таблицы PDF с линиями). |
| `n_chars` | BIGINT | Общее число символов извлечённого текста. |
| `text_fixes` | INTEGER | Число фрагментов текста, восстановленных из устаревших кодировок (ArmSCII-8, cp1251). |
| `scanned_pages` | INTEGER | Страницы PDF без текстового слоя (только изображения; OCR не выполнялся). |
| `text_script` | VARCHAR | Преобладающая письменность текста: hy (армянская), ru (кириллица), en (латиница), mixed или none. |
| `meta` | JSON | Дополнительные метаданные (PDF producer, шрифты и т.п.), JSON. |
| `extracted_at` | TIMESTAMP | Время извлечения (UTC). |

<a id="registry-data_tables"></a>

### registry.data_tables

Таблицы, найденные в документах (листы электронных таблиц, таблицы Word, PDF-таблицы с линиями): только метаданные. Содержимое ячеек хранится в data/staging, числа публикуются в базах серий.

| Столбец | Тип | Описание |
|---|---|---|
| `table_id` | BIGINT | Суррогатный ключ. |
| `sha256` | VARCHAR | Файл, см. documents. |
| `table_no` | INTEGER | Номер таблицы в файле (с 1). |
| `pub_id` | INTEGER | Публикация, к которой относится файл (если файл связан с несколькими: та, чей месяц указан в имени файла, иначе самая ранняя). |
| `series_code` | VARCHAR | Серия отчётов публикации. |
| `template_id` | VARCHAR | Шаблон таблицы: одна и та же таблица в разных выпусках серии, см. table_templates. |
| `is_primary` | BOOLEAN | True, если таблица взята из лучшего доступного формата публикации для данной письменности (Excel > Word > PDF) среди форматов, где не меньше трети чисел самого полного; то же содержимое в других форматах помечено false. |
| `source` | VARCHAR | sheet, docx или pdf. |
| `sheet_name` | VARCHAR | Имя листа. |
| `page_no` | INTEGER | Страница PDF, на которой находится таблица. |
| `hidden` | BOOLEAN | Лист скрыт в книге. |
| `n_rows` | INTEGER | Число строк. |
| `n_cols` | INTEGER | Число столбцов. |
| `n_cells` | INTEGER | Число непустых ячеек. |
| `title` | VARCHAR | Определённый заголовок таблицы. |
| `caption` | VARCHAR | Текст непосредственно перед таблицей (Word/PDF). |
| `unit` | VARCHAR | Определённая единица измерения (напр. 'млн драмов', '%'). |
| `header_text` | VARCHAR | Тексты строк шапки (заголовки столбцов) через ' \| '. |
| `row_labels` | VARCHAR | Подписи строк боковика в порядке таблицы через ' \| ' (до 2000 символов). |
| `n_numbers` | INTEGER | Число числовых ячеек. |
| `quality` | VARCHAR | Качество нормализации: good (найдены шапка и боковик), partial, none (нет числовых данных), skipped (слишком большая сетка). |

<a id="registry-table_templates"></a>

### registry.table_templates

Шаблоны таблиц: одна и та же таблица в разных выпусках серии (ключ: серия, письменность документа, код раздела из имени файла, имя листа, заголовок без периодов и чисел).

| Столбец | Тип | Описание |
|---|---|---|
| `template_id` | VARCHAR | Идентификатор шаблона (хеш ключа). |
| `series_code` | VARCHAR | Серия отчётов. |
| `script` | VARCHAR | Письменность документов: hy, ru, en, mixed. |
| `section_key` | VARCHAR | Код раздела из имени файла (sv_09_26a_121.xlsx -> 121). |
| `sheet_key` | VARCHAR | Нормализованное имя листа, если оно значимо (напр. 'table 3'). |
| `title_norm` | VARCHAR | Заголовок таблицы без периодов, чисел и знаков препинания. |
| `example_title` | VARCHAR | Заголовок самой свежей таблицы шаблона. |
| `unit` | VARCHAR | Наиболее частая единица измерения. |
| `n_tables` | INTEGER | Число таблиц. |
| `n_primary_tables` | INTEGER | Число основных таблиц (см. data_tables.is_primary). |
| `n_publications` | INTEGER | Число публикаций (выпусков) с этой таблицей. |
| `first_period` | DATE | Конец отчётного периода первого выпуска. |
| `last_period` | DATE | Конец отчётного периода последнего выпуска. |

<a id="registry-indicators"></a>

### registry.indicators

Показатели, опубликованные в базах серий (метаданные и покрытие), скопированы из data/series/*.duckdb.

| Столбец | Тип | Описание |
|---|---|---|
| `series_code` | VARCHAR | Серия отчётов (база data/series/<series_code>.duckdb). |
| `indicator_code` | VARCHAR | Код показателя в базе серии. |
| `name_hy` | VARCHAR | Название показателя на армянском. |
| `name_ru` | VARCHAR | Название показателя на русском. |
| `name_en` | VARCHAR | Название показателя на английском. |
| `unit` | VARCHAR | Единица измерения. |
| `frequency` | VARCHAR | Периодичность временных рядов. |
| `dimensions` | VARCHAR[] | Измерения показателя (напр. product, city). |
| `n_series` | INTEGER | Число временных рядов (сочетаний значений измерений). |
| `n_observations` | BIGINT | Число значений (последняя версия каждого периода). |
| `first_period` | DATE | Начало первого периода. |
| `last_period` | DATE | Конец последнего периода. |

<a id="registry-build_info"></a>

### registry.build_info

Метаданные сборки: время сборки, версии кода, число строк.

| Столбец | Тип | Описание |
|---|---|---|
| `key` | VARCHAR | Имя свойства. |
| `value` | VARCHAR | Значение свойства. |

## Базы серий `data/series/<code>.duckdb`

### Таблицы

- [`releases`](#series-releases)
- [`indicators`](#series-indicators)
- [`dimensions`](#series-dimensions)
- [`dimension_values`](#series-dimension_values)
- [`timeseries`](#series-timeseries)
- [`observations`](#series-observations)
- [`indicator_summary`](#series-indicator_summary)
- [`build_info`](#series-build_info)

### Представления

- `v_series` — Последние значения всех рядов с названиями измерений — основная точка входа.
- `v_revisions` — Периоды, значение которых различается в разных выпусках (пересмотры).

<a id="series-releases"></a>

### series.releases

Выпуски (публикации) серии, использованные как источники. Каждое значение ссылается на выпуск, из которого взято.

| Столбец | Тип | Описание |
|---|---|---|
| `pub_id` | INTEGER | Идентификатор публикации на armstat.am (см. registry.publications). |
| `published_date` | DATE | Дата выпуска. |
| `period_label` | VARCHAR | Отчётный период выпуска. |
| `period_start` | DATE | Начало отчётного периода. |
| `period_end` | DATE | Конец отчётного периода. |
| `title_hy` | VARCHAR | Название на армянском. |
| `title_en` | VARCHAR | Название на английском. |
| `url` | VARCHAR | Страница публикации. |

<a id="series-indicators"></a>

### series.indicators

Показатели серии (что и как измеряется).

| Столбец | Тип | Описание |
|---|---|---|
| `indicator_code` | VARCHAR | Код показателя. |
| `name_hy` | VARCHAR | Название на армянском. |
| `name_ru` | VARCHAR | Название на русском. |
| `name_en` | VARCHAR | Название на английском. |
| `unit` | VARCHAR | Единица измерения (percent, index, ...). |
| `measure` | VARCHAR | Вид значения: уровень, индекс, процентное изменение к базисному периоду. |
| `frequency` | VARCHAR | Периодичность: monthly, quarterly, annual. |
| `dimensions` | VARCHAR[] | Измерения, используемые показателем. |
| `description_en` | VARCHAR | Определение (на английском). |

<a id="series-dimensions"></a>

### series.dimensions

Измерения (классификации) серии, напр. product (COICOP), city.

| Столбец | Тип | Описание |
|---|---|---|
| `dimension_code` | VARCHAR | Код измерения. |
| `name_hy` | VARCHAR | Название на армянском. |
| `name_ru` | VARCHAR | Название на русском. |
| `name_en` | VARCHAR | Название на английском. |

<a id="series-dimension_values"></a>

### series.dimension_values

Значения измерений (элементы классификаций) с названиями на трёх языках.

| Столбец | Тип | Описание |
|---|---|---|
| `dimension_code` | VARCHAR | Измерение. |
| `value_code` | VARCHAR | Код значения (напр. код COICOP '01.1'). |
| `name_hy` | VARCHAR | Название на армянском. |
| `name_ru` | VARCHAR | Название на русском. |
| `name_en` | VARCHAR | Название на английском. |
| `parent_code` | VARCHAR | Родительское значение в иерархии. |
| `level` | INTEGER | Уровень иерархии (1 — верхний). |
| `note` | VARCHAR | Примечания (напр. как получен код). |

<a id="series-timeseries"></a>

### series.timeseries

Временные ряды: показатель для одного сочетания значений измерений.

| Столбец | Тип | Описание |
|---|---|---|
| `ts_id` | INTEGER | Идентификатор ряда. |
| `indicator_code` | VARCHAR | Показатель, см. indicators. |
| `dim_key` | VARCHAR | Значения измерений текстом, напр. 'city=yerevan;product=01'. |
| `dims` | MAP(VARCHAR, VARCHAR) | Значения измерений как MAP (dims['product']). |
| `frequency` | VARCHAR | Периодичность. |
| `first_period` | DATE | Начало первого периода. |
| `last_period` | DATE | Конец последнего периода. |
| `n_periods` | INTEGER | Число периодов со значениями. |
| `n_releases` | INTEGER | Число выпусков, из которых взяты значения. |

<a id="series-observations"></a>

### series.observations

Значения временных рядов: одна строка на (ряд, период, выпуск). Последний выпуск каждого периода помечен is_latest.

| Столбец | Тип | Описание |
|---|---|---|
| `ts_id` | INTEGER | Ряд, см. timeseries. |
| `period_type` | VARCHAR | month, quarter, year, ... |
| `period_start` | DATE | Начало периода. |
| `period_end` | DATE | Конец периода. |
| `value` | DOUBLE | Значение. |
| `pub_id` | INTEGER | Выпуск, из которого взято значение. |
| `published_date` | DATE | Дата этого выпуска. |
| `is_latest` | BOOLEAN | True для значения из самого свежего выпуска за период. |
| `source_sha256` | VARCHAR | Файл-источник (registry.files / registry.documents). |
| `source_table` | VARCHAR | Таблица-источник: имя листа («лист #n», если на листе несколько таблиц; номера строк и столбцов считаются внутри таблицы) или номер таблицы. |
| `source_row` | INTEGER | Строка ячейки в таблице-источнике (с 0). |
| `source_col` | INTEGER | Столбец ячейки в таблице-источнике (с 0). |
| `value_text` | VARCHAR | Значение в исходном написании. |

<a id="series-indicator_summary"></a>

### series.indicator_summary

Сводка по показателям, копируется в registry.indicators.

| Столбец | Тип | Описание |
|---|---|---|
| `series_code` | VARCHAR | Серия отчётов (база data/series/<series_code>.duckdb). |
| `indicator_code` | VARCHAR | Код показателя в базе серии. |
| `name_hy` | VARCHAR | Название показателя на армянском. |
| `name_ru` | VARCHAR | Название показателя на русском. |
| `name_en` | VARCHAR | Название показателя на английском. |
| `unit` | VARCHAR | Единица измерения. |
| `frequency` | VARCHAR | Периодичность временных рядов. |
| `dimensions` | VARCHAR[] | Измерения показателя (напр. product, city). |
| `n_series` | INTEGER | Число временных рядов (сочетаний значений измерений). |
| `n_observations` | BIGINT | Число значений (последняя версия каждого периода). |
| `first_period` | DATE | Начало первого периода. |
| `last_period` | DATE | Конец последнего периода. |

<a id="series-build_info"></a>

### series.build_info

Метаданные сборки: время сборки, версии кода, число строк.

| Столбец | Тип | Описание |
|---|---|---|
| `key` | VARCHAR | Имя свойства. |
| `value` | VARCHAR | Значение свойства. |

## Территориальный слой `data/territories.duckdb`

### Таблицы

- [`territory_types`](#territories-territory_types)
- [`territories`](#territories-territories)
- [`territory_names`](#territories-territory_names)
- [`territory_links`](#territories-territory_links)
- [`territory_values`](#territories-territory_values)
- [`build_info`](#territories-build_info)

### Представления

- `v_population` — Численность населения (человек) каждой территории по всем источникам - бюллетень населения, перепись 2022, марзы в цифрах - по виду (постоянное / наличное), полу, части и дате, с базой переписи (census_base) и числом значений последнего выпуска (n_values): один запрос по коду территории.
- `v_territory_coverage` — Территории с числом связанных значений и периодами по источникам.

<a id="territories-territory_types"></a>

### territories.territory_types

Типы территорий справочника.

| Столбец | Тип | Описание |
|---|---|---|
| `type` | VARCHAR | country \| capital \| marz \| yerevan_district \| city \| community \| region. |
| `name_en` | VARCHAR | Название типа на английском. |
| `name_hy` | VARCHAR | Название типа на армянском. |
| `name_ru` | VARCHAR | Название типа на русском. |

<a id="territories-territories"></a>

### territories.territories

Территориальный справочник (series/territories.toml): страна, Ереван и 10 марзов, 12 районов Еревана, 48 других городов, 37 районов до реформы и 70 укрупнённых общин.

| Столбец | Тип | Описание |
|---|---|---|
| `territory_code` | VARCHAR | Код: AM, AM-<марз> (ISO 3166-2:AM), <марз>.<тип>.<имя> (AM-AG.city.ashtarak, AM-AG.community.ashtarak, AM-AG.region.ashtarak, AM-ER.district.kentron). |
| `type` | VARCHAR | Тип территории (см. territory_types). |
| `parent_code` | VARCHAR | Родительская территория: марз (AM-ER для районов Еревана, AM для марзов). |
| `marz_code` | VARCHAR | Марз (или AM-ER), в котором находится территория. |
| `name_hy` | VARCHAR | Название на армянском (именительный падеж, без 'ք.', 'մարզ', 'համայնք'). |
| `name_ru` | VARCHAR | Название на русском. |
| `name_en` | VARCHAR | Название на английском. |
| `iso_code` | VARCHAR | Код ISO 3166-2 марза. |
| `is_marz_center` | BOOLEAN | Город - центр марза. |
| `region_code` | VARCHAR | Город: район (до реформы), к которому он относился. |
| `community_code` | VARCHAR | Город: укрупнённая община, в которую он входит (перепись 2022). |

<a id="territories-territory_names"></a>

### territories.territory_names

Все имена, сопоставляемые с территорией: названия, варианты написания, армянский родительный падеж.

| Столбец | Тип | Описание |
|---|---|---|
| `territory_code` | VARCHAR | Код территории. |
| `name` | VARCHAR | Имя в исходном написании. |
| `lang` | VARCHAR | Язык: hy, ru, en. |
| `name_key` | VARCHAR | Ключ сравнения (нижний регистр, без дефисов и точек). |
| `form` | VARCHAR | name \| alt (вариант) \| genitive (сгенерированный родительный падеж). |

<a id="territories-territory_links"></a>

### territories.territory_links

Значения измерений баз серий, связанные с территориями (строки, города, коды) или с частями территории (столбцы 'городское', 'сельское').

| Столбец | Тип | Описание |
|---|---|---|
| `series_code` | VARCHAR | База серии. |
| `dimension_code` | VARCHAR | Измерение: territory, city, item (территории); area, variable (части). |
| `value_code` | VARCHAR | Код значения в базе серии. |
| `label` | VARCHAR | Подпись в публикации. |
| `territory_code` | VARCHAR | Код территории (NULL для части). |
| `area` | VARCHAR | total \| urban \| rural для частей. |
| `method` | VARCHAR | Способ связи: code, slug, name_hy, name_en, name. |

<a id="territories-territory_values"></a>

### territories.territory_values

Последние значения всех связанных рядов: территория x часть x показатель x период.

| Столбец | Тип | Описание |
|---|---|---|
| `territory_code` | VARCHAR | Код территории. |
| `area` | VARCHAR | total \| urban \| rural; NULL, если у ряда нет части. |
| `series_code` | VARCHAR | База серии-источника. |
| `indicator_code` | VARCHAR | Показатель в базе-источнике. |
| `indicator_name` | VARCHAR | Название показателя (англ.). |
| `ts_id` | INTEGER | Идентификатор ряда в базе-источнике. |
| `dim_key` | VARCHAR | Ключ измерений ряда в базе-источнике. |
| `dims` | MAP(VARCHAR, VARCHAR) | Измерения ряда (map). |
| `unit` | VARCHAR | Измерение 'единица' ряда (общие бюллетени), иначе NULL: см. показатель. |
| `period_type` | VARCHAR | Тип периода: month, quarter, year, date, ... |
| `period_start` | DATE | Первый день периода. |
| `period_end` | DATE | Последний день периода (дата для запасов). |
| `value` | DOUBLE | Значение, как в базе-источнике. |
| `pub_id` | INTEGER | Публикация, из которой взято значение. |
| `published_date` | DATE | Дата публикации. |

<a id="territories-build_info"></a>

### territories.build_info

Метаданные сборки: время, число строк, значения по источникам.

| Столбец | Тип | Описание |
|---|---|---|
| `key` | VARCHAR | Ключ. |
| `value` | VARCHAR | Значение. |

