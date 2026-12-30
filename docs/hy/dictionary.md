# Տվյալների բառարան

_Ստեղծված է `armstat docs` հրամանով՝ `sql/dictionary.json`-ից, սխեմաների ֆայլերից և տվյալների բազաներից։ Ձեռքով մի խմբագրեք։_

## Ռեեստր-բազա `data/registry.duckdb`

### Աղյուսակներ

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

### Դիտումներ (views)

- `v_publication_files` — Բոլոր հրապարակումների բոլոր ֆայլերը՝ բաժնի անվանումով, ներբեռնման և դուրսբերման կարգավիճակով։
- `v_archive_members` — Word/Excel արխիվներից ֆայլերը՝ համադրված հրապարակման այն բաժնի հետ, որի PDF-ն ունի նույն հիմնական անունը։
- `v_tables` — Աղյուսակները՝ հրապարակմամբ, շարքով և ձևանմուշով։
- `v_series_coverage` — Շարքերի ծածկույթն ըստ տարիների՝ հրապարակումներ, հասանելի ձևաչափեր, դուրսբերված աղյուսակներ։
- `v_indicators` — Շարքերի բազաների ցուցանիշները՝ շարքերի անվանումներով։

<a id="registry-publication_types"></a>

### registry.publication_types

Հրապարակումների տեսակներն ըստ armstat.am դասակարգման (վիճակագրական ժողովածու, տեղեկագիրք, զեկույց, ամսական տեղեկատվական զեկույց)։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `type_id` | INTEGER | Տեսակի նույնացուցիչ (կայքի ptid պարամետրը)։ |
| `name_hy` | VARCHAR | Տեսակի անվանումը հայերեն։ |
| `name_ru` | VARCHAR | Տեսակի անվանումը ռուսերեն։ |
| `name_en` | VARCHAR | Տեսակի անվանումը անգլերեն։ |

<a id="registry-themes"></a>

### registry.themes

Վիճակագրական թեմաներ, որոնցով դասակարգվում են հրապարակումները (գյուղատնտեսություն, գներ, ժողովրդագրություն, ...)։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `theme_code` | VARCHAR | Թեմայի կոդ (կայքի pthid պարամետրը), օր.՝ 'agr', 'pri'։ |
| `name_hy` | VARCHAR | Թեմայի անվանումը հայերեն։ |
| `name_ru` | VARCHAR | Թեմայի անվանումը ռուսերեն։ |
| `name_en` | VARCHAR | Թեմայի անվանումը անգլերեն։ |

<a id="registry-series"></a>

### registry.series

Զեկույցների շարքեր՝ պարբերական հրապարակումներ (նույն զեկույցը, որը թողարկվում է ամսական, եռամսյակային կամ տարեկան)։ Սահմանված են series/series.toml ֆայլում։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `series_code` | VARCHAR | Շարքի կոդը. 'other'՝ միանվագ հրապարակումներ։ |
| `name_hy` | VARCHAR | Շարքի անվանումը հայերեն։ |
| `name_ru` | VARCHAR | Շարքի անվանումը ռուսերեն։ |
| `name_en` | VARCHAR | Շարքի անվանումը անգլերեն։ |
| `frequency` | VARCHAR | Թողարկման պարբերականությունը՝ monthly, quarterly, semiannual, annual, irregular։ |
| `kind` | VARCHAR | bulletin (տեղեկագիր), handbook (ժողովածու), census, survey, catalogue կամ other։ |
| `title_regex` | VARCHAR | Հրապարակումները շարքին վերագրելու կանոնը (կանոնավոր արտահայտություն՝ փոքրատառ անգլերեն վերնագրի վրա)։ |
| `series_db` | BOOLEAN | True, եթե կառուցվում է ժամանակային շարքերի առանձին բազա՝ data/series/<code>.duckdb։ |
| `note` | VARCHAR | Նշումներ։ |

<a id="registry-publications"></a>

### registry.publications

