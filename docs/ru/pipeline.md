# Конвейер обработки и сопровождение

## Требования

- Python ≥ 3.11 и [uv](https://docs.astral.sh/uv/)
- [7-Zip](https://www.7-zip.org/) (`7zz` или `7z`) для архивов; без него читаются только `.zip` и
  большинство `.7z` (через `py7zr`), `.rar` — нет
- [LibreOffice](https://www.libreoffice.org/) (`soffice`) для конвертации старых `.doc`/`.rtf` в `.docx`
- ~40 ГБ свободного места (исходные файлы ~13 ГБ, распакованные архивы и сконвертированные документы ~16 ГБ, staging и база ~5 ГБ)

```bash
uv sync --extra dev        # или: make install
```

## Этапы

```
armstat catalog   →  data/raw/html/…, data/catalog/*.jsonl
armstat download  →  data/raw/files/…, data/catalog/downloads.jsonl
armstat unpack    →  data/work/unpacked/…, data/work/files.jsonl
armstat extract   →  data/work/converted/…, data/staging/<набор>/part-*.parquet
armstat build     →  data/registry.duckdb                (реестр серий, файлов, таблиц)
armstat series    →  data/series/<code>.duckdb           (отдельная база временных рядов на серию)
armstat docs      →  docs/<язык>/{dictionary,series,statistics}.md, series/<code>/README.<язык>.md
```

`make all` выполняет всё. Каждый этап **идемпотентен и инкрементален**:

| Этап | Инкрементальность | Полное обновление |
|---|---|---|
| catalog | списки и страницы итогов переписей всегда загружаются заново, страницы публикаций и томов переписей кэшируются | `--refresh` |
| download | загруженные URL пропускаются; частично загруженные файлы докачиваются (HTTP Range) | удалить `data/catalog/downloads.jsonl` |
| unpack | уже распакованные архивы (по SHA-256) пропускаются | удалить `data/work/unpacked` |
| extract | файлы, чей SHA-256 уже есть в staging, пропускаются | `--force` |
| build | всегда пересобирает реестр во временный файл и подменяет его | — |
| series | всегда пересобирает выбранные базы серий (по умолчанию все с `series_db = true`) | — |

Полезные параметры:

```bash
uv run armstat catalog --workers 4 --interval 0.2     # бережнее к серверу
uv run armstat download --formats excel,word          # сначала структурированные данные
uv run armstat download --retry-failed                # повторить и неудачные (404/HTML)
uv run armstat extract --only excel --workers 8
uv run armstat extract --limit 100                    # быстрая проверка
uv run armstat extract --retry-errors                 # повторить файлы с ошибками (напр. таймауты LibreOffice)
uv run armstat series cpi                             # пересобрать базу одной серии
```

Переменная `ARMSTAT_DATA_DIR=/путь/к/data` позволяет хранить данные вне репозитория.

## Структура каталогов

```
arm-statistics/
├── src/armstat/            пакет Python
│   ├── cli.py              точка входа командной строки (armstat …)
│   ├── config.py           URL, языки, раскладка данных
│   ├── http.py             «вежливый» HTTP-клиент: ограничение частоты, повторы, докачка
│   ├── catalog.py          обход и разбор HTML каталога публикаций и раздела переписей
│   ├── download.py         загрузчик файлов и манифест
│   ├── filetypes.py        определение формата по сигнатуре
│   ├── unpack.py           распаковка архивов, перечень файлов с содержимым
│   ├── extract/            извлечение содержимого
│   │   ├── pdf.py          PyMuPDF: текст страниц, таблицы с линиями
│   │   ├── excel.py        openpyxl (.xlsx) / xlrd (.xls)
│   │   ├── word.py         python-docx, конвертация .doc/.rtf через LibreOffice
│   │   ├── grid.py         модель таблицы + эвристическая нормализация в наблюдения
│   │   ├── textfix.py      исправление ArmSCII-8 / cp1251
│   │   ├── numbers.py      разбор чисел
│   │   └── run.py          оркестрация, staging в Parquet
│   ├── db/registry.py      сборка реестра (data/registry.duckdb)
│   ├── series/             серии отчётов
│   │   ├── registry.py     правила серий, шаблоны таблиц
│   │   ├── periods.py      отчётные периоды из названий, нормализация заголовков
│   │   ├── labels.py       месяцы, кварталы, годы, города в подписях строк и столбцов
│   │   ├── phrases.py      периоды в заголовках таблиц (hy/ru/en)
│   │   ├── build.py        каркас баз серий (схема, пересмотры, сводки)
│   │   ├── bulletin.py     универсальный сборщик периодических бюллетеней (используется для sv)
│   │   ├── matching.py     сопоставление одной и той же таблицы в разных выпусках (подписи, сшивка)
│   │   ├── subjects.py     полные заголовки и предмет таблиц зарплаты в sv
│   │   ├── activity.py     сборщики таблиц по видам экономической деятельности (sbs, sme, labour_market)
│   │   └── cpi.py          сборщик серии «Индекс потребительских цен»
│   └── docs.py             генерируемая документация
├── series/                 спецификации серий (данные, а не код)
│   ├── series.toml         список серий и правила отнесения публикаций
│   ├── corrections.toml    ошибочно опубликованные таблицы и верные из того же выпуска, неверные периоды в названиях выпусков и над столбцами, числа не под своими шапками
│   └── <code>/             файлы серии: таблицы соответствия (*.csv), notes.<язык>.md, README.<язык>.md
├── sql/
│   ├── registry_schema.sql таблицы реестра
│   ├── registry_views.sql  представления реестра
│   ├── series_schema.sql   общая схема баз серий
│   └── dictionary.json     описания таблиц/столбцов на EN/RU/HY (единый источник)
├── docs/{en,ru,hy}/        документация
├── tests/                  модульные тесты с HTML-образцами
├── scripts/                вспомогательные скрипты (экспорт)
└── data/                   все данные (в git хранится только data/catalog)
    ├── raw/html/           кэш HTML-страниц
    ├── raw/files/          загруженные файлы без изменений
    ├── catalog/            разобранные метаданные, JSON Lines (в git)
    ├── work/               распакованные архивы, сконвертированные документы, files.jsonl
    ├── staging/            извлечённое содержимое, Parquet (вход для сборщиков серий)
    ├── registry.duckdb     реестр
    └── series/<code>.duckdb  базы серий
```

## Обновление базы

Армстат выпускает новые публикации каждый месяц. Регулярное обновление:

```bash
make catalog download unpack extract build series docs
```

Загружаются и обрабатываются только новые страницы и файлы. Поскольку
`data/catalog/*.jsonl` хранятся в git, `git diff data/catalog` показывает, какие
публикации и ссылки изменились.

## Изменение кода

- **Изменилась разметка сайта** — исправьте парсеры в `catalog.py`; тесты в
  `tests/test_catalog.py` используют сохранённые HTML-образцы (обновите их из `data/raw/html`).
- **Тома переписей** (итоги переписей по марзам и Еревану вне каталога, см.
  [data.md](data.md#раздел-переписей)) — страница итогов каждой переписи указана в
  `CENSUS_RESULTS` (`config.py`); новую перепись добавьте туда. Страница с томом, который уже
  есть в каталоге, вносится в `CENSUS_IN_CATALOG`, чтобы том не был взят дважды.
- **Улучшение извлечения** — измените `extract/*.py`, увеличьте версию семейства форматов в
  `EXTRACTOR_VERSIONS` (`extract/run.py`) и запустите `armstat extract`: переобработаны будут
  только файлы этого семейства, извлечённые старой версией. Файл, которого нет на диске,
  пропускается и сохраняет прежнее извлечение (`armstat extract` сообщает `missing_files`).
- **Новый столбец или таблица** — обновите `sql/registry_schema.sql` (или
  `sql/series_schema.sql`), загрузчик в `db/registry.py` (или `series/build.py`) и описания в
  `sql/dictionary.json`, затем выполните `armstat build`, `armstat series` и `armstat docs`.
- **Публикация попала не в ту серию** — исправьте правила в `series/series.toml`.

## Добавление базы серии

1. Изучите серию в реестре: `SELECT * FROM table_templates WHERE series_code = '<code>'
   ORDER BY n_publications DESC` покажет повторяющиеся таблицы, их заголовки и годы;
   `v_series_coverage` — за какие годы есть файлы Excel.
2. Напишите сборщик `src/armstat/series/<code>.py`: подкласс `SeriesBuilder`, объявляющий
   `indicators` и `dimensions` и реализующий `collect()`, который читает таблицы серии
   (`ctx.tables()`, `ctx.staging_observations()`) и выдаёт записи `Obs` (показатель, значения
   измерений, период, значение, выпуск, ячейка-источник). Образец — `cpi.py`.
   Для периодического бюллетеня начните с универсального сборщика: `class XBuilder(BulletinBuilder):
   code = "x"` сразу даёт рабочую базу (как для `sv`); для бюллетеня без кодов разделов в именах
   файлов или издаваемого двуязычными армяно-английскими книгами наследуйте `SimpleBulletinBuilder`
   (как для `ind_nace2`, `fsp`, `population`; общее описание — `series/bulletin.notes.<язык>.md`).
   Специализированный сборщик пишите, когда нужно явно смоделировать смысл предметной области
   (классификаторы, меры).
3. Зарегистрируйте сборщик в `_builders()` (`series/build.py`), установите `series_db = true` в
   `series/series.toml`, положите таблицы соответствия и `notes.<язык>.md` в `series/<code>/`.
4. Выполните `armstat series <code>` и `armstat docs`; проверьте `v_revisions` и тождества
   предметной области (суммы компонентов, цепочки индексов). Для баз бюллетеней
   `uv run python scripts/series_metrics.py <code>` показывает число таблиц и рядов, длинные
   ряды, проверку сумм месяцев и долю конфликтующих выпусков — сравнивайте до и после изменения
   правил сопоставления.
- Перед коммитом запускайте `make test lint`.

## Устранение неполадок

| Симптом | Причина / решение |
|---|---|
| `Connection reset by peer`, `read timed out` | armstat.am перегружен; клиент повторяет запрос. Уменьшите `--workers`, увеличьте `--interval`. |
| `truncated: got N of M bytes` | сервер оборвал передачу; следующая попытка продолжит с частичного файла `.part`. |
| `no extractor for rar` | установите 7-Zip (`brew install sevenzip` / `apt install 7zip`). |
| `conversion to docx failed` | установите LibreOffice; проверьте, что работает `soffice --headless`. |
| упал процесс извлечения | перезапустите `armstat extract` (готовые файлы пропускаются); `--workers 1` поможет найти проблемный файл. |
