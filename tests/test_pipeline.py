"""End-to-end test of unpack → extract → registry build on a tiny synthetic data directory."""

import hashlib
import json
from pathlib import Path

import duckdb
import openpyxl

from armstat.config import Paths
from armstat.db.registry import build_registry
from armstat.extract.run import extract_all
from armstat.unpack import unpack_all


def _jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def _make_workbook(path: Path) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "1.1"
    ws.append(["1.1 Consumer price index"])
    ws.append(["%"])
    ws.append([None, 2024, 2025])
    ws.append(["Total", 101.5, 103.2])
    ws.append(["including:"])
    ws.append(["Food", 102.0, 104.1])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def test_pipeline(tmp_path: Path):
    paths = Paths(tmp_path)
    url = "https://armstat.am/file/article/cpi_test.xlsx"
    local = paths.raw_files / "file/article/cpi_test.xlsx"
    _make_workbook(local)
    sha = hashlib.sha256(local.read_bytes()).hexdigest()

    _jsonl(paths.catalog / "types.jsonl", [{"type_id": 7, "name_en": "Informational monthly report",
                                             "name_ru": "Ежемесячный доклад", "name_hy": "Ամսական զեկույց"}])
    _jsonl(paths.catalog / "themes.jsonl", [{"theme_code": "pri", "name_en": "Prices"}])
    _jsonl(paths.catalog / "publications.jsonl", [{
        "pub_id": 1, "year": 2025, "published_date": "2025-02-10", "type_id": 7,
        "title_en": "Consumer price index in the Republic of Armenia in January of 2025",
        "title_ru": "ИПЦ тест", "title_hy": "ՍԳԻ թեստ"}])
    _jsonl(paths.catalog / "publication_themes.jsonl", [{"pub_id": 1, "theme_code": "pri"}])
    _jsonl(paths.catalog / "items.jsonl", [
        {"pub_id": 1, "item_no": 1, "label_en": "", "label_ru": "", "label_hy": ""},
        {"pub_id": 1, "item_no": 2, "label_en": "1.2.1. Industry", "label_ru": "1.2.1. Промышленность",
         "label_hy": "1.2.1. Արդյունաբերություն"}])
    _jsonl(paths.catalog / "resources.jsonl", [
        {"pub_id": 1, "item_no": 1, "link_no": 1, "lang": "hy", "url": url, "icon": "excel.gif",
         "icon_format": "excel"},
        {"pub_id": 1, "item_no": 1, "link_no": 2, "lang": "en", "url": url, "icon": "excel.gif",
         "icon_format": "excel"}])
    _jsonl(paths.catalog / "downloads.jsonl", [{
        "url": url, "ok": True, "http_status": 200, "size": local.stat().st_size, "sha256": sha,
        "detected_type": "xlsx", "local_path": str(local.relative_to(tmp_path)),
        "fetched_at": "2025-02-10T00:00:00+00:00"}])

    assert unpack_all(paths)["content_files"] == 1
    res = extract_all(paths, workers=1)
    assert res["processed"] == 1
    # second run is incremental
    assert extract_all(paths, workers=1)["processed"] == 0
    stats = build_registry(paths)
    assert stats["publications"] == 1
    assert stats["data_tables"] == 1
    assert stats["table_templates"] == 1

    con = duckdb.connect(str(paths.registry), read_only=True)
    assert con.execute("SELECT series_code, period_type, period_label FROM publications").fetchone() == \
        ("cpi", "month", "2025-01")
    row = con.execute("SELECT series_code, title, unit, header_text, row_labels, n_numbers FROM data_tables").fetchone()
    assert row == ("cpi", "1.1 Consumer price index", "%", "2024 | 2025", "Total | including: | Food", 6)
    assert con.execute("SELECT section_code, depth FROM publication_items WHERE item_no = 2").fetchone() == \
        ("1.2.1", 3)
    assert con.execute("SELECT file_languages FROM publications").fetchone()[0] == ["en", "hy"]
    assert con.execute("SELECT text_script FROM documents").fetchone()[0] == "en"
    comment = con.execute(
        "SELECT comment FROM duckdb_columns() WHERE table_name = 'data_tables' AND column_name = 'n_numbers'"
    ).fetchone()[0]
    assert comment == "Number of numeric cells."
    con.close()