Պաշտոնական հրապարակումներ (տեղեկագրեր, զեկույցներ, տարեգրքեր և այլն) armstat.am կայքի «Հրապարակումներ ըստ տարիների» բաժնից և մարդահամարների արդյունքների հատորները կայքի մարդահամարների բաժնից։ Մեկ տող՝ մեկ հրապարակման համար։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `pub_id` | INTEGER | Հրապարակման նույնացուցիչը armstat.am-ում (id պարամետրը). մարդահամարների հատորների համար՝ 1 000 000 + մարդահամարների բաժնի էջի nid-ը (1000533 = ?nid=533)։ Առաջնային բանալի։ |
| `series_code` | VARCHAR | Զեկույցների շարքը, տե՛ս series։ |
| `year` | SMALLINT | Տարին, որի ներքո հրապարակումը տեղադրված է կայքում (թողարկման տարի). NULL՝ մարդահամարների հատորների համար (կայքում նշված չէ)։ |
| `published_date` | DATE | Կայքում հրապարակման ամսաթիվը. NULL՝ մարդահամարների հատորների համար։ |
| `period_type` | VARCHAR | Վերնագրից որոշված հաշվետու ժամանակաշրջանի տեսակը՝ month, ytd (հունվարից մինչև ամիս), quarter, half, year, years, date։ |
| `period_start` | DATE | Հաշվետու ժամանակաշրջանի սկիզբը։ |
| `period_end` | DATE | Հաշվետու ժամանակաշրջանի ավարտը ('date'-ի դեպքում՝ ամսաթիվը, որի դրությամբ տրված են տվյալները)։ |
| `period_label` | VARCHAR | Ժամանակաշրջանի ընթեռնելի նշագիրը, օր.՝ 2026-01..2026-09, 2025, 2026-Q1։ |
| `type_id` | INTEGER | Հրապարակման տեսակը, տե՛ս publication_types։ |
| `title_hy` | VARCHAR | Վերնագիրը հայերեն։ |
| `title_ru` | VARCHAR | Վերնագիրը ռուսերեն։ |
| `title_en` | VARCHAR | Վերնագիրը անգլերեն։ |
| `url_hy` | VARCHAR | Հրապարակման էջի URL, կայքի հայերեն տարբերակ (մարդահամարների հատորներ՝ մարդահամարների բաժնի էջը)։ |
| `url_ru` | VARCHAR | Հրապարակման էջի URL, կայքի ռուսերեն տարբերակ (մարդահամարների հատորներ՝ մարդահամարների բաժնի էջը)։ |
| `url_en` | VARCHAR | Հրապարակման էջի URL, կայքի անգլերեն տարբերակ (մարդահամարների հատորներ՝ մարդահամարների բաժնի էջը)։ |
| `in_year_listing` | BOOLEAN | True, եթե հրապարակումը առկա է ըստ տարիների ցանկում (false՝ գտնվել է միայն ըստ տեսակների/թեմաների ցանկերում կամ մարդահամարի հատոր է)։ |
| `n_items` | INTEGER | Հրապարակման բովանդակության աղյուսակի տողերի (բաժինների) քանակը։ |
| `n_resources` | INTEGER | Հրապարակման ֆայլերի հղումների քանակը։ |
| `file_languages` | VARCHAR[] | Լեզուները (hy/ru/en), որոնցով տրամադրված են ֆայլերը։ |
| `file_formats` | VARCHAR[] | Ֆայլերի ձևաչափերը՝ ըստ կայքի պատկերակների (pdf, word, excel). մարդահամարների հատորների համար՝ ըստ ֆայլի ընդլայնման (pdf, archive)։ |

<a id="registry-publication_themes"></a>

### registry.publication_themes

«Շատը շատին» կապ հրապարակումների և թեմաների միջև։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `pub_id` | INTEGER | Հրապարակում, տե՛ս publications։ |
| `theme_code` | VARCHAR | Թեմա, տե՛ս themes։ |

<a id="registry-publication_items"></a>

### registry.publication_items

Հրապարակման բովանդակության աղյուսակի տողերը (տիտղոսաթերթ, բովանդակություն, գլուխներ և բաժիններ)՝ երեք լեզուներով անվանումներով. մարդահամարների հատորների համար՝ մեկ տող մարդահամարների բաժնի էջի յուրաքանչյուր ֆայլի հղման համար։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `pub_id` | INTEGER | Հրապարակում, տե՛ս publications։ |
| `item_no` | INTEGER | Տողի համարը բովանդակության աղյուսակում (1-ից, կայքի հերթականությամբ)։ |
| `label_hy` | VARCHAR | Բաժնի անվանումը կայքի հայերեն տարբերակից։ |
| `label_ru` | VARCHAR | Բաժնի անվանումը կայքի ռուսերեն տարբերակից. NULL, եթե թարգմանության փոխարեն կայքը ցույց է տալիս հայերեն տեքստ։ |
| `label_en` | VARCHAR | Բաժնի անվանումը կայքի անգլերեն տարբերակից. NULL, եթե թարգմանության փոխարեն կայքը ցույց է տալիս ռուսերեն կամ հայերեն տեքստ։ |
| `section_code` | VARCHAR | Անվանումից առանձնացված բաժնի համարը, օր.՝ '1.2.1'. մարդահամարների հատորների համար՝ աղյուսակի կամ բաժնի համարը ('Աղյուսակ 5.2-1' -> '5.2-1')։ |
| `depth` | INTEGER | Ներդրվածության մակարդակը՝ ըստ section_code-ի (1՝ գլուխ)։ |

<a id="registry-resources"></a>

### registry.resources

