-- Registry database (data/registry.duckdb): the single catalog of publications, report series,
-- files, tables and indicator metadata. It does NOT contain table contents: numbers live in the
-- per-series databases data/series/<code>.duckdb, raw extracted grids in data/staging (Parquet).
--
-- Layers:
--   1. catalog      series, publications, sections (items), file links (resources)
--   2. files        downloads and content files (after unpacking archives)
--   3. tables       extracted documents and tables (metadata only), table templates
--   4. indicators   indicators published by the series databases
-- Descriptions of all tables and columns (EN/RU/HY): sql/dictionary.json.

-- ---------------------------------------------------------------- 1. catalog

CREATE TABLE publication_types (
    type_id      INTEGER PRIMARY KEY,
    name_hy      VARCHAR,
    name_ru      VARCHAR,
    name_en      VARCHAR
);

CREATE TABLE themes (
    theme_code   VARCHAR PRIMARY KEY,
    name_hy      VARCHAR,
    name_ru      VARCHAR,
    name_en      VARCHAR
);

CREATE TABLE series (
    series_code   VARCHAR PRIMARY KEY,
    name_hy       VARCHAR,
    name_ru       VARCHAR,
    name_en       VARCHAR,
    frequency     VARCHAR,
    kind          VARCHAR,
    title_regex   VARCHAR,
    series_db     BOOLEAN,
    note          VARCHAR
);

CREATE TABLE publications (
    pub_id            INTEGER PRIMARY KEY,
    series_code       VARCHAR,
    year              SMALLINT,
    published_date    DATE,
    period_type       VARCHAR,
    period_start      DATE,
    period_end        DATE,
    period_label      VARCHAR,
    type_id           INTEGER,
    title_hy          VARCHAR,
    title_ru          VARCHAR,
    title_en          VARCHAR,
    url_hy            VARCHAR,
    url_ru            VARCHAR,
    url_en            VARCHAR,
    in_year_listing   BOOLEAN,
    n_items           INTEGER,
    n_resources       INTEGER,
    file_languages    VARCHAR[],
    file_formats      VARCHAR[]
);

CREATE TABLE publication_themes (
    pub_id       INTEGER,
    theme_code   VARCHAR,
    PRIMARY KEY (pub_id, theme_code)
);

CREATE TABLE publication_items (
    pub_id        INTEGER,
    item_no       INTEGER,
    label_hy      VARCHAR,
    label_ru      VARCHAR,
    label_en      VARCHAR,
    section_code  VARCHAR,
    depth         INTEGER,
    PRIMARY KEY (pub_id, item_no)
);

CREATE TABLE resources (
    resource_id   INTEGER PRIMARY KEY,
    pub_id        INTEGER,
    item_no       INTEGER,
    link_no       INTEGER,
    lang          VARCHAR,
    url           VARCHAR,
    file_name     VARCHAR,
    extension     VARCHAR,
    icon_format   VARCHAR
);

-- ---------------------------------------------------------------- 2. files

CREATE TABLE downloads (
    url             VARCHAR PRIMARY KEY,
    ok              BOOLEAN,
    http_status     INTEGER,
    size            BIGINT,
    sha256          VARCHAR,
    detected_type   VARCHAR,
    content_type    VARCHAR,
    content_length  BIGINT,
    last_modified   VARCHAR,
    etag            VARCHAR,
    fetched_at      TIMESTAMP,
    local_path      VARCHAR,
    error           VARCHAR
);

CREATE TABLE files (
    file_id       INTEGER PRIMARY KEY,
    url           VARCHAR,
    member_path   VARCHAR,
    file_name     VARCHAR,
    format        VARCHAR,
    size          BIGINT,
    sha256        VARCHAR,
    local_path    VARCHAR
);

-- ---------------------------------------------------------------- 3. tables

CREATE TABLE documents (
    sha256             VARCHAR PRIMARY KEY,
    run_id             VARCHAR,
    format             VARCHAR,
    extractor          VARCHAR,
    extractor_version  VARCHAR,
    status             VARCHAR,
    error              VARCHAR,
    n_pages            INTEGER,
    n_sheets           INTEGER,
    n_tables           INTEGER,
    n_chars            BIGINT,
    text_fixes         INTEGER,
    scanned_pages      INTEGER,
    text_script        VARCHAR,
    meta               JSON,
    extracted_at       TIMESTAMP
);

CREATE TABLE data_tables (
    table_id         BIGINT PRIMARY KEY,
    sha256           VARCHAR,
    table_no         INTEGER,
    pub_id           INTEGER,
    series_code      VARCHAR,
    template_id      VARCHAR,
    is_primary       BOOLEAN,
    source           VARCHAR,
    sheet_name       VARCHAR,
    page_no          INTEGER,
    hidden           BOOLEAN,
    n_rows           INTEGER,
    n_cols           INTEGER,
    n_cells          INTEGER,
    title            VARCHAR,
    caption          VARCHAR,
    unit             VARCHAR,
    header_text      VARCHAR,
    row_labels       VARCHAR,
    n_numbers        INTEGER,
    quality          VARCHAR
);

CREATE TABLE table_templates (
    template_id       VARCHAR PRIMARY KEY,
    series_code       VARCHAR,
    script            VARCHAR,
    section_key       VARCHAR,
    sheet_key         VARCHAR,
    title_norm        VARCHAR,
    example_title     VARCHAR,
    unit              VARCHAR,
    n_tables          INTEGER,
    n_primary_tables  INTEGER,
    n_publications    INTEGER,
    first_period      DATE,
    last_period       DATE
);

-- ---------------------------------------------------------------- 4. indicators

CREATE TABLE indicators (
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
    last_period     DATE,
    PRIMARY KEY (series_code, indicator_code)
);

CREATE TABLE build_info (
    key    VARCHAR PRIMARY KEY,
    value  VARCHAR
);
