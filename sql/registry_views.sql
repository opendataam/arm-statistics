-- Registry views. They contain no data of their own and are recreated on every build.

-- Every content file of every publication, with series, section label and extraction status.
CREATE OR REPLACE VIEW v_publication_files AS
SELECT
    p.pub_id,
    p.series_code,
    p.year,
    p.published_date,
    p.period_label,
    p.title_en,
    p.title_ru,
    p.title_hy,
    r.resource_id,
    r.item_no,
    i.section_code AS item_section_code,
    i.label_en     AS item_label_en,
    i.label_ru     AS item_label_ru,
    i.label_hy     AS item_label_hy,
    r.lang,
    r.url,
    r.icon_format,
    d.ok           AS downloaded,
    f.file_id,
    f.member_path,
    f.file_name,
    f.format,
    f.size,
    f.sha256,
    doc.status     AS extraction_status,
    doc.n_pages,
    doc.n_sheets,
    doc.n_tables,
    doc.text_script
FROM publications p
JOIN resources r USING (pub_id)
LEFT JOIN publication_items i ON i.pub_id = r.pub_id AND i.item_no = r.item_no
LEFT JOIN downloads d ON d.url = r.url
LEFT JOIN files f ON f.url = r.url
LEFT JOIN documents doc ON doc.sha256 = f.sha256;

-- Tables with their publication, series and template.
CREATE OR REPLACE VIEW v_tables AS
SELECT
    t.table_id,
    t.series_code,
    s.name_en          AS series_name_en,
    t.pub_id,
    p.period_label,
    p.period_end,
    p.published_date,
    p.title_en         AS publication_title_en,
    t.template_id,
    t.is_primary,
    tt.section_key,
    tt.sheet_key,
    tt.example_title   AS template_title,
    t.sha256,
    t.table_no,
    t.source,
    t.sheet_name,
    t.page_no,
    t.title,
    t.unit,
    t.header_text,
    t.row_labels,
    t.n_rows,
    t.n_cols,
    t.n_numbers,
    t.quality
FROM data_tables t
LEFT JOIN publications p USING (pub_id)
LEFT JOIN series s ON s.series_code = t.series_code
LEFT JOIN table_templates tt USING (template_id);

-- Coverage of each series by year: publications, available formats, extracted tables.
CREATE OR REPLACE VIEW v_series_coverage AS
SELECT
    p.series_code,
    s.name_en AS series_name_en,
    p.year,
    count(DISTINCT p.pub_id)                                         AS n_publications,
    count(DISTINCT p.pub_id) FILTER (WHERE 'excel' = ANY(p.file_formats)) AS n_with_excel,
    count(DISTINCT p.pub_id) FILTER (WHERE 'word' = ANY(p.file_formats))  AS n_with_word,
    count(DISTINCT p.pub_id) FILTER (WHERE 'pdf' = ANY(p.file_formats))   AS n_with_pdf,
    coalesce(sum(tc.n_tables), 0)                                    AS n_tables
FROM publications p
JOIN series s USING (series_code)
LEFT JOIN (SELECT pub_id, count(*) AS n_tables FROM data_tables GROUP BY pub_id) tc USING (pub_id)
GROUP BY ALL;

-- Files from Word/Excel archives matched to the publication section whose PDF has the same base
-- name (e.g. sv_09_26a_121.xlsx in the Excel archive <-> section 1.2.1 sv_09_26a_121.pdf).
CREATE OR REPLACE VIEW v_archive_members AS
WITH members AS (
    SELECT DISTINCT f.file_id, f.url AS archive_url, f.member_path, f.file_name, f.format, f.sha256,
           r.pub_id,
           lower(regexp_replace(f.file_name, '\.[^.]+$', '')) AS stem
    FROM files f
    JOIN resources r ON r.url = f.url
    WHERE f.member_path <> ''
),
section_files AS (
    SELECT DISTINCT pub_id, item_no, lower(regexp_replace(file_name, '\.[^.]+$', '')) AS stem
    FROM resources WHERE extension = 'pdf'
)
SELECT m.file_id, m.pub_id, m.archive_url, m.member_path, m.file_name, m.format, m.sha256,
       s.item_no      AS matched_item_no,
       i.section_code,
       i.label_hy, i.label_ru, i.label_en
FROM members m
LEFT JOIN section_files s ON s.pub_id = m.pub_id AND s.stem = m.stem
LEFT JOIN publication_items i ON i.pub_id = s.pub_id AND i.item_no = s.item_no;

-- Indicators with series names.
CREATE OR REPLACE VIEW v_indicators AS
SELECT s.name_en AS series_name_en, i.*
FROM indicators i JOIN series s USING (series_code);