Ֆայլերի հղումները հրապարակումների բովանդակության աղյուսակներում՝ մեկ տող (հրապարակում, բաժին, լեզվի սյունակ, հղում) համակցության համար։ Նույն URL-ը կարող է հանդիպել մի քանի տողում։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `resource_id` | INTEGER | Փոխարինող բանալի։ |
| `pub_id` | INTEGER | Հրապարակում, տե՛ս publications։ |
| `item_no` | INTEGER | Բաժին, տե՛ս publication_items։ |
| `link_no` | INTEGER | Հղման հերթական համարը բաժնի տողում։ |
| `lang` | VARCHAR | Հղման լեզվի սյունակը՝ hy, en կամ ru (մարդահամարների հատորներ՝ ֆայլին հղվող էջի լեզվական տարբերակը)։ |
| `url` | VARCHAR | Ֆայլի բացարձակ URL-ը։ |
| `file_name` | VARCHAR | Ֆայլի անունը URL-ից։ |
| `extension` | VARCHAR | Ֆայլի ընդլայնումը URL-ից (փոքրատառ)։ |
| `icon_format` | VARCHAR | Ձևաչափն ըստ կայքի պատկերակի՝ pdf, word, excel (արխիվները նշված են ըստ բովանդակության). մարդահամարների էջերում պատկերակներ չկան՝ ըստ ֆայլի ընդլայնման (pdf, archive)։ |

<a id="registry-downloads"></a>

### registry.downloads

Ներբեռնումների մատյան՝ մեկ տող յուրաքանչյուր եզակի URL-ի համար՝ HTTP արդյունքով և ֆայլի ստուգիչ գումարով։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `url` | VARCHAR | Ֆայլի URL։ Առաջնային բանալի։ |
| `ok` | BOOLEAN | True, եթե ֆայլն ամբողջությամբ ներբեռնվել է։ |
| `http_status` | INTEGER | HTTP պատասխանի կոդը։ |
| `size` | BIGINT | Ֆայլի չափը բայթերով։ |
| `sha256` | VARCHAR | Ներբեռնված ֆայլի SHA-256 ստուգիչ գումարը։ |
| `detected_type` | VARCHAR | Ֆայլի բովանդակությամբ որոշված ձևաչափը (pdf, 7z, zip, rar, doc, docx, xls, xlsx, html, ...)։ |
| `content_type` | VARCHAR | Սերվերի վերադարձրած Content-Type վերնագիրը։ |
| `content_length` | BIGINT | Սերվերի հայտարարած Content-Length-ը։ |
| `last_modified` | VARCHAR | Last-Modified վերնագիրը (օգտակար է աստիճանական թարմացումների համար)։ |
| `etag` | VARCHAR | ETag վերնագիրը։ |
| `fetched_at` | TIMESTAMP | Ներբեռնման ժամանակը (UTC)։ |
| `local_path` | VARCHAR | Պահպանված ֆայլի ուղին՝ տվյալների թղթապանակի նկատմամբ։ |
| `error` | VARCHAR | Սխալի հաղորդագրություն անհաջող ներբեռնումների համար։ |

<a id="registry-files"></a>

### registry.files

Բովանդակային ֆայլեր՝ ներբեռնված ոչ արխիվային ֆայլերը և 7z/zip/rar արխիվներից բացված բոլոր ֆայլերը (ներառյալ ներդրված արխիվները)։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `file_id` | INTEGER | Փոխարինող բանալի։ |
| `url` | VARCHAR | Ներբեռնված ֆայլի URL-ը (արխիվի կամ հենց ֆայլի)։ |
| `member_path` | VARCHAR | Ուղին արխիվի ներսում ('' ուղղակի ներբեռնված ֆայլերի համար, '!'-ն բաժանում է ներդրված արխիվները)։ |
| `file_name` | VARCHAR | Ֆայլի անունը։ |
| `format` | VARCHAR | Ձևաչափն ըստ բովանդակության՝ pdf, doc, docx, xls, xlsx, rtf, ... |
| `size` | BIGINT | Չափը բայթերով։ |
| `sha256` | VARCHAR | Ֆայլի բովանդակության SHA-256-ը. կապ documents/pages/data_tables աղյուսակների հետ։ |
| `local_path` | VARCHAR | Ուղին՝ տվյալների թղթապանակի նկատմամբ։ |

<a id="registry-documents"></a>

### registry.documents

