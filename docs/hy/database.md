# Տվյալների բազաների կառուցվածքը

Արմստատի հրապարակումները պարբերական **զեկույցների շարքեր** են. նույն տեղեկագիրը թողարկվում
է ամսական, եռամսյակային կամ տարեկան՝ նույն աղյուսակներով։ Ուստի տվյալները կազմակերպված են երկու
մակարդակով.

| Բազա | Բովանդակություն | Կառուցող հրամանը |
|---|---|---|
| `data/registry.duckdb` | **ռեեստր**՝ շարքեր, հրապարակումներ, ֆայլեր, աղյուսակներ (միայն մետատվյալներ), աղյուսակների ձևանմուշներ, ցուցանիշների մետատվյալներ | `armstat build` |
| `data/series/<code>.duckdb` | **առանձին բազա յուրաքանչյուր շարքի համար**՝ երկար ժամանակային շարքեր (ցուցանիշ × չափումներ × ժամանակաշրջան → արժեք)՝ յուրաքանչյուր արժեքի աղբյուրով | `armstat series <code>` |

Դուրսբերման հում արդյունքները (էջերի տեքստեր, աղյուսակների ցանցեր, բջիջների էվրիստիկ
նորմալացում) մնում են `data/staging/*.parquet`-ում. դրանք շարքերի կառուցիչների մուտքային
տվյալներն են, ոչ թե արդյունք։

Սյունակների նկարագրությունները՝ [dictionary.md](dictionary.md)։ Շարքերի ցանկը և ծածկույթը՝
[series.md](series.md)։ Տողերի քանակը՝ [statistics.md](statistics.md)։

## Ռեեստր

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

| Շերտ | Աղյուսակներ | Մանրամասնություն |
|---|---|---|
| Կատալոգ | `series`, `publication_types`, `themes`, `publications`, `publication_themes`, `publication_items`, `resources` | շարք / հրապարակում / բաժին / հղում |
| Ֆայլեր | `downloads`, `files` | URL / բովանդակային ֆայլ (արխիվները բացելուց հետո) |
| Աղյուսակներ | `documents`, `data_tables`, `table_templates` | ֆայլ / աղյուսակ / ձևանմուշ |
| Ցուցանիշներ | `indicators` | շարքի բազայի ցուցանիշ |

Հիմնական գաղափարները.

- **Շարքեր։** Յուրաքանչյուր հրապարակում վերագրվում է շարքի
  [`series/series.toml`](../../series/series.toml) ֆայլի կանոններով (կանոնավոր արտահայտություններ
  անգլերեն վերնագրի վրա). հաշվետու ժամանակաշրջանը որոշվում է վերնագրից (`period_type`,
  `period_start`, `period_end`)։ Մոտ 40 շարք ընդգրկում է հրապարակումների 97%-ը, մնացածը
  միանվագ զեկույցներ են (`other`)։
