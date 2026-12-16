-- Territory layer data/territories.duckdb: one code per territory for all series databases.
--
-- The reference comes from series/territories.toml. Every series database whose rows, cities or
-- territories match the reference gets a table territory_map and a view v_territory_values
-- (armstat.territories.link_series_db); this database collects them: "the population of
-- community X in all sources" is one query on territory_code (view v_population).

CREATE TABLE territory_types (
    type     VARCHAR PRIMARY KEY,
    name_en  VARCHAR,
    name_hy  VARCHAR,
    name_ru  VARCHAR
);

CREATE TABLE territories (
    territory_code  VARCHAR PRIMARY KEY,
    type            VARCHAR,
    parent_code     VARCHAR,
    marz_code       VARCHAR,
    name_hy         VARCHAR,
    name_ru         VARCHAR,
    name_en         VARCHAR,
    iso_code        VARCHAR,
    is_marz_center  BOOLEAN,
    region_code     VARCHAR,
    community_code  VARCHAR
);

CREATE TABLE territory_names (
    territory_code  VARCHAR,
    name            VARCHAR,
    lang            VARCHAR,
    name_key        VARCHAR,
    form            VARCHAR
);

CREATE TABLE territory_links (
    series_code     VARCHAR,
    dimension_code  VARCHAR,
    value_code      VARCHAR,
    label           VARCHAR,
    territory_code  VARCHAR,
    area            VARCHAR,
    method          VARCHAR
);

CREATE TABLE territory_values (
    territory_code  VARCHAR,
    area            VARCHAR,
    series_code     VARCHAR,
    indicator_code  VARCHAR,
    indicator_name  VARCHAR,
    ts_id           INTEGER,
    dim_key         VARCHAR,
    dims            MAP(VARCHAR, VARCHAR),
    unit            VARCHAR,
    period_type     VARCHAR,
    period_start    DATE,
    period_end      DATE,
    value           DOUBLE,
    pub_id          INTEGER,
    published_date  DATE
);

CREATE TABLE build_info (
    key    VARCHAR PRIMARY KEY,
    value  VARCHAR
);

-- Population (number of persons) of every territory from every source, one value per source,
-- territory, kind of population, sex, area and date:
--   population         quarterly bulletin, permanent population, thousand persons -> persons
--                      (all its values are thousands, also where an issue names no unit or "persons")
--   population_census  census 2022 tables 1.1.1 (present) and 1.1.2 (permanent), by sex
--   marzes_in_figures  permanent population of cities as of 1 January
-- The latest release wins. When it gives several values for one date (the bulletin of 1 January
-- 2013 has the date both on the old and on the new census base: Gyumri 145.8 and 121.3 thousand),
-- the value closest to the next date of the same source is taken; n_values tells how many there
-- were. census_base: the census the value is based on - the census itself, for the bulletin 2001
-- before 2013-01-01, 2011 until 2023-10-01 and 2022 from 2024-01-01 (series breaks: the bulletin
-- did not recompute older dates); NULL for marzes_in_figures (each edition recomputes its years).
CREATE VIEW v_population AS
WITH src AS (
    SELECT v.territory_code, v.series_code,
           CASE WHEN v.indicator_code = 'population_present' THEN 'present' ELSE 'permanent' END AS population,
           coalesce(v.dims['sex'], 'total') AS sex,
           v.area, v.period_end AS date,
           round(v.value * CASE WHEN v.series_code = 'population' OR v.unit = 'th_persons' THEN 1000 ELSE 1 END, 3)
               AS value,
           v.pub_id, v.published_date
    FROM territory_values v
    WHERE v.area IN ('total', 'urban', 'rural')
      AND ((v.series_code = 'population' AND v.indicator_code = 'value' AND v.unit IN ('th_persons', 'persons', '-')
            AND v.period_type = 'date')
           OR (v.series_code IN ('population_census', 'marzes_in_figures')
               AND v.indicator_code IN ('population_permanent', 'population_present')))
),
latest AS (  -- the values of the latest release
    SELECT * FROM src
    QUALIFY rank() OVER (PARTITION BY series_code, territory_code, population, sex, area, date
                         ORDER BY published_date DESC NULLS LAST, pub_id DESC) = 1
),
agg AS (
    SELECT series_code, territory_code, population, sex, area, date, mode(value) AS mode_value,
           count(DISTINCT value) AS n_values
    FROM latest GROUP BY ALL
),
nxt AS (
    SELECT *, lead(mode_value) OVER (PARTITION BY series_code, territory_code, population, sex, area
                                     ORDER BY date) AS next_value
    FROM agg
),
chosen AS (
    SELECT l.series_code, l.territory_code, l.population, l.sex, l.area, l.date,
           arg_min(l.value, abs(l.value - coalesce(n.next_value, n.mode_value))) AS value,
           any_value(n.n_values) AS n_values, any_value(l.pub_id) AS pub_id,
           any_value(l.published_date) AS published_date
    FROM latest l JOIN nxt n USING (series_code, territory_code, population, sex, area, date)
    GROUP BY ALL
)
SELECT c.territory_code, t.type AS territory_type, t.name_en, t.name_hy, c.population, c.sex, c.area,
       c.date, c.value, c.series_code AS source,
       CASE c.series_code
           WHEN 'population_census' THEN year(c.date)
           WHEN 'population' THEN CASE WHEN c.date < DATE '2013-01-01' THEN 2001
                                       WHEN c.date < DATE '2024-01-01' THEN 2011 ELSE 2022 END
       END AS census_base,
       c.n_values, c.pub_id, c.published_date
FROM chosen c JOIN territories t USING (territory_code);

-- Territories with the number of linked values by source.
CREATE VIEW v_territory_coverage AS
SELECT t.territory_code, t.type, t.name_en, v.series_code, count(*) AS n_values,
       count(DISTINCT v.indicator_code || coalesce(v.dim_key, '')) AS n_series,
       min(v.period_start) AS first_period, max(v.period_end) AS last_period
FROM territories t JOIN territory_values v USING (territory_code)
GROUP BY ALL;
