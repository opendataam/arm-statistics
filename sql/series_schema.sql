-- Time-series database of one report series (data/series/<code>.duckdb).
--
-- A time series = indicator + a combination of dimension values (e.g. CPI, % change on the
-- same month of the previous year, product = "01 Food", city = "Yerevan"). Every value keeps
-- its source: the release (publication) it was taken from and the table cell.
-- Each period may be published by several releases (revisions); `is_latest` marks the value
-- of the most recent release, and the view v_series shows only those values.

CREATE TABLE releases (
    pub_id          INTEGER PRIMARY KEY,
    published_date  DATE,
    period_label    VARCHAR,
    period_start    DATE,
    period_end      DATE,
    title_hy        VARCHAR,
    title_en        VARCHAR,
    url             VARCHAR
);

CREATE TABLE indicators (
    indicator_code  VARCHAR PRIMARY KEY,
    name_hy         VARCHAR,
    name_ru         VARCHAR,
    name_en         VARCHAR,
    unit            VARCHAR,
    measure         VARCHAR,
    frequency       VARCHAR,
    dimensions      VARCHAR[],
    description_en  VARCHAR
);

CREATE TABLE dimensions (
    dimension_code  VARCHAR PRIMARY KEY,
    name_hy         VARCHAR,
    name_ru         VARCHAR,
    name_en         VARCHAR
);

CREATE TABLE dimension_values (
    dimension_code  VARCHAR,
    value_code      VARCHAR,
    name_hy         VARCHAR,
    name_ru         VARCHAR,
    name_en         VARCHAR,
    parent_code     VARCHAR,
    level           INTEGER,
    note            VARCHAR,
    PRIMARY KEY (dimension_code, value_code)
);

CREATE TABLE timeseries (
    ts_id           INTEGER PRIMARY KEY,
    indicator_code  VARCHAR,
    dim_key         VARCHAR,
    dims            MAP(VARCHAR, VARCHAR),
    frequency       VARCHAR,
    first_period    DATE,
    last_period     DATE,
    n_periods       INTEGER,
    n_releases      INTEGER
);

CREATE TABLE observations (
    ts_id           INTEGER,
    period_type     VARCHAR,
    period_start    DATE,
    period_end      DATE,
    value           DOUBLE,
    pub_id          INTEGER,
    published_date  DATE,
    is_latest       BOOLEAN,
    source_sha256   VARCHAR,
    source_table    VARCHAR,
    source_row      INTEGER,
    source_col      INTEGER,
    value_text      VARCHAR
);

-- one row per indicator, copied into the registry (registry.indicators)
CREATE TABLE indicator_summary (
    series_code     VARCHAR,
    indicator_code  VARCHAR,
    name_hy         VARCHAR,
    name_ru         VARCHAR,
    name_en         VARCHAR,
    unit            VARCHAR,
    frequency       VARCHAR,
    dimensions      VARCHAR[],
    n_series        INTEGER,
    n_observations  BIGINT,
    first_period    DATE,
    last_period     DATE
);

CREATE TABLE build_info (
    key    VARCHAR PRIMARY KEY,
    value  VARCHAR
);