Դուրսբերման արդյունքը յուրաքանչյուր եզակի բովանդակային ֆայլի համար (բանալին՝ SHA-256)։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `sha256` | VARCHAR | Բովանդակության հեշ։ Առաջնային բանալի։ |
| `run_id` | VARCHAR | data/staging-ում դուրսբերման այն գործարկումը, որը ստեղծել է փաստաթղթի էջերն ու աղյուսակները։ |
| `format` | VARCHAR | Մշակված ֆայլի ձևաչափը (հին doc/rtf ֆայլերը նախ փոխարկվում են docx-ի)։ |
| `extractor` | VARCHAR | Օգտագործված գրադարանը՝ pymupdf, openpyxl, xlrd, python-docx։ |
| `extractor_version` | VARCHAR | Դուրսբերման կոդի տարբերակը։ |
| `status` | VARCHAR | ok կամ error։ |
| `error` | VARCHAR | Սխալի հաղորդագրություն, եթե դուրսբերումը ձախողվել է։ |
| `n_pages` | INTEGER | PDF էջերի քանակը։ |
| `n_sheets` | INTEGER | Էլեկտրոնային աղյուսակի թերթերի քանակը։ |
| `n_tables` | INTEGER | Դուրսբերված աղյուսակների քանակը (թերթեր, Word աղյուսակներ, գծավոր PDF աղյուսակներ)։ |
| `n_chars` | BIGINT | Դուրսբերված տեքստի նիշերի ընդհանուր քանակը։ |
| `text_fixes` | INTEGER | Հին կոդավորումներից (ArmSCII-8, cp1251) վերականգնված տեքստային հատվածների քանակը։ |
| `scanned_pages` | INTEGER | PDF էջեր առանց տեքստային շերտի (միայն պատկերներ, OCR չի կատարվել)։ |
| `text_script` | VARCHAR | Տեքստի գերակշռող գիրը՝ hy (հայերեն), ru (կյուրեղագիր), en (լատինատառ), mixed կամ none։ |
| `meta` | JSON | Լրացուցիչ մետատվյալներ (PDF producer, տառատեսակներ և այլն), JSON։ |
| `extracted_at` | TIMESTAMP | Դուրսբերման ժամանակը (UTC)։ |

<a id="registry-data_tables"></a>

### registry.data_tables

Փաստաթղթերում հայտնաբերված աղյուսակներ (էլեկտրոնային աղյուսակների թերթեր, Word աղյուսակներ, գծավոր PDF աղյուսակներ)՝ միայն մետատվյալներ։ Բջիջների բովանդակությունը պահվում է data/staging-ում, թվերը հրապարակվում են շարքերի բազաներում։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `table_id` | BIGINT | Փոխարինող բանալի։ |
| `sha256` | VARCHAR | Ֆայլ, տե՛ս documents։ |
| `table_no` | INTEGER | Աղյուսակի համարը ֆայլում (1-ից)։ |
| `pub_id` | INTEGER | Հրապարակումը, որին պատկանում է ֆայլը (եթե ֆայլը կապված է մի քանիսի հետ՝ այն, որի ամիսը նշված է ֆայլի անվան մեջ, այլապես ամենավաղը)։ |
| `series_code` | VARCHAR | Հրապարակման զեկույցների շարքը։ |
| `template_id` | VARCHAR | Աղյուսակի ձևանմուշ՝ նույն աղյուսակը շարքի տարբեր թողարկումներում, տե՛ս table_templates։ |
| `is_primary` | BOOLEAN | True, եթե աղյուսակը վերցված է հրապարակման տվյալ գրի համար հասանելի լավագույն ձևաչափից (Excel > Word > PDF)՝ այն ձևաչափերից, որոնցում ամենաամբողջականի թվերի առնվազն մեկ երրորդն է. նույն բովանդակությունը այլ ձևաչափերում նշված է false։ |
| `source` | VARCHAR | sheet, docx կամ pdf։ |
| `sheet_name` | VARCHAR | Թերթի անվանումը։ |
| `page_no` | INTEGER | PDF էջը, որում գտնվում է աղյուսակը։ |
| `hidden` | BOOLEAN | Թերթը թաքցված է գրքում։ |
| `n_rows` | INTEGER | Տողերի քանակը։ |
| `n_cols` | INTEGER | Սյունակների քանակը։ |
| `n_cells` | INTEGER | Ոչ դատարկ բջիջների քանակը։ |
| `title` | VARCHAR | Որոշված աղյուսակի վերնագիրը։ |
| `caption` | VARCHAR | Աղյուսակից անմիջապես առաջ գտնվող տեքստը (Word/PDF)։ |
| `unit` | VARCHAR | Որոշված չափման միավորը (օր.՝ 'մլն դրամ', '%')։ |
| `header_text` | VARCHAR | Գլխամասի տողերի տեքստերը (սյունակների վերնագրերը)՝ ' \| '-ով։ |
| `row_labels` | VARCHAR | Կողային սյունակի տողերի անվանումները աղյուսակի հերթականությամբ՝ ' \| '-ով (մինչև 2000 նիշ)։ |
| `n_numbers` | INTEGER | Թվային բջիջների քանակը։ |
| `quality` | VARCHAR | Նորմալացման որակը՝ good (գտնվել են գլխամասը և կողային սյունակը), partial, none (թվային տվյալներ չկան), skipped (ցանցը չափազանց մեծ է)։ |

