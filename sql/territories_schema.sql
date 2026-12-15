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
-- territory, kind of population, sex, area and date (the latest release wins):
--   population         quarterly bulletin, permanent population, thousand persons -> persons
--                      (all its values are thousands, also where an issue names no unit or "persons")
--   population_census  census 2022 tables 1.1.1 (present) and 1.1.2 (permanent), by sex
--   marzes_in_figures  permanent population of cities as of 1 January
CREATE VIEW v_population AS
WITH src AS (
    SELECT v.territory_code, v.series_code,
           CASE WHEN v.indicator_code = 'population_present' THEN 'present' ELSE 'permanent' END AS population,
           coalesce(v.dims['sex'], 'total') AS sex,
           v.area, v.period_type, v.period_end AS date,
           -- the bulletin publishes thousands throughout; a few issues name no unit or "persons"
           round(v.value * CASE WHEN v.series_code = 'population' OR v.unit = 'th_persons' THEN 1000 ELSE 1 END, 3)
               AS value,
           v.pub_id, v.published_date, v.ts_id
    FROM territory_values v
    WHERE v.area IN ('total', 'urban', 'rural')
      AND ((v.series_code = 'population' AND v.indicator_code = 'value' AND v.unit IN ('th_persons', 'persons', '-')
            AND v.period_type = 'date')
           OR (v.series_code IN ('population_census', 'marzes_in_figures')
               AND v.indicator_code IN ('population_permanent', 'population_present')))
)
SELECT s.territory_code, t.type AS territory_type, t.name_en, t.name_hy, s.population, s.sex, s.area,
       s.date, s.value, s.series_code AS source, s.pub_id, s.published_date
FROM src s JOIN territories t USING (territory_code)
QUALIFY row_number() OVER (PARTITION BY s.series_code, s.territory_code, s.population, s.sex, s.area, s.date
                           ORDER BY s.published_date DESC NULLS LAST, s.pub_id DESC, s.ts_id) = 1;

-- Territories with the number of linked values by source.
CREATE VIEW v_territory_coverage AS
SELECT t.territory_code, t.type, t.name_en, v.series_code, count(*) AS n_values,
       count(DISTINCT v.indicator_code || coalesce(v.dim_key, '')) AS n_series,
       min(v.period_start) AS first_period, max(v.period_end) AS last_period
FROM territories t JOIN territory_values v USING (territory_code)
GROUP BY ALL;
