# Серии отчётов

_Сгенерировано командой `armstat docs` из `sql/dictionary.json`, файлов схем и баз данных. Не редактируйте вручную._

Каждая публикация относится к серии отчётов (правила: `series/series.toml`). Для серий с отметкой «база» строится отдельная база временных рядов `data/series/<code>.duckdb`.

| Код | Название | Периодичность | Вид | Публикаций | Годы | С Excel | Повторяющихся таблиц¹ | База |
|---|---|---|---|---|---|---|---|---|
| `sv` | Социально-экономическое положение Республики Армения | monthly | bulletin | 323 | 2000–2026 | 137 | 9,762 | [`sv`](../../series/sv/README.ru.md) |
| `ind_commodities` | Выпуск основных видов продукции в промышленных организациях (в натуральном выражении) | monthly | bulletin | 281 | 2002–2026 | 121 | 34 | [`ind_commodities`](../../series/ind_commodities/README.ru.md) |
| `cpi` | Индекс потребительских цен в Республике Армения | monthly | bulletin | 266 | 2000–2026 | 129 | 232 | [`cpi`](../../series/cpi/README.ru.md) |
| `ind_nace2` | Основные показатели промышленных организаций по видам деятельности (2 знака) | monthly | bulletin | 210 | 2002–2026 | 36 | 44 | [`ind_nace2`](../../series/ind_nace2/README.ru.md) |
| `ind_nace2_marz` | Основные показатели промышленных организаций по видам деятельности (2 знака), по марзам | semiannual | bulletin | 95 | 2002–2026 | 9 | 132 | [`ind_nace2_marz`](../../series/ind_nace2_marz/README.ru.md) |
| `fsp` | Продовольственная безопасность и бедность | quarterly | bulletin | 94 | 2002–2026 | 18 | 479 | [`fsp`](../../series/fsp/README.ru.md) |
| `population` | Численность постоянного населения Республики Армения | quarterly | bulletin | 88 | 2005–2026 | 43 | 36 | [`population`](../../series/population/README.ru.md) |
| `ind_size` | Основные показатели промышленных организаций по размерам (численности работников) | annual | bulletin | 80 | 2002–2026 | 5 | 38 | [`ind_size`](../../series/ind_size/README.ru.md) |
| `construction` | Строительство в Республике Армения | monthly | bulletin | 79 | 2001–2026 | 37 | 31 | [`construction`](../../series/construction/README.ru.md) |
| `other` | Прочие публикации | irregular | other | 75 | 1999–2023 | 1 | 13 |  |
| `ind_nace5` | Основные показатели промышленных организаций по видам деятельности (5 знаков) | quarterly | bulletin | 64 | 2002–2026 | 17 | 16 | [`ind_nace5`](../../series/ind_nace5/README.ru.md) |
| `foreign_trade` | Внешняя торговля Республики Армения | monthly | bulletin | 55 | 2001–2018 | 10 | 109 |  |
| `external_sector` | Платёжный баланс и внешние счета Республики Армения | annual | handbook | 29 | 2001–2017 | 0 | 35 |  |
| `national_accounts` | Национальные счета Армении | annual | handbook | 28 | 1997–2025 | 10 | 271 |  |
| `housing` | Жилищный фонд и коммунальное хозяйство Республики Армения | annual | handbook | 27 | 1999–2026 | 7 | 497 |  |
| `social_situation` | Социальное положение Республики Армения | annual | handbook | 27 | 2001–2026 | 6 | 2,484 |  |
| `environment` | Окружающая среда и природные ресурсы в Республике Армения | annual | handbook | 26 | 2001–2026 | 10 | 744 |  |
| `finance_statistics` | Статистика финансов Армении | annual | handbook | 26 | 2000–2025 | 10 | 37 |  |
| `prices_handbook` | Цены и индексы цен в Республике Армения | annual | handbook | 26 | 2003–2026 | 11 | 175 |  |
| `social_snapshot_poverty` | Социальная картина и бедность в Армении | annual | handbook | 26 | 1999–2025 | 0 | 507 |  |
| `catalogue` | Каталог статистических публикаций | annual | catalogue | 25 | 2002–2026 | 0 | 19 |  |
| `armenia_in_figures` | Армения в цифрах | annual | handbook | 24 | 2002–2025 | 10 | 398 |  |
| `marzes_in_figures` | Марзы Республики Армения и город Ереван в цифрах | annual | handbook | 24 | 2000–2025 | 10 | 597 |  |
| `labour_market` | Рынок труда в Армении | annual | handbook | 23 | 2004–2025 | 2 | 443 |  |
| `women_men` | Женщины и мужчины Армении | annual | handbook | 23 | 2000–2025 | 8 | 360 |  |
| `demographic_handbook` | Демографический сборник Армении | annual | handbook | 22 | 2005–2025 | 1 | 257 |  |
| `livestock_census` | Итоги сплошного учёта скота | annual | census | 22 | 2006–2026 | 12 | 8 |  |
| `agri_realization` | Реализация (использование) сельскохозяйственной продукции крестьянскими хозяйствами | annual | bulletin | 21 | 2006–2026 | 11 | 25 | [`agri_realization`](../../series/agri_realization/README.ru.md) |
| `crop_harvest` | Посевные площади, валовой сбор и средняя урожайность сельскохозяйственных культур | annual | bulletin | 21 | 2006–2026 | 10 | 104 | [`crop_harvest`](../../series/crop_harvest/README.ru.md) |
| `sown_area_census` | Итоги учёта посевных площадей сельскохозяйственных культур | annual | census | 21 | 2006–2026 | 12 | 8 |  |
| `agri_machinery` | Наличие и исправность сельскохозяйственной техники | annual | bulletin | 13 | 2006–2018 | 3 | 15 | [`agri_machinery`](../../series/agri_machinery/README.ru.md) |
| `agri_census_2014` | Основные итоги сельскохозяйственной переписи Республики Армения 2014 года | irregular | census | 12 | 2016–2016 | 12 | 11 |  |
| `dhs` | Медико-демографическое обследование Армении | irregular | survey | 11 | 2000–2017 | 0 | 2 |  |
| `environmental_statistics` | Экологическая статистика Армении | annual | handbook | 9 | 2013–2021 | 6 | 47 |  |
| `migration` | Миграционная картина Республики Армения | annual | handbook | 9 | 2019–2026 | 0 | 43 |  |
| `statistics_for_schools` | Статистика для школ | annual | handbook | 9 | 2017–2025 | 0 | 43 |  |
| `sme` | Малое и среднее предпринимательство в Республике Армения | annual | handbook | 8 | 2018–2025 | 2 | 88 |  |
| `transport` | Транспорт и связь Республики Армения | irregular | handbook | 5 | 2000–2014 | 1 | 0 |  |
| `agriculture` | Сельское хозяйство Республики Армения | irregular | handbook | 4 | 2001–2016 | 1 | 0 |  |
| `industry_handbook` | Промышленность Республики Армения | irregular | handbook | 4 | 1999–2014 | 1 | 0 |  |
| `trade_services` | Торговля и услуги Республики Армения | irregular | handbook | 3 | 2007–2017 | 1 | 0 |  |
| `sbs` | Структурная статистика предприятий Республики Армения | annual | handbook | 2 | 2025–2025 | 0 | 0 |  |

¹ Шаблоны таблиц, встречающиеся минимум в 3 выпусках (только основной формат).