<a id="registry-table_templates"></a>

### registry.table_templates

Աղյուսակների ձևանմուշներ՝ նույն աղյուսակը շարքի տարբեր թողարկումներում (բանալի՝ շարք, փաստաթղթի գիր, ֆայլի անունից բաժնի կոդ, թերթի անուն, վերնագիր առանց ժամանակաշրջանների և թվերի)։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `template_id` | VARCHAR | Ձևանմուշի նույնացուցիչ (բանալու հեշ)։ |
| `series_code` | VARCHAR | Զեկույցների շարք։ |
| `script` | VARCHAR | Փաստաթղթերի գիրը՝ hy, ru, en, mixed։ |
| `section_key` | VARCHAR | Բաժնի կոդը ֆայլի անունից (sv_09_26a_121.xlsx -> 121)։ |
| `sheet_key` | VARCHAR | Թերթի նորմալացված անունը, եթե այն իմաստալից է (օր.՝ 'table 3')։ |
| `title_norm` | VARCHAR | Աղյուսակի վերնագիրը առանց ժամանակաշրջանների, թվերի և կետադրության։ |
| `example_title` | VARCHAR | Ձևանմուշի ամենաթարմ աղյուսակի վերնագիրը։ |
| `unit` | VARCHAR | Ամենահաճախ հանդիպող չափման միավորը։ |
| `n_tables` | INTEGER | Աղյուսակների քանակը։ |
| `n_primary_tables` | INTEGER | Հիմնական աղյուսակների քանակը (տե՛ս data_tables.is_primary)։ |
| `n_publications` | INTEGER | Այս աղյուսակով հրապարակումների (թողարկումների) քանակը։ |
| `first_period` | DATE | Առաջին թողարկման հաշվետու ժամանակաշրջանի ավարտը։ |
| `last_period` | DATE | Վերջին թողարկման հաշվետու ժամանակաշրջանի ավարտը։ |

<a id="registry-indicators"></a>

### registry.indicators