def test_primary_format_needs_numbers(tmp_path: Path):
    """An Excel file with a fraction of the numbers of the Word file of the same issue (one section,
    or a cover sheet) does not make the Word tables secondary."""
    import docx

    paths = Paths(tmp_path)
    files = {"cover.xlsx": paths.raw_files / "file/article/cover.xlsx",
             "tables.docx": paths.raw_files / "file/article/tables.docx"}
    wb = openpyxl.Workbook()
    wb.active.append(["Consumer price index"])
    wb.active.append(["Total", 101.5])
    files["cover.xlsx"].parent.mkdir(parents=True, exist_ok=True)
    wb.save(files["cover.xlsx"])
    doc = docx.Document()
    doc.add_paragraph("Consumer price index by products")
    table = doc.add_table(rows=4, cols=3)
    for i, row in enumerate([["", "2024", "2025"], ["Total", "101.5", "103.2"], ["Food", "102.0", "104.1"],
                             ["Services", "100.4", "101.9"]]):
        for k, text in enumerate(row):
            table.cell(i, k).text = text
    doc.save(files["tables.docx"])

    _jsonl(paths.catalog / "types.jsonl", [{"type_id": 7, "name_en": "Informational monthly report"}])
    _jsonl(paths.catalog / "themes.jsonl", [{"theme_code": "pri", "name_en": "Prices"}])
    _jsonl(paths.catalog / "publications.jsonl", [{
        "pub_id": 1, "year": 2025, "published_date": "2025-02-10", "type_id": 7,
        "title_en": "Consumer price index in the Republic of Armenia in January of 2025"}])
    _jsonl(paths.catalog / "publication_themes.jsonl", [{"pub_id": 1, "theme_code": "pri"}])
    _jsonl(paths.catalog / "items.jsonl", [{"pub_id": 1, "item_no": 1, "label_en": ""}])
    urls = {name: f"https://armstat.am/file/article/{name}" for name in files}
    _jsonl(paths.catalog / "resources.jsonl", [
        {"pub_id": 1, "item_no": 1, "link_no": i, "lang": "en", "url": urls[name]}
        for i, name in enumerate(files, start=1)])
    _jsonl(paths.catalog / "downloads.jsonl", [{
        "url": urls[name], "ok": True, "http_status": 200, "size": local.stat().st_size,
        "sha256": hashlib.sha256(local.read_bytes()).hexdigest(), "detected_type": name.rsplit(".", 1)[1],
        "local_path": str(local.relative_to(tmp_path)), "fetched_at": "2025-02-10T00:00:00+00:00"}
        for name, local in files.items()])

    unpack_all(paths)
    extract_all(paths, workers=1)
    build_registry(paths)
    con = duckdb.connect(str(paths.registry), read_only=True)
    rows = con.execute("""
        SELECT d.format, t.n_numbers >= 6, t.is_primary FROM data_tables t JOIN documents d USING (sha256)
        ORDER BY d.format""").fetchall()
    con.close()
    assert rows == [("docx", True, True), ("xlsx", False, False)]


