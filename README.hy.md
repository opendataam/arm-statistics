# Արմստատի հրապարակումների տվյալների բազա

[English](README.md) · [Русский](README.ru.md) · **Հայերեն**

**Հայաստանի Հանրապետության վիճակագրական կոմիտեի** պաշտոնական հրապարակումների
(տեղեկագրեր, զեկույցներ, տարեգրքեր և այլ փաստաթղթեր) հավաքիչ և [DuckDB](https://duckdb.org)
տվյալների բազա։ Հրապարակումները տեղադրված են <https://armstat.am/am/?nid=82> կայքում
հայերեն, ռուսերեն և անգլերեն՝ PDF, MS Word և MS Excel ձևաչափերով։ Բազան ներառում է նաև
բնակչության մարդահամարների արդյունքներն ըստ մարզերի և Երևանի (2001, 2011, 2022)՝ կայքի
մարդահամարների բաժնից։

Արմստատի հրապարակումները պարբերական **զեկույցների շարքեր** են (սոցիալ-տնտեսական վիճակի
ամսական տեղեկագիր, սպառողական գների ինդեքս, արդյունաբերություն, բնակչություն, տարեկան
ժողովածուներ և այլն)։ Ուստի ռեպոզիտորիան ստեղծում է.

- **`data/registry.duckdb` — ռեեստր**՝ 41 զեկույցների շարք, ≈2 240 հրապարակում 1997 թվականից
  (վերնագրերը երեք լեզուներով, հաշվետու ժամանակաշրջաններ, տեսակներ, թեմաներ), բոլոր ֆայլերը
  (արխիվները բացելուց հետո ≈77 000 բովանդակային ֆայլ), բոլոր դուրսբերված աղյուսակները՝
  մետատվյալներով և ձևանմուշով («նույն աղյուսակը» շարքի տարբեր թողարկումներում), և հրապարակված
  ցուցանիշների մետատվյալները։ Առանց աղյուսակների բովանդակության։
- **`data/series/<code>.duckdb` — առանձին բազա յուրաքանչյուր շարքի համար**՝ երկար ժամանակային
  շարքերով (ցուցանիշ × չափումներ × ժամանակաշրջան → արժեք), արժեքների բոլոր տարբերակներով
  (վերանայումներով) և յուրաքանչյուր արժեքի աղբյուր բջջով։ Կառուցված են՝ սպառողական գների
  ինդեքսը (`cpi`, ամսական շարքեր 2009 թվականի հունվարից ≈350 ԱՍԸՆԴ (COICOP) ապրանքային խմբերի և
  դիտարկվող քաղաքների համար) և «Սոցիալ-տնտեսական վիճակ» ամսական տեղեկագիրը (`sv`, բոլոր
  բաժինները, 2000–2026, տեղեկագրերի ունիվերսալ կառուցիչ). նույն կառուցիչով կառուցված են ևս 11
  տեղեկագիր՝ արդյունաբերություն (`ind_commodities`, `ind_nace2`, `ind_nace2_marz`, `ind_nace5`,
  `ind_size`), շինարարություն, բնակչություն, պարենային անվտանգություն և աղքատություն (`fsp`) և
  գյուղատնտեսություն (`agri_realization`, `crop_harvest`, `agri_machinery`). երեք բազա՝ ըստ տնտեսական
  գործունեության տեսակների (ՏԳՏԴ խմբ. 2 բաժիններ)՝ կառուցվածքային գործարար վիճակագրություն (`sbs`,
  2023–2025), փոքր և միջին ձեռնարկատիրություն (`sme`, 2017–2025՝ քանակ, չափ, շրջանառություն, ստեղծում և
  դադարեցում, հարկեր) և աշխատաշուկա (`labour_market`, զբաղվածներն ըստ աշխատուժի հետազոտության 2012–2025
  թվականներին, ժամեր, աշխատուժի ծախսեր, զբոսաշրջության ոլորտում զբաղվածներ). ինչպես նաև 2024 թվականի գյուղատնտեսական
  հաշվառման՝ ոչ գյուղատնտեսական գործունեությամբ, այդ թվում ագրոտուրիզմով զբաղված տնտեսություններն ըստ համայնքների
  (`agri_census_2024`)՝ տե՛ս [series.md](docs/hy/series.md)։

Մշակման շղթան հավաքում է կատալոգը և բոլոր ֆայլերը, բացում արխիվները, դուրս է բերում տեքստը և
աղյուսակները PDF, Word (`.doc`/`.docx`) և Excel (`.xls`/`.xlsx`) ֆայլերից՝ ուղղելով հին
հայերեն (ArmSCII-8) և կյուրեղագիր կոդավորումները, կառուցում է ռեեստրը, ապա շարքերի բազաները։

## Տվյալների ներբեռնում

Կառուցված բազաները կցված են ռեպոզիտորիայի [թողարկումներին](https://github.com/opendataam/arm-statistics/releases/latest) (git-ում դրանք չեն
տեղավորվում).

- `registry.duckdb.zst`, յուրաքանչյուր շարքի բազայի համար մեկ `<code>.duckdb.zst` (`sv.duckdb.zst`,
  `cpi.duckdb.zst`, `fsp.duckdb.zst`, … — ընդամենը 20, տե՛ս [series.md](docs/hy/series.md)) և
  `territories.duckdb.zst` (տարածքի մեկ կոդ բոլոր շարքերում) —
  [zstd](https://facebook.github.io/zstd/)-ով սեղմված DuckDB բազաներ. `zstd -d sv.duckdb.zst`, ապա
  `duckdb sv.duckdb`.
- `<բազա>__<աղյուսակ>.parquet` — յուրաքանչյուր աղյուսակ և դիտում Parquet ձևաչափով, օր.՝
  `sv__v_series.parquet` (վերջին արժեքները՝ չափումների հայերեն, ռուսերեն և անգլերեն
  անվանումներով) կամ `registry__publications.parquet`.
- `SHA256SUMS` — ստուգիչ գումարներ։

Տարածքների ծածկագրերը համընկնում են [arm-territories](https://github.com/opendataam/arm-territories)-ի հետ՝ Երևանի շրջանների, համայնքների և քաղաքների ընդհանուր տեղեկատու Open Data Armenia-ի բոլոր պահոցների համար. այնտեղ են նաև համայնքների կազմի փոփոխությունները՝ ամսաթվերով, և այլ աղբյուրների ծածկագրերի հետ կապերը։

Parquet ֆայլերը կարելի է կարդալ հղումով՝ առանց ներբեռնելու.

```sql
SELECT period_start, value FROM 'https://github.com/opendataam/arm-statistics/releases/latest/download/cpi__v_series.parquet'
WHERE indicator_code = 'cpi_yoy' AND product = '00' AND city IS NULL ORDER BY 1;
```

## Արագ մեկնարկ

```bash
uv sync --extra dev                 # տեղադրում (Python ≥ 3.11, uv; խորհուրդ է տրվում 7-Zip և LibreOffice)
make all                            # catalog → download → unpack → extract → build → series → docs
duckdb data/series/cpi.duckdb       # աշխատանք շարքի բազայի հետ
duckdb data/territories.duckdb      # տարածքի մեկ կոդ բոլոր շարքերում՝ SELECT * FROM v_population
```

```sql
-- գնաճ, դեկտեմբերը դեկտեմբերի նկատմամբ
SELECT year(period_start) AS year, value FROM v_series
WHERE indicator_code = 'cpi_yoy' AND product = '00' AND city IS NULL AND month(period_start) = 12;
```

Ամբողջական ներբեռնումը տևում է մի քանի ժամ, քանի որ armstat.am-ը դանդաղ է աշխատում։ Բոլոր
փուլերը վերսկսելի և աստիճանական են. `make all`-ի կրկնակի գործարկումը կշարունակի աշխատանքը
կամ կավելացնի նոր հրապարակումները։

## Փաստաթղթեր

| | English | Русский | Հայերեն |
|---|---|---|---|
| Սկզբնական տվյալներ | [data.md](docs/en/data.md) | [data.md](docs/ru/data.md) | [data.md](docs/hy/data.md) |
| Բազայի կառուցվածք | [database.md](docs/en/database.md) | [database.md](docs/ru/database.md) | [database.md](docs/hy/database.md) |
| Զեկույցների շարքեր (ստեղծվում է) | [series.md](docs/en/series.md) | [series.md](docs/ru/series.md) | [series.md](docs/hy/series.md) |
| Տվյալների բառարան (ստեղծվում է) | [dictionary.md](docs/en/dictionary.md) | [dictionary.md](docs/ru/dictionary.md) | [dictionary.md](docs/hy/dictionary.md) |
| Վիճակագրություն (ստեղծվում է) | [statistics.md](docs/en/statistics.md) | [statistics.md](docs/ru/statistics.md) | [statistics.md](docs/hy/statistics.md) |
| Մշակման շղթա և սպասարկում | [pipeline.md](docs/en/pipeline.md) | [pipeline.md](docs/ru/pipeline.md) | [pipeline.md](docs/hy/pipeline.md) |

## Ռեպոզիտորիայի կառուցվածքը

```
src/armstat/     Python փաթեթ (կայքի շրջանցում, ներբեռնում, դուրսբերում, ռեեստր, շարքերի կառուցիչներ)
series/          զեկույցների շարքեր՝ series.toml (կանոններ) և շարքերի մասնագրեր, նշումներ, README-ներ
sql/             registry_schema.sql, registry_views.sql, series_schema.sql, dictionary.json (EN/RU/HY)
docs/            փաստաթղթեր en/ru/hy լեզուներով
tests/           միավորային թեստեր և HTML նմուշներ
scripts/         օժանդակ սկրիպտներ (արտահանում Parquet ձևաչափով)
data/catalog/    հրապարակումների մետատվյալները JSON Lines ձևաչափով (git-ում)
data/…           սկզբնական ֆայլեր, staging, ռեեստր և շարքերի բազաներ (git-ում չեն)
```

## Բազաները համառոտ

| Բազա | Հիմնական աղյուսակներ / դիտումներ |
|---|---|
| `registry.duckdb` | `series`, `publications`, `publication_items`, `resources`, `files`, `documents`, `data_tables`, `table_templates`, `indicators`; `v_series_coverage`, `v_tables` |
| `series/<code>.duckdb` | `indicators`, `dimensions`, `dimension_values`, `timeseries`, `observations`, `releases`; **`v_series`**, `v_revisions` |

Մանրամասները և հարցումների օրինակները՝ [docs/hy/database.md](docs/hy/database.md), ՍԳԻ բազան՝
[series/cpi/README.hy.md](series/cpi/README.hy.md)։

## Աղբյուր և լիցենզիա

Տվյալներ՝ © Հայաստանի Հանրապետության վիճակագրական կոմիտե, <https://armstat.am>։
Տվյալները կրկին օգտագործելիս նշեք աղբյուրը։ Կոդ՝ MIT։
