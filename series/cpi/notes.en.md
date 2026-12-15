**Source.** Monthly statistical bulletin *Consumer price index in the Republic of Armenia*
(about 266 issues from 2000). Values are taken from the Excel workbooks published since
December 2009: Armenian only until early 2019, Armenian and English since March 2019.
Earlier issues (PDF only) are not yet included.

**Layouts.** The workbook structure changed several times:

| Period | Layout | Products |
|---|---|---|
| 2009–2016 | sheets `1-1,1-2`, `1-5,1-6`, ... two lines per item, footnotes define each line | national "10 enlarged groups" and detailed items without codes |
| 2017–2018 | transitional tables `ԱՂՅՈՒՍԱԿ 1…13` | COICOP divisions and national items |
| 2019– | `TABLE 1…10` / `ԱՂՅՈՒՍԱԿ 1…10` | COICOP codes up to 4 levels |

The builder does not depend on sheet positions: the measure of each table line is read from the
footnotes ("Առաջին տողով …", "Երկրորդ տողով …") or from the table title, periods from the
column headers. In the 2009–2016 workbooks a table holds several **blocks of columns** separated
by an empty column, each with its own measures: e.g. "December of the previous year = 100" and
the months (second line: change on the previous month), then the same months again (first line:
cumulative change on the same period of the previous year, second line: change on the same month
of the previous year). A footnote applies to the block whose marker ("*)", "**)") stands right of
it; a block without a marker is an index whose first column is its base ("2005" or "December" =
100). Columns that state their comparison ("January–February | 2009 January–February | compared",
"March | 2009 December compared") get that measure and period: the compared period is the one in
the genitive, the target year follows it. The second line of an item may continue its name
("food products" / "(including alcoholic beverages and tobacco)"): the continuation is part of the
name, also when it stands on a row without numbers. Tables of 2019+ that stack two sub-tables
take the measure of each from its heading row ("(percentage change over the previous month)").
All values are stored in a canonical form: percent changes for `cpi_mom`,
`cpi_yoy`, `cpi_ytd_yoy`, `cpi_q_*`; index numbers for `cpi_dec_index` and `cpi_index`.

**Products.** Rows with a COICOP code (`01.1.1 Bread and cereals`) keep the code. National
aggregates without code are mapped by `series/cpi/products.csv` (`00` = all items, `goods`,
`food`, `food_alc_tob`, `nonfood`, `services`; `food` of the 2009–2016 tables excludes, `food_alc_tob`
includes alcoholic beverages and tobacco). Other uncoded items get a code derived from the
label (`hy:xxxxxxxx`); extend `products.csv` to link them to COICOP and make their series longer.

**Revisions.** Each monthly issue repeats all months of the current year. Every value is kept
with its release (`observations.pub_id`); `v_series` shows the latest one, `v_revisions` the
periods whose value changed between releases.

**Checks.** December values of `cpi_yoy` equal `cpi_dec_index − 100` for every year
2009–2025 (both are December-on-December inflation), e.g. 2010: 9.4, 2015: −0.1, 2022: 8.3,
2023: −0.6. December values of `cpi_ytd_yoy` equal the published average annual inflation (2009:
3.4, 2011: 7.7, 2016: −1.4, 2021: 7.2). When several cells give different values for the same
series, period and release, the database keeps one of them; `build_info` counts such cases
(`stats.conflicting_values`, ≈15,000 of 2.9 million values, mostly tables of 2017–2018 and the
detailed tables of the 2009–2016 workbooks).

**Not included yet.** Table 9 (indices with weights, rows = months), Table 10 (owner-occupied
housing) and the price tables in drams.
