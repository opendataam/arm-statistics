# Մշակման շղթան և սպասարկումը

## Պահանջներ

- Python ≥ 3.11 և [uv](https://docs.astral.sh/uv/)
- [7-Zip](https://www.7-zip.org/) (`7zz` կամ `7z`)՝ արխիվների համար. առանց դրա կարդացվում են
  միայն `.zip` և `.7z` արխիվների մեծ մասը (`py7zr`-ի միջոցով), `.rar`-ը՝ ոչ
- [LibreOffice](https://www.libreoffice.org/) (`soffice`)՝ հին `.doc`/`.rtf` ֆայլերը `.docx`-ի
  փոխարկելու համար
- ~40 ԳԲ ազատ տեղ (սկզբնական ֆայլեր ~13 ԳԲ, բացված արխիվներ և փոխարկված փաստաթղթեր ~16 ԳԲ, staging և բազա ~5 ԳԲ)

```bash
uv sync --extra dev        # կամ՝ make install
```

## Փուլեր

```
armstat catalog   →  data/raw/html/…, data/catalog/*.jsonl
armstat download  →  data/raw/files/…, data/catalog/downloads.jsonl
armstat unpack    →  data/work/unpacked/…, data/work/files.jsonl
armstat extract   →  data/work/converted/…, data/staging/<հավաքածու>/part-*.parquet
armstat build     →  data/registry.duckdb                (շարքերի, ֆայլերի, աղյուսակների ռեեստր)
armstat series    →  data/series/<code>.duckdb           (ժամանակային շարքերի առանձին բազա յուրաքանչյուր շարքի համար)
armstat docs      →  docs/<լեզու>/{dictionary,series,statistics}.md, series/<code>/README.<լեզու>.md
```

`make all`-ը կատարում է ամբողջը։ Յուրաքանչյուր փուլ **իդեմպոտենտ և աստիճանական** է.

| Փուլ | Աստիճանական վարքագիծ | Ամբողջական թարմացում |
|---|---|---|
| catalog | ցանկերը միշտ նորից են բեռնվում, հրապարակումների էջերը քեշավորվում են | `--refresh` |
| download | ներբեռնված URL-ները բաց են թողնվում, մասնակի ֆայլերը շարունակվում են (HTTP Range) | ջնջել `data/catalog/downloads.jsonl` |
| unpack | արդեն բացված արխիվները (ըստ SHA-256-ի) բաց են թողնվում | ջնջել `data/work/unpacked` |
| extract | ֆայլերը, որոնց SHA-256-ն արդեն staging-ում է, բաց են թողնվում | `--force` |
| build | ռեեստրը միշտ վերակառուցվում է ժամանակավոր ֆայլում և փոխարինվում | — |
| series | ընտրված շարքերի բազաները միշտ վերակառուցվում են (լռելյայն՝ բոլորը, որոնց համար `series_db = true`) | — |

Օգտակար պարամետրեր.

```bash
uv run armstat catalog --workers 4 --interval 0.2     # սերվերի նկատմամբ ավելի զգույշ
uv run armstat download --formats excel,word          # նախ կառուցվածքային տվյալները
uv run armstat download --retry-failed                # կրկնել նաև անհաջողները (404/HTML)
uv run armstat extract --only excel --workers 8
uv run armstat extract --limit 100                    # արագ ստուգում
uv run armstat extract --retry-errors                 # կրկնել սխալով ֆայլերը (օր.՝ LibreOffice-ի ժամանակի սպառում)
uv run armstat series cpi                             # վերակառուցել մեկ շարքի բազան
```

`ARMSTAT_DATA_DIR=/ուղի/դեպի/data` փոփոխականը թույլ է տալիս տվյալները պահել ռեպոզիտորիայից
դուրս։

## Թղթապանակների կառուցվածքը

```
arm-statistics/
├── src/armstat/            Python փաթեթ
│   ├── cli.py              հրամանային տողի մուտքի կետ (armstat …)
│   ├── config.py           URL-ներ, լեզուներ, տվյալների դասավորություն
│   ├── http.py             «քաղաքավարի» HTTP հաճախորդ՝ հաճախականության սահմանափակում, կրկնություններ, շարունակում
│   ├── catalog.py          հրապարակումների կատալոգի շրջանցում և HTML վերլուծություն
│   ├── download.py         ֆայլերի ներբեռնիչ և մանիֆեստ
│   ├── filetypes.py        ձևաչափի որոշում ըստ ստորագրության
│   ├── unpack.py           արխիվների բացում, բովանդակային ֆայլերի ցանկ
│   ├── extract/            բովանդակության դուրսբերում
│   │   ├── pdf.py          PyMuPDF՝ էջերի տեքստ, գծավոր աղյուսակներ
│   │   ├── excel.py        openpyxl (.xlsx) / xlrd (.xls)
│   │   ├── word.py         python-docx, .doc/.rtf փոխարկում LibreOffice-ով
│   │   ├── grid.py         աղյուսակի մոդել + էվրիստիկ նորմալացում դիտարկումների
│   │   ├── textfix.py      ArmSCII-8 / cp1251 ուղղում
│   │   ├── numbers.py      թվերի վերլուծություն
│   │   └── run.py          կազմակերպում, staging Parquet-ում
│   ├── db/registry.py      ռեեստրի կառուցում (data/registry.duckdb)
│   ├── series/             զեկույցների շարքեր
│   │   ├── registry.py     շարքերի կանոններ, աղյուսակների ձևանմուշներ
│   │   ├── periods.py      հաշվետու ժամանակաշրջաններ վերնագրերից, վերնագրերի նորմալացում
│   │   ├── labels.py       ամիսներ, եռամսյակներ, տարիներ, քաղաքներ տողերի և սյունակների անվանումներում
│   │   ├── phrases.py      ժամանակաշրջաններ աղյուսակների վերնագրերում (hy/ru/en)
│   │   ├── build.py        շարքերի բազաների կարկաս (սխեմա, վերանայումներ, ամփոփումներ)
│   │   ├── bulletin.py     պարբերական տեղեկագրերի ունիվերսալ կառուցիչ (օգտագործվում է sv-ի համար)
│   │   ├── matching.py     նույն աղյուսակի համադրում տարբեր թողարկումներում (ստորագրություններ, կարում)
│   │   └── cpi.py          «Սպառողական գների ինդեքս» շարքի կառուցիչ
│   └── docs.py             ստեղծվող փաստաթղթեր
├── series/                 շարքերի մասնագրեր (տվյալներ, ոչ թե կոդ)
│   ├── series.toml         շարքերի ցանկը և հրապարակումները շարքերին վերագրելու կանոնները
│   └── <code>/             շարքի ֆայլեր՝ համապատասխանության աղյուսակներ (*.csv), notes.<լեզու>.md, README.<լեզու>.md
├── sql/
│   ├── registry_schema.sql ռեեստրի աղյուսակներ
│   ├── registry_views.sql  ռեեստրի դիտումներ
│   ├── series_schema.sql   շարքերի բազաների ընդհանուր սխեմա
│   └── dictionary.json     աղյուսակների/սյունակների նկարագրություններ EN/RU/HY (միասնական աղբյուր)
├── docs/{en,ru,hy}/        փաստաթղթեր
├── tests/                  միավորային թեստեր HTML նմուշներով
├── scripts/                օժանդակ սկրիպտներ (արտահանում)
└── data/                   բոլոր տվյալները (git-ում պահվում է միայն data/catalog-ը)
    ├── raw/html/           HTML էջերի քեշ
    ├── raw/files/          ներբեռնված ֆայլերը՝ անփոփոխ
    ├── catalog/            վերլուծված մետատվյալներ, JSON Lines (git-ում)
    ├── work/               բացված արխիվներ, փոխարկված փաստաթղթեր, files.jsonl
    ├── staging/            դուրսբերված բովանդակություն, Parquet (շարքերի կառուցիչների մուտք)
    ├── registry.duckdb     ռեեստր
    └── series/<code>.duckdb  շարքերի բազաներ
```

## Բազայի թարմացում

Արմստատը նոր հրապարակումներ թողարկում է ամեն ամիս։ Պարբերական թարմացում.

```bash
make catalog download unpack extract build series docs
```

Բեռնվում և մշակվում են միայն նոր էջերն ու ֆայլերը։ Քանի որ `data/catalog/*.jsonl`
ֆայլերը պահվում են git-ում, `git diff data/catalog`-ը ցույց է տալիս, թե որ հրապարակումներն
ու հղումներն են փոխվել։

## Կոդի փոփոխում

- **Փոխվել է կայքի նշագրումը**՝ ուղղեք `catalog.py`-ի վերլուծիչները. `tests/test_catalog.py`
  թեստերն օգտագործում են պահպանված HTML նմուշներ (թարմացրեք դրանք `data/raw/html`-ից)։
- **Դուրսբերման բարելավում**՝ փոխեք `extract/*.py`-ը, ավելացրեք ձևաչափերի ընտանիքի
  տարբերակը `EXTRACTOR_VERSIONS`-ում (`extract/run.py`) և գործարկեք `armstat extract`.
  կվերամշակվեն միայն այդ ընտանիքի՝ հին տարբերակով դուրս բերված ֆայլերը։ Սկավառակի վրա
  բացակայող ֆայլը բաց է թողնվում և պահպանում է նախորդ դուրսբերումը (`armstat extract`-ը
  հաղորդում է `missing_files`)։
- **Նոր սյունակ կամ աղյուսակ**՝ թարմացրեք `sql/registry_schema.sql`-ը (կամ
  `sql/series_schema.sql`-ը), `db/registry.py`-ի (կամ `series/build.py`-ի) բեռնիչը և
  `sql/dictionary.json`-ի նկարագրությունները, ապա գործարկեք `armstat build`, `armstat series` և
  `armstat docs`։
- **Հրապարակումը սխալ շարքում է**՝ ուղղեք `series/series.toml`-ի կանոնները։

## Շարքի բազայի ավելացում

1. Ուսումնասիրեք շարքը ռեեստրում. `SELECT * FROM table_templates WHERE series_code = '<code>'
   ORDER BY n_publications DESC` հարցումը ցույց կտա կրկնվող աղյուսակները, դրանց վերնագրերն ու
   տարիները, `v_series_coverage`-ը՝ որ տարիների համար կան Excel ֆայլեր։
2. Գրեք կառուցիչ `src/armstat/series/<code>.py`՝ `SeriesBuilder`-ի ենթադաս, որը հայտարարում է
   `indicators` և `dimensions` և իրականացնում է `collect()`-ը. այն կարդում է շարքի
   աղյուսակները (`ctx.tables()`, `ctx.staging_observations()`) և վերադարձնում `Obs` գրառումներ
   (ցուցանիշ, չափումների արժեքներ, ժամանակաշրջան, արժեք, թողարկում, աղբյուր բջիջ)։ Նմուշը՝
   `cpi.py`։
   Պարբերական տեղեկագրի համար սկսեք ունիվերսալ կառուցիչից. `class XBuilder(BulletinBuilder):
   code = "x"`-ը միանգամից տալիս է աշխատող բազա (ինչպես `sv`-ի համար). այն տեղեկագրի համար,
   որի ֆայլերի անուններում բաժինների կոդեր չկան կամ որը հրապարակվում է հայերեն-անգլերեն երկլեզու
   գրքերով, ժառանգեք `SimpleBulletinBuilder`-ը (ինչպես `ind_nace2`-ի, `fsp`-ի, `population`-ի
   համար. ընդհանուր նկարագրությունը՝ `series/bulletin.notes.<լեզու>.md`)։ Մասնագիտացված
   կառուցիչ գրեք, երբ պետք է բացահայտ մոդելավորել ոլորտի իմաստը (դասակարգիչներ, չափեր)։
3. Գրանցեք կառուցիչը `_builders()`-ում (`series/build.py`), `series/series.toml`-ում նշեք
   `series_db = true`, համապատասխանության աղյուսակները և `notes.<լեզու>.md`-ը դրեք
   `series/<code>/`-ում։
4. Գործարկեք `armstat series <code>` և `armstat docs`. ստուգեք `v_revisions`-ը և ոլորտի
   նույնությունները (բաղադրիչների գումարներ, ինդեքսների շղթաներ)։ Տեղեկագրերի բազաների համար
   `uv run python scripts/series_metrics.py <code>`-ը ցույց է տալիս աղյուսակների և շարքերի
   քանակը, երկար շարքերը, ամիսների գումարի ստուգումը և հակասող թողարկումների բաժինը.
   համեմատեք համադրման կանոնները փոխելուց առաջ և հետո։
- Commit-ից առաջ գործարկեք `make test lint`։

## Խնդիրների լուծում

| Ախտանիշ | Պատճառ / լուծում |
|---|---|
| `Connection reset by peer`, `read timed out` | armstat.am-ը ծանրաբեռնված է, հաճախորդը կրկնում է հարցումը։ Նվազեցրեք `--workers`-ը, մեծացրեք `--interval`-ը։ |
| `truncated: got N of M bytes` | սերվերը ընդհատել է փոխանցումը. հաջորդ փորձը կշարունակի մասնակի `.part` ֆայլից։ |
| `no extractor for rar` | տեղադրեք 7-Zip (`brew install sevenzip` / `apt install 7zip`)։ |
| `conversion to docx failed` | տեղադրեք LibreOffice և ստուգեք, որ `soffice --headless`-ը աշխատում է։ |
| դուրսբերման պրոցեսը վթարի է ենթարկվել | նորից գործարկեք `armstat extract` (պատրաստ ֆայլերը բաց են թողնվում). `--workers 1`-ը կօգնի գտնել խնդրահարույց ֆայլը։ |