Շարքերի բազաներում հրապարակված ցուցանիշները (մետատվյալներ և ծածկույթ)՝ պատճենված data/series/*.duckdb-ից։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `series_code` | VARCHAR | Զեկույցների շարք (բազա՝ data/series/<series_code>.duckdb)։ |
| `indicator_code` | VARCHAR | Ցուցանիշի կոդը շարքի բազայում։ |
| `name_hy` | VARCHAR | Ցուցանիշի անվանումը հայերեն։ |
| `name_ru` | VARCHAR | Ցուցանիշի անվանումը ռուսերեն։ |
| `name_en` | VARCHAR | Ցուցանիշի անվանումը անգլերեն։ |
| `unit` | VARCHAR | Չափման միավոր։ |
| `frequency` | VARCHAR | Ժամանակային շարքերի պարբերականությունը։ |
| `dimensions` | VARCHAR[] | Ցուցանիշի չափումները (օր.՝ product, city)։ |
| `n_series` | INTEGER | Ժամանակային շարքերի քանակը (չափումների արժեքների համակցություններ)։ |
| `n_observations` | BIGINT | Արժեքների քանակը (յուրաքանչյուր ժամանակաշրջանի վերջին թողարկումը)։ |
| `first_period` | DATE | Առաջին ժամանակաշրջանի սկիզբը։ |
| `last_period` | DATE | Վերջին ժամանակաշրջանի ավարտը։ |

<a id="registry-build_info"></a>

### registry.build_info

Կառուցման մետատվյալներ՝ կառուցման ժամանակը, կոդի տարբերակները, տողերի քանակը։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `key` | VARCHAR | Հատկության անվանումը։ |
| `value` | VARCHAR | Հատկության արժեքը։ |

## Շարքերի բազաներ `data/series/<code>.duckdb`

### Աղյուսակներ

- [`releases`](#series-releases)
- [`indicators`](#series-indicators)
- [`dimensions`](#series-dimensions)
- [`dimension_values`](#series-dimension_values)
- [`timeseries`](#series-timeseries)
- [`observations`](#series-observations)
- [`indicator_summary`](#series-indicator_summary)
- [`build_info`](#series-build_info)

### Դիտումներ (views)

- `v_series` — Բոլոր շարքերի վերջին արժեքները՝ չափումների անվանումներով — հիմնական մուտքի կետը։
- `v_revisions` — Ժամանակաշրջաններ, որոնց արժեքը տարբերվում է թողարկումների միջև (վերանայումներ)։

<a id="series-releases"></a>

### series.releases

Շարքի թողարկումները (հրապարակումները), որոնք օգտագործվել են որպես աղբյուր։ Յուրաքանչյուր արժեք հղվում է այն թողարկմանը, որից վերցված է։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `pub_id` | INTEGER | Հրապարակման նույնացուցիչը armstat.am-ում (տե՛ս registry.publications)։ |
| `published_date` | DATE | Թողարկման ամսաթիվը։ |
| `period_label` | VARCHAR | Թողարկման հաշվետու ժամանակաշրջանը։ |
| `period_start` | DATE | Հաշվետու ժամանակաշրջանի սկիզբը։ |
| `period_end` | DATE | Հաշվետու ժամանակաշրջանի ավարտը։ |
| `title_hy` | VARCHAR | Վերնագիրը հայերեն։ |
| `title_en` | VARCHAR | Վերնագիրը անգլերեն։ |
| `url` | VARCHAR | Հրապարակման էջը։ |

<a id="series-indicators"></a>

### series.indicators

Շարքի ցուցանիշները (ինչ և ինչպես է չափվում)։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `indicator_code` | VARCHAR | Ցուցանիշի կոդը։ |
| `name_hy` | VARCHAR | Անվանումը հայերեն։ |
| `name_ru` | VARCHAR | Անվանումը ռուսերեն։ |
| `name_en` | VARCHAR | Անվանումը անգլերեն։ |
| `unit` | VARCHAR | Չափման միավորը (percent, index, ...)։ |
| `measure` | VARCHAR | Արժեքի տեսակը՝ մակարդակ, ինդեքս, տոկոսային փոփոխություն բազային ժամանակաշրջանի նկատմամբ։ |
| `frequency` | VARCHAR | Պարբերականությունը՝ monthly, quarterly, annual։ |
| `dimensions` | VARCHAR[] | Ցուցանիշի օգտագործած չափումները։ |
| `description_en` | VARCHAR | Սահմանումը (անգլերեն)։ |

<a id="series-dimensions"></a>

### series.dimensions

Շարքի չափումները (դասակարգումները), օր.՝ product (COICOP), city։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `dimension_code` | VARCHAR | Չափման կոդը։ |
| `name_hy` | VARCHAR | Անվանումը հայերեն։ |
| `name_ru` | VARCHAR | Անվանումը ռուսերեն։ |
| `name_en` | VARCHAR | Անվանումը անգլերեն։ |

<a id="series-dimension_values"></a>

### series.dimension_values

Չափումների արժեքները (դասակարգման տարրեր)՝ երեք լեզուներով անվանումներով։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `dimension_code` | VARCHAR | Չափումը։ |
| `value_code` | VARCHAR | Արժեքի կոդը (օր.՝ COICOP կոդ '01.1')։ |
| `name_hy` | VARCHAR | Անվանումը հայերեն։ |
| `name_ru` | VARCHAR | Անվանումը ռուսերեն։ |
| `name_en` | VARCHAR | Անվանումը անգլերեն։ |
| `parent_code` | VARCHAR | Ծնող արժեքը հիերարխիայում։ |
| `level` | INTEGER | Հիերարխիայի մակարդակը (1՝ վերին)։ |
| `note` | VARCHAR | Նշումներ (օր.՝ ինչպես է ստացվել կոդը)։ |

<a id="series-timeseries"></a>

### series.timeseries

Ժամանակային շարքեր՝ ցուցանիշը չափումների արժեքների մեկ համակցության համար։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `ts_id` | INTEGER | Շարքի նույնացուցիչը։ |
| `indicator_code` | VARCHAR | Ցուցանիշ, տե՛ս indicators։ |
| `dim_key` | VARCHAR | Չափումների արժեքները տեքստով, օր.՝ 'city=yerevan;product=01'։ |
| `dims` | MAP(VARCHAR, VARCHAR) | Չափումների արժեքները MAP-ի տեսքով (dims['product'])։ |
| `frequency` | VARCHAR | Պարբերականությունը։ |
| `first_period` | DATE | Առաջին ժամանակաշրջանի սկիզբը։ |
| `last_period` | DATE | Վերջին ժամանակաշրջանի ավարտը։ |
| `n_periods` | INTEGER | Արժեքներով ժամանակաշրջանների քանակը։ |
| `n_releases` | INTEGER | Թողարկումների քանակը, որոնցից վերցված են արժեքները։ |

<a id="series-observations"></a>

### series.observations

Ժամանակային շարքերի արժեքները՝ մեկ տող (շարք, ժամանակաշրջան, թողարկում) համակցության համար։ Յուրաքանչյուր ժամանակաշրջանի վերջին թողարկումը նշված է is_latest-ով։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `ts_id` | INTEGER | Շարք, տե՛ս timeseries։ |
| `period_type` | VARCHAR | month, quarter, year, ... |
| `period_start` | DATE | Ժամանակաշրջանի սկիզբը։ |
| `period_end` | DATE | Ժամանակաշրջանի ավարտը։ |
| `value` | DOUBLE | Արժեքը։ |
| `pub_id` | INTEGER | Թողարկումը, որից վերցված է արժեքը։ |
| `published_date` | DATE | Այդ թողարկման ամսաթիվը։ |
| `is_latest` | BOOLEAN | True՝ ժամանակաշրջանի ամենաթարմ թողարկման արժեքի համար։ |
| `source_sha256` | VARCHAR | Աղբյուր ֆայլը (registry.files / registry.documents)։ |
| `source_table` | VARCHAR | Աղբյուր աղյուսակը՝ թերթի անունը («թերթ #n», եթե թերթում մի քանի աղյուսակ կա. տողերի և սյունակների համարները հաշվվում են աղյուսակի ներսում) կամ աղյուսակի համարը։ |
| `source_row` | INTEGER | Բջջի տողը աղբյուր աղյուսակում (0-ից)։ |
| `source_col` | INTEGER | Բջջի սյունակը աղբյուր աղյուսակում (0-ից)։ |
| `value_text` | VARCHAR | Արժեքը՝ սկզբնաղբյուրում գրված տեսքով։ |

<a id="series-indicator_summary"></a>

### series.indicator_summary

Ամփոփում ըստ ցուցանիշների, պատճենվում է registry.indicators։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `series_code` | VARCHAR | Զեկույցների շարք (բազա՝ data/series/<series_code>.duckdb)։ |
| `indicator_code` | VARCHAR | Ցուցանիշի կոդը շարքի բազայում։ |
| `name_hy` | VARCHAR | Ցուցանիշի անվանումը հայերեն։ |
| `name_ru` | VARCHAR | Ցուցանիշի անվանումը ռուսերեն։ |
| `name_en` | VARCHAR | Ցուցանիշի անվանումը անգլերեն։ |
| `unit` | VARCHAR | Չափման միավոր։ |
| `frequency` | VARCHAR | Ժամանակային շարքերի պարբերականությունը։ |
| `dimensions` | VARCHAR[] | Ցուցանիշի չափումները (օր.՝ product, city)։ |
| `n_series` | INTEGER | Ժամանակային շարքերի քանակը (չափումների արժեքների համակցություններ)։ |
| `n_observations` | BIGINT | Արժեքների քանակը (յուրաքանչյուր ժամանակաշրջանի վերջին թողարկումը)։ |
| `first_period` | DATE | Առաջին ժամանակաշրջանի սկիզբը։ |
| `last_period` | DATE | Վերջին ժամանակաշրջանի ավարտը։ |

<a id="series-build_info"></a>

### series.build_info

Կառուցման մետատվյալներ՝ կառուցման ժամանակը, կոդի տարբերակները, տողերի քանակը։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `key` | VARCHAR | Հատկության անվանումը։ |
| `value` | VARCHAR | Հատկության արժեքը։ |

## Տարածքային շերտ `data/territories.duckdb`

### Աղյուսակներ

- [`territory_types`](#territories-territory_types)
- [`territories`](#territories-territories)
- [`territory_names`](#territories-territory_names)
- [`territory_links`](#territories-territory_links)
- [`territory_values`](#territories-territory_values)
- [`build_info`](#territories-build_info)

### Դիտումներ (views)

- `v_population` — Յուրաքանչյուր տարածքի բնակչության թվաքանակը (մարդ) բոլոր աղբյուրներից՝ բնակչության տեղեկագիր, 2022թ. մարդահամար, մարզերը թվերով, ըստ տեսակի (մշտական / առկա), սեռի, մասի և ամսաթվի։
- `v_territory_coverage` — Տարածքներն՝ կապված արժեքների քանակով և ժամանակաշրջաններով ըստ աղբյուրի։

<a id="territories-territory_types"></a>

### territories.territory_types

Տեղեկատուի տարածքների տեսակները։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `type` | VARCHAR | country \| capital \| marz \| yerevan_district \| city \| community \| region։ |
| `name_en` | VARCHAR | Տեսակի անվանումը անգլերեն։ |
| `name_hy` | VARCHAR | Տեսակի անվանումը հայերեն։ |
| `name_ru` | VARCHAR | Տեսակի անվանումը ռուսերեն։ |

<a id="territories-territories"></a>

### territories.territories

Տարածքային տեղեկատու (series/territories.toml)՝ երկիրը, Երևանը և 10 մարզերը, Երևանի 12 վարչական շրջանները, 48 այլ քաղաքներ, 37 նախկին տարածաշրջաններ և 70 խոշորացված համայնքներ։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `territory_code` | VARCHAR | Կոդ՝ AM, AM-<մարզ> (ISO 3166-2:AM), <մարզ>.<տեսակ>.<անուն> (AM-AG.city.ashtarak, AM-AG.community.ashtarak, AM-AG.region.ashtarak, AM-ER.district.kentron)։ |
| `type` | VARCHAR | Տարածքի տեսակը (տե՛ս territory_types)։ |
| `parent_code` | VARCHAR | Վերադաս տարածքը՝ մարզը (Երևանի շրջանների համար՝ AM-ER, մարզերի համար՝ AM)։ |
| `marz_code` | VARCHAR | Մարզը (կամ AM-ER), որում գտնվում է տարածքը։ |
| `name_hy` | VARCHAR | Անվանումը հայերեն (ուղղական հոլով, առանց «ք.», «մարզ», «համայնք»)։ |
| `name_ru` | VARCHAR | Անվանումը ռուսերեն։ |
| `name_en` | VARCHAR | Անվանումը անգլերեն։ |
| `iso_code` | VARCHAR | Մարզի ISO 3166-2 կոդը։ |
| `is_marz_center` | BOOLEAN | Քաղաքը մարզկենտրոն է։ |
| `region_code` | VARCHAR | Քաղաք՝ նախկին տարածաշրջանը, որին պատկանել է։ |
| `community_code` | VARCHAR | Քաղաք՝ խոշորացված համայնքը, որի կազմում է (2022թ. մարդահամար)։ |

<a id="territories-territory_names"></a>

### territories.territory_names

Տարածքին համապատասխանեցվող բոլոր անունները՝ անվանումներ, այլ գրելաձևեր, սեռական հոլովի ձևեր։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `territory_code` | VARCHAR | Տարածքի կոդը։ |
| `name` | VARCHAR | Անունը՝ ինչպես գրված է։ |
| `lang` | VARCHAR | Լեզուն՝ hy, ru, en։ |
| `name_key` | VARCHAR | Համեմատման բանալի (փոքրատառ, առանց գծիկների և կետերի)։ |
| `form` | VARCHAR | name \| alt (այլ գրելաձև) \| genitive (ստեղծված սեռական հոլով)։ |

<a id="territories-territory_links"></a>

### territories.territory_links

Շարքերի բազաների չափումների արժեքները՝ կապված տարածքներին (տողեր, քաղաքներ, կոդեր) կամ մասերին (քաղաքային, գյուղական սյունակներ)։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `series_code` | VARCHAR | Շարքի բազան։ |
| `dimension_code` | VARCHAR | Չափումը՝ territory, city, item (տարածքներ), area, variable (մասեր)։ |
| `value_code` | VARCHAR | Արժեքի կոդը շարքի բազայում։ |
| `label` | VARCHAR | Պիտակը՝ ինչպես հրապարակված է։ |
| `territory_code` | VARCHAR | Տարածքի կոդը (NULL՝ մասի համար)։ |
| `area` | VARCHAR | total \| urban \| rural՝ մասերի համար։ |
| `method` | VARCHAR | Կապի եղանակը՝ code, slug, name_hy, name_en, name։ |

<a id="territories-territory_values"></a>

### territories.territory_values

Բոլոր կապված շարքերի վերջին արժեքները՝ տարածք x մաս x ցուցանիշ x ժամանակաշրջան։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `territory_code` | VARCHAR | Տարածքի կոդը։ |
| `area` | VARCHAR | total \| urban \| rural, NULL՝ եթե շարքը մաս չունի։ |
| `series_code` | VARCHAR | Աղբյուր շարքի բազան։ |
| `indicator_code` | VARCHAR | Ցուցանիշը աղբյուր բազայում։ |
| `indicator_name` | VARCHAR | Ցուցանիշի անվանումը (անգլ.)։ |
| `ts_id` | INTEGER | Շարքի նույնացուցիչը աղբյուր բազայում։ |
| `dim_key` | VARCHAR | Շարքի չափումների բանալին աղբյուր բազայում։ |
| `dims` | MAP(VARCHAR, VARCHAR) | Շարքի չափումները (map)։ |
| `unit` | VARCHAR | Շարքի միավորի չափումը (ընդհանուր տեղեկագրեր), այլապես NULL՝ տե՛ս ցուցանիշը։ |
| `period_type` | VARCHAR | Ժամանակաշրջանի տեսակը՝ month, quarter, year, date, ...։ |
| `period_start` | DATE | Ժամանակաշրջանի առաջին օրը։ |
| `period_end` | DATE | Ժամանակաշրջանի վերջին օրը (պաշարի ամսաթիվը)։ |
| `value` | DOUBLE | Արժեքը՝ ինչպես աղբյուր բազայում։ |
| `pub_id` | INTEGER | Հրապարակումը, որից վերցված է արժեքը։ |
| `published_date` | DATE | Հրապարակման ամսաթիվը։ |

<a id="territories-build_info"></a>

### territories.build_info

Կառուցման մետատվյալներ՝ ժամանակ, տողերի քանակ, արժեքներ ըստ աղբյուրի։

| Սյունակ | Տիպ | Նկարագրություն |
|---|---|---|
| `key` | VARCHAR | Բանալի։ |
| `value` | VARCHAR | Արժեք։ |