def test_a_file_linked_from_two_issues_belongs_to_the_month_in_its_name(tmp_path: Path):
    """The page of May 2014 links to the archive of June by mistake; a name without a month leaves the
    file with the earliest issue."""
    paths = Paths(tmp_path)
    names = ["sv_06_2014a.xlsx", "sv_05_14a_01.xlsx", "tables.xlsx"]
    links, downloads = [], []
    for i, name in enumerate(names, start=1):
        local, url = paths.raw_files / "file/article" / name, f"https://armstat.am/file/article/{name}"
        wb = openpyxl.Workbook()
        wb.active.append([f"Table {i}", 2014])
        wb.active.append(["Total", 100 + i])
        local.parent.mkdir(parents=True, exist_ok=True)
        wb.save(local)
        links += [{"pub_id": p, "item_no": 1, "link_no": i, "lang": "hy", "url": url} for p in (1560, 1571)]
        downloads.append({"url": url, "ok": True, "http_status": 200, "size": local.stat().st_size,
                          "sha256": hashlib.sha256(local.read_bytes()).hexdigest(), "detected_type": "xlsx",
                          "local_path": str(local.relative_to(tmp_path)), "fetched_at": "2014-08-01T00:00:00+00:00"})
    _jsonl(paths.catalog / "types.jsonl", [{"type_id": 7, "name_en": "Informational monthly report"}])
    _jsonl(paths.catalog / "themes.jsonl", [{"theme_code": "gen", "name_en": "General"}])
    _jsonl(paths.catalog / "publications.jsonl", [
        {"pub_id": p, "year": 2014, "published_date": d, "type_id": 7,
         "title_en": f"Socio-Economic Situation of RA, January-{m} 2014 (Armenian, Russian)"}
        for p, d, m in ((1560, "2014-06-30", "May"), (1571, "2014-07-31", "June"))])
    _jsonl(paths.catalog / "publication_themes.jsonl", [{"pub_id": p, "theme_code": "gen"} for p in (1560, 1571)])
    _jsonl(paths.catalog / "items.jsonl", [{"pub_id": p, "item_no": 1, "label_en": ""} for p in (1560, 1571)])
    _jsonl(paths.catalog / "resources.jsonl", links)
    _jsonl(paths.catalog / "downloads.jsonl", downloads)

    unpack_all(paths)
    extract_all(paths, workers=1)
    build_registry(paths)
    con = duckdb.connect(str(paths.registry), read_only=True)
    rows = con.execute("SELECT DISTINCT f.file_name, t.pub_id FROM data_tables t JOIN files f USING (sha256)").fetchall()
    con.close()
    assert dict(rows) == {"sv_06_2014a.xlsx": 1571, "sv_05_14a_01.xlsx": 1560, "tables.xlsx": 1560}


def test_census_volume_in_registry(tmp_path: Path):
    """A volume of the census section: its own page URLs, no release year, table numbers as sections."""
    paths = Paths(tmp_path)
    _jsonl(paths.catalog / "types.jsonl", [{"type_id": 6, "name_en": "Statistics handbook"}])
    _jsonl(paths.catalog / "themes.jsonl", [{"theme_code": "dem", "name_en": "Demography"}])
    _jsonl(paths.catalog / "publication_themes.jsonl", [])
    _jsonl(paths.catalog / "publications.jsonl", [{
        "pub_id": 1_000_533, "year": None, "not_in_year_listing": True, "census_year": 2011, "census_nid": 533,
        "title_en": "The Results of 2011 Population Census of RA (Figures of Yerevan city)",
        "title_hy": "Հայաստանի Հանրապետության 2011թ.մարդահամարի արդյունքները (ք.Երևանի ցուցանիշները)",
        "url_hy": "https://armstat.am/am/?nid=533", "url_ru": "https://armstat.am/ru/?nid=533",
        "url_en": "https://armstat.am/en/?nid=533"}])
    _jsonl(paths.catalog / "items.jsonl", [
        {"pub_id": 1_000_533, "item_no": 1, "label_hy": "Տիտղոսաթերթ", "section_code": None},
        {"pub_id": 1_000_533, "item_no": 2, "label_hy": "Աղյուսակ 5.2-1 Բնակչությունն ըստ ազգության",
         "section_code": "5.2-1"}])
    _jsonl(paths.catalog / "resources.jsonl", [
        {"pub_id": 1_000_533, "item_no": i, "link_no": 1, "lang": "hy", "icon": None, "icon_format": "pdf",
         "url": f"https://armstat.am/file/doc/{n}.pdf"} for i, n in ((1, 99483908), (2, 99483743))])

    stats = build_registry(paths)
    assert stats["publications"] == 1 and stats["resources"] == 2
    con = duckdb.connect(str(paths.registry), read_only=True)
    assert con.execute("""
        SELECT series_code, year, period_label, in_year_listing, url_hy, url_en, file_languages, file_formats
        FROM publications""").fetchone() == (
        "population_census_marz", None, "2011", False, "https://armstat.am/am/?nid=533",
        "https://armstat.am/en/?nid=533",
        ["hy"], ["pdf"])
    assert con.execute("SELECT item_no, section_code, depth FROM publication_items ORDER BY 1").fetchall() == [
        (1, None, None), (2, "5.2-1", 2)]
    con.close()