- **Մարդահամարների հատորներ։** Մարդահամարների արդյունքներն ըստ մարզերի և Երևանի (2001, 2011,
  2022) հրապարակված են կատալոգից դուրս՝ կայքի մարդահամարների բաժնում։ Յուրաքանչյուր հատոր
  `population_census_marz` շարքի հրապարակում է՝ `pub_id` = 1 000 000 + իր էջի nid-ը, մեկ տող ֆայլի
  յուրաքանչյուր հղման համար (`section_code` = աղյուսակի համարը, օր.՝ `5.1`) և առանց `year`-ի
  ([data.md](data.md#մարդահամարների-բաժինը))։
- **Հասցեավորում ըստ բովանդակության։** Փաստաթղթերն ու աղյուսակները կապված են ֆայլի SHA-256-ի
  հետ, ուստի նույն ֆայլը, որին կան մի քանի հղումներ, պահվում է մեկ անգամ։
- **Հիմնական աղյուսակներ։** Թողարկումների մեծ մասը հրապարակվում է Excel, Word և PDF
  ձևաչափերով՝ նույն աղյուսակներով։ `data_tables.is_primary`-ն նշում է հրապարակման համար հասանելի
  լավագույն ձևաչափի աղյուսակները (Excel > Word > PDF)։ Ձևաչափը հաշվի է առնվում միայն այն դեպքում,
  երբ նրա աղյուսակներում թողարկման ամենաամբողջական ձևաչափի թվերի առնվազն մեկ երրորդն է. որոշ
  թողարկումներ ամբողջական PDF-ի կողքին ունեն Word ֆայլեր միայն շապիկով և կոնտակտներով (աղյուսակները
  ներդրված օբյեկտներ են) կամ մեկ բաժնի Excel ֆայլ։
- **Աղյուսակների ձևանմուշներ։** `table_templates`-ը միավորում է «նույն աղյուսակը» շարքի
  տարբեր թողարկումներում. բանալին է շարքը, փաստաթղթի գիրը, ֆայլի անունից բաժնի կոդը
  (`sv_09_26a_121.xlsx` → `121`), թերթի անունը և վերնագիրը՝ առանց ժամանակաշրջանների ու թվերի։
  Սրանից է սկսվում շարքի կառուցիչ գրելը։
- **Առանց բջիջների բովանդակության։** Ռեեստրը նկարագրում է աղյուսակները (`title`, `unit`,
  `header_text`, `row_labels`), բայց չի պահում դրանց արժեքները։

Դիտումներ (views)՝ `v_publication_files` (բոլոր հրապարակումների բոլոր ֆայլերը), `v_tables`
(աղյուսակները՝ շարքով, հրապարակմամբ և ձևանմուշով), `v_series_coverage` (շարք × տարի),
`v_archive_members` (արխիվներից ֆայլերը՝ համադրված հրապարակումների բաժինների հետ),
`v_indicators`։

## Շարքերի բազաներ

Շարքերի բոլոր բազաներն ունեն մեկ սխեմա ([`sql/series_schema.sql`](../../sql/series_schema.sql)).

```mermaid
erDiagram
    indicators ||--o{ timeseries : indicator_code
    timeseries ||--o{ observations : ts_id
    releases ||--o{ observations : pub_id
    dimensions ||--o{ dimension_values : dimension_code
```

| Աղյուսակ | Բովանդակություն |
|---|---|
| `indicators` | ինչ է չափվում՝ անվանում (hy/ru/en), միավոր, արժեքի տեսակ, պարբերականություն, չափումներ |
| `dimensions`, `dimension_values` | դասակարգումներ (օր.՝ ԱՍԸՆԴ/COICOP ապրանքային խմբեր, քաղաքներ)՝ երեք լեզուներով անվանումներով |
| `timeseries` | մեկ տող ցուցանիշ × չափումների արժեքների համակցության համար. առաջին/վերջին ժամանակաշրջան |
| `observations` | արժեքներ՝ ժամանակաշրջան, արժեք, թողարկում (`pub_id`), աղբյուր բջիջ (ֆայլ, թերթ, տող, սյունակ) |
| `releases` | շարքի թողարկումները, որոնք օգտագործվել են որպես աղբյուր |

Կառուցիչները երկու տեսակի են. **մասնագիտացված** կառուցիչը գիտի իր աղյուսակների իմաստը
(ՍԳԻ կառուցիչը տողերը համադրում է ԱՍԸՆԴ/COICOP կոդերի, իսկ սյունակները՝ հստակ սահմանված
չափերի հետ), **տեղեկագրերի ունիվերսալ կառուցիչը** հարմար է ցանկացած պարբերական տեղեկագրի
համար և պահպանում է տեղեկագրի սեփական կառուցվածքը՝ որպես չափումներ (տե՛ս
[series/sv/README.hy.md](../../series/sv/README.hy.md))։

Յուրաքանչյուր ժամանակաշրջան սովորաբար հրապարակվում է մի քանի թողարկումներում (ամսական
տեղեկագրերը կրկնում են տարվա սկզբից տվյալները, ավելի ուշ թողարկումները ճշգրտում են նախորդ
արժեքները)։ Պահվում են բոլոր տարբերակները. `observations.is_latest`-ը նշում է ամենաթարմ
թողարկման արժեքը։ Դիտումներ.

- `v_series` — վերջին արժեքները՝ յուրաքանչյուր չափման համար սյունակով և անվանումներով
  (`<չափում>_name_hy`, `_name_ru`, `_name_en`).
  **հիմնական մուտքի կետը**,
- `v_revisions` — ժամանակաշրջաններ, որոնց արժեքը տարբերվում է թողարկումների միջև։

### Օրինակ՝ սպառողական գների ինդեքս

```sql
-- data/series/cpi.duckdb: գնաճ (դեկտեմբերը դեկտեմբերի նկատմամբ) 2009 թվականից
SELECT year(period_start) AS year, value
FROM v_series
WHERE indicator_code = 'cpi_yoy' AND product = '00' AND city IS NULL AND month(period_start) = 12
ORDER BY 1;

-- սննդամթերքի գները Երևանում, փոփոխությունը նախորդ տարվա նույն ամսվա նկատմամբ
SELECT period_start, value
FROM v_series
WHERE indicator_code = 'cpi_yoy' AND product = '01' AND city = 'yerevan'
ORDER BY 1;

-- ապրանքային խմբերը՝ անգլերեն և հայերեն անվանումներով
SELECT value_code, name_en, name_hy, level FROM dimension_values
WHERE dimension_code = 'product' AND value_code LIKE '01.1%' ORDER BY 1;
```

### Օրինակ՝ սոցիալ-տնտեսական վիճակ (ունիվերսալ տեղեկագիր)

`sv` բազան կառուցվում է տեղեկագրերի ունիվերսալ կառուցիչով՝ չափումներ `section`, `table`
(նույն աղյուսակը տարբեր թողարկումներում), `item` (տող), `variable` (սյունակ՝ առանց
ժամանակաշրջանների), `unit`. ցուցանիշներ՝ `value`, `pct_yoy`, `pct_prev`, `pct_dec`,
`pct_ref`, `share`, `abs_yoy`, `abs_ref`. `period_type`-ը տարբերակում է ամիսները, տարեսկզբից արժեքները,
եռամսյակները և տարիները։

```sql
-- data/series/sv.duckdb: երկար շարքեր (5+ տարվա արժեքներ)
SELECT ts_id, indicator_code, dim_key, n_periods, first_period, last_period
FROM timeseries WHERE n_periods >= 60 ORDER BY n_periods DESC LIMIT 20;

-- մանրածախ առևտրի ամսական շրջանառությունն ըստ առևտրի օբյեկտների տեսակների, մլն դրամ
SELECT period_start, item_name_hy, item_name_ru, value
FROM v_series
WHERE section = '126' AND indicator_code = 'value' AND period_type = 'month' AND unit = 'mln_amd'
  AND lower(table_name_hy) LIKE '%մանրածախ առևտրի շրջանառությունն ըստ առևտրի օբյեկտների%'
ORDER BY period_start, item_name_hy;
```

### Օրինակ՝ ռեեստր

```sql
-- data/registry.duckdb: որ շարքերն ունեն Excel ֆայլեր և որ տարվանից
SELECT series_code, min(year), count(*) FROM publications
WHERE 'excel' = ANY(file_formats) GROUP BY 1 ORDER BY 3 DESC;

-- «Սոցիալ-տնտեսական վիճակ» ամսական տեղեկագրի ամենակայուն աղյուսակները
SELECT template_id, section_key, n_publications, first_period, last_period, example_title
FROM table_templates WHERE series_code = 'sv' ORDER BY n_publications DESC LIMIT 20;

-- շարքերի բազաներում հասանելի ցուցանիշները
SELECT * FROM v_indicators;

-- նկարագրությունները պահվում են հենց բազայում
SELECT table_name, column_name, comment FROM duckdb_columns() WHERE table_name = 'data_tables';
```

## Արտահանում

`make export` հրամանը ռեեստրի և շարքերի յուրաքանչյուր բազայի բոլոր աղյուսակներն ու դիտումները
արտահանում է Parquet ձևաչափով (`data/export/registry/*.parquet`, `data/export/series/<code>/*.parquet`).
`v_series.parquet`-ը հարթ աղյուսակ է այն գործիքների համար, որոնք չեն կարդում DuckDB-ի MAP տիպը։
Հրապարակված կառուցումները կցված են ռեպոզիտորիայի
[թողարկումներին](https://github.com/opendataam/arm-statistics/releases)։
