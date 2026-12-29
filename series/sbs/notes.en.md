**Source.** *Structural business statistics in the Republic of Armenia*, annual, published since
2025: the first issue has the data of 2023, the next ones those of 2024 and 2025. Six bilingual tables of each
Word file are read (the PDF repeats them). The year is the one in the title of the table.

**Dimension.** `nace`: sections B–N, P, Q, R of NACE Rev. 2 and the divisions S95 and S96. `total`
is the sum of these rows: agriculture (A), public administration (O) and S94 are not covered.

**How to read the values.**

- Labour costs are in thousand AMD, turnover, purchases, stocks, output, value added and
  investments in million AMD.
- `X` ("not applicable") and `…` are not stored. For finance (K) purchases, stocks, the resale margin
  and some investments are not published; S95 and S96 have no investments except the sales proceeds.
- `-` (absent) is stored as 0 with the dash in `value_text`.
- Changes of stocks can be negative.

**Checks.** The sections add up to `total` in every year. Enterprises, turnover and employees equal
those of the `sme` database in every common section, and the `sme` total of enterprises plus K, P,
Q, R and S96 gives the total here (129,646 in 2023; 136,992 in 2024; 144,215 in 2025). Value added equals `sme` in
2024 and 2025 but **not in 2023**: manufacturing is 971,959.8 here and 797,628.0 there. Do not join the two in
one line.

**Oddity of the source.** In 2024 the full-time equivalent exceeds the number of employees in
education (25,409 against 24,005) and in arts (15,077 against 12,871). Kept as published.
