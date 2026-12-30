"""Cells that hold several numbers or a piece of one: told by the way they are written, split or joined
where the lines of the page and the labels allow it, left out of the series otherwise."""

import re
import zipfile
from types import SimpleNamespace

import docx
import openpyxl
import pyarrow as pa
import pyarrow.parquet as pq
import pymupdf
import pytest
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont

from armstat.extract import pdf
from armstat.extract.excel import _xls_runs, read_xlsx
from armstat.extract.glued import PageWords, RuledTable, Word, separate_numbers
from armstat.extract.grid import Grid, cell_record, close_spaced_numbers, make_cell, normalise
from armstat.extract.numbers import holds_several_numbers, is_piece_of_number, parse_number, with_superscripts
from armstat.extract.pdf import _separate_numbers, _table_to_grid
from armstat.extract.word import read_docx
from armstat.series.build import Context, Obs, SeriesBuilder
from armstat.series.crops import block
from armstat.series.headers import to_grid

# ------------------------------------------------------------------ the text of a cell


@pytest.mark.parametrize("text", [
    "1317166\n14283977\n1286780", "9960\n1870\n1041", "35\n33", "638\t297",  # rows; numbers apart on the page
    "38076 31245 121.9", "4971 4270 10310", "2001 2001 2001 2001", "1047700 666931 157.1",  # columns
    "85 3", "1 2", "101.1 1", "186 9352", "6 98.2", "8501 20", "02, 12",  # small ones, notes, codes, days
    "1 1546.0", "21 72 661",  # a space out of place: which number it is cannot be told
])
def test_several_numbers(text):
    assert holds_several_numbers(text)


@pytest.mark.parametrize("text", [
    "1 234", "103 597.4", "12 345 678", "1\xa0234,5", "-5 500", "− 12.5", "45 247 832 %", "793 602◊",
    "1574 629", "4 000722.0",  # one separator left out
    "103. 1", "100 .4", "98.6*", "121.9", "2009", "", "x", None, 7, 12.5,
])
def test_one_number_or_none(text):
    assert not holds_several_numbers(text)


def test_size_does_not_matter():
    assert holds_several_numbers("1 2") and not holds_several_numbers("999 999 999 999 999")


@pytest.mark.parametrize(("parts", "text", "value"), [
    ([("85368", False), ("1", True)], "85368¹", 85368),
    ([("101.1 ", False), ("1", True)], "101.1 ¹", 101.1),
    ([("108.0", False), ("1,6", True)], "108.0¹ ⁶", 108.0),
    ([("98.3", False), ("3", True), (" ", False)], "98.3³", 98.3),
    ([("85", False), ("3", False)], "853", 853),  # no superscript
    ([("2017", False), ("1", True)], "20171", 20171),  # a year: the headings tell it by its digits
    ([("Total", False), ("1", True)], "Total1", None),
])
def test_superscript_is_the_number_of_a_footnote(parts, text, value):
    assert with_superscripts(parts) == text
    assert parse_number(text) == value


def _share_strings(source, target):
    """Excel keeps the strings of a book in a part of their own, openpyxl writes them into the cells."""
    sheet, kind = "xl/worksheets/sheet1.xml", "application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(target, "w") as out:
        parts = {name: src.read(name).decode() for name in src.namelist()}
        strings = re.findall(r't="inlineStr"><is>(.*?)</is>', parts[sheet])
        for i, x in enumerate(strings):
            parts[sheet] = parts[sheet].replace(f't="inlineStr"><is>{x}</is>', f't="s"><v>{i}</v>')
        parts["xl/sharedStrings.xml"] = '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' \
            + "".join(f"<si>{x}</si>" for x in strings) + "</sst>"
        parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
            "</Types>", f'<Override PartName="/xl/sharedStrings.xml" ContentType="{kind}"/></Types>')
        for name, text in parts.items():
            out.writestr(name, text)


def test_superscript_in_office_files(tmp_path):
    book = openpyxl.Workbook()
    note = TextBlock(InlineFont(vertAlign="superscript"), "1")
    for col, value in enumerate(("Lori", CellRichText("101.1 ", note), CellRichText("853", note), "8531"), 1):
        book.active.cell(1, col, value)
    book.save(tmp_path / "inline.xlsx")
    _share_strings(tmp_path / "inline.xlsx", tmp_path / "a.xlsx")
    grids, _ = read_xlsx(tmp_path / "a.xlsx")
    assert [(c.text, c.number) for c in grids[0].cells] == [
        ("Lori", None), ("101.1 ¹", 101.1), ("853¹", 853), ("8531", 8531)]

    doc = docx.Document()
    row = doc.add_table(rows=1, cols=3).rows[0].cells
    row[0].text = "Lori"
    for cell, figure in zip(row[1:], ("143 888", "98"), strict=True):
        cell.paragraphs[0].add_run(figure)
        cell.paragraphs[0].add_run("1").font.superscript = True
    doc.save(tmp_path / "a.docx")
    _, grids, _ = read_docx(tmp_path / "a.docx")
    assert [(c.text, c.number) for c in grids[0].cells] == [("Lori", None), ("143 888¹", 143888), ("98¹", 98)]

    book = SimpleNamespace(font_list=[SimpleNamespace(escapement=0), SimpleNamespace(escapement=1)])
    sheet = SimpleNamespace(rich_text_runlist_map={(3, 2): [(4, 1)]})
    assert _xls_runs(book, sheet, 3, 2, "566.9") == [("566.", False), ("9", True)]
    assert _xls_runs(book, sheet, 0, 0, "566.9") == [("566.9", False)]


def _grid(*rows):
    return Grid(source="pdf", cells=[make_cell(r, k, x, x) for r, row in enumerate(rows) for k, x in enumerate(row)])


def test_numbers_set_with_spaces():
    grid = _grid(["Ը ն դ ա մ ե ն ը", "7 2 7 9 , 5", "1 2"])
    assert close_spaced_numbers(grid) == 2
    assert [c.text for c in grid.cells][1:] == ["7279,5", "12"]
    assert close_spaced_numbers(_grid(["Ընդամենը", "7 2 7 9 , 5", "1 2"])) == 0  # nothing else is set so
    grid = _grid(["Ընդամենը", "12,5", "13,1", "8,4", "121, 3", "02, 12"])
    assert close_spaced_numbers(grid) == 1 and grid.cells[4].text == "121,3"  # "02, 12" stays a list


# ------------------------------------------------------------------ tables of a page

def _table(tmp_path, xs, ys, words, skip=(), decoded=()):
    """The rows of a ruled table, before and after its numbers are set apart: the vertical lines ``xs`` and
    horizontal ``ys``, ``words`` at (x, y), without the pieces of lines ``skip``, ("v"/"h", number of
    the line, number of the piece). ``decoded`` cells, (row, column, text), are in a legacy font: the page
    has other letters."""
    doc = pymupdf.open()
    page = doc.new_page()
    for i, x in enumerate(xs):
        for j, (a, b) in enumerate(zip(ys, ys[1:], strict=False)):
            if ("v", i, j) not in skip:
                page.draw_line((x, a), (x, b))
    for i, y in enumerate(ys):
        for j, (a, b) in enumerate(zip(xs, xs[1:], strict=False)):
            if ("h", i, j) not in skip:
                page.draw_line((a, y), (b, y))
    for x, y, text in words:
        page.insert_text((x, y), text, fontname="helv", fontsize=9)
    doc.save(tmp_path / "t.pdf")
    tables = page.find_tables().tables
    assert len(tables) == 1
    grid = _table_to_grid(tables[0], 1, None)
    for row, col, text in decoded:
        next(c for c in grid.cells if (c.row, c.col) == (row, col)).text = text
    before = _rows(grid)
    _separate_numbers(tables[0], grid, PageWords.of(page), [])
    return before, _rows(grid)


def _rows(grid):
    out = {}
    for c in sorted(grid.cells, key=lambda c: (c.row, c.col)):
        out.setdefault(c.row, {})[c.col] = c.published
    return [out[r] for r in sorted(out)]


XS = [60, 180, 260, 340]
HEAD = [(65, 114, "Country"), (185, 114, "2004"), (265, 114, "2005")]


def test_rows_without_a_line_between(tmp_path, monkeypatch):
    words = [*HEAD, (65, 134, "Georgia"), (65, 148, "Kazakhstan"), (65, 162, "Moldova"),
             (185, 134, "4588897"), (185, 148, "286813"), (185, 162, "4378143"),
             (265, 134, "17"), (265, 148, "-"), (265, 162, "35"), (65, 184, "Russia"), (185, 184, "1"), (265, 184, "2")]
    before, after = _table(tmp_path, XS, [100, 120, 170, 190], words)
    assert before[1] == {0: "Georgia\nKazakhstan\nMoldova", 1: "4588897\n286813\n4378143", 2: "17\n-\n35"}
    assert after == [{0: "Country", 1: "2004", 2: "2005"}, {0: "Georgia", 1: "4588897", 2: "17"},
                     {0: "Kazakhstan", 1: "286813", 2: "-"}, {0: "Moldova", 1: "4378143", 2: "35"},
                     {0: "Russia", 1: "1", 2: "2"}]
    # the whole way; whether the lines or the alignment of the page give the table is decided first
    choose, seen = pdf._ruled_or_stream, []
    monkeypatch.setattr(pdf, "_ruled_or_stream", lambda page, no, ruled, legacy: (
        seen.extend(_rows(g) for _, g, _ in ruled), choose(page, no, ruled, legacy))[1])
    _, grids, _ = pdf.read_pdf(tmp_path / "t.pdf")
    assert [_rows(g) for g in grids] == [after] and seen == [before]


@pytest.mark.parametrize("words", [
    # the label goes on in the second line
    [(65, 134, "Trade and"), (65, 148, "repair"), (185, 134, "4588897"), (185, 148, "286813")],
    # the figures stand between the lines of the labels
    [(65, 134, "Georgia"), (65, 162, "Moldova"), (185, 141, "4588897"), (185, 155, "286813")],
    # no label at all, but the figures of another column
    [(65, 134, "93.8"), (65, 148, "95.7"), (185, 134, "4588897"), (185, 148, "286813")],
])
def test_labels_that_do_not_tell_the_rows_apart(tmp_path, words):
    before, after = _table(tmp_path, XS, [100, 120, 170], [*HEAD, *words])
    assert after == before
    assert holds_several_numbers(after[1][1])


def test_columns_without_a_line_between(tmp_path):
    xs = [60, 180, 300, 380]
    words = [(65, 114, "Country"), (185, 114, "1991"), (250, 114, "1992"), (305, 114, "1993"),
             (65, 134, "Georgia"), (185, 134, "47.6"), (250, 134, "15.1"), (305, 134, "7"),
             (65, 154, "Moldova"), (185, 154, "638"), (250, 154, "297"), (305, 154, "8")]
    before, after = _table(tmp_path, xs, [100, 120, 140, 160], words)
    assert before[1] == {0: "Georgia", 1: "47.6 15.1", 2: "7"}
    assert after == [{0: "Country", 1: "1991", 2: "1992", 3: "1993"}, {0: "Georgia", 1: "47.6", 2: "15.1", 3: "7"},
                     {0: "Moldova", 1: "638", 2: "297", 3: "8"}]
    # one name over two numbers: what the second is cannot be told, and "638 297" is no 638297 either
    _, after = _table(tmp_path, xs, [100, 120, 140, 160], [w for w in words if w[2] != "1992"])
    assert [r[1] for r in after] == ["1991", "47.6 15.1", "638\t297"]
    assert all(holds_several_numbers(r[1]) for r in after[1:])
    # the thousands of one number stay together
    words = [w for w in words if w[2] not in ("1992", "15.1", "638", "297")] + [(185, 154, "638 297")]
    before, after = _table(tmp_path, xs, [100, 120, 140, 160], words)
    assert after == before and after[2][1] == "638 297"


def test_cell_over_the_columns_of_other_rows(tmp_path):
    words = [*HEAD, (65, 134, "Georgia"), (185, 134, "38076"), (265, 134, "121.9"),
             (65, 154, "Moldova"), (185, 154, "31245"), (265, 154, "98.4")]
    before, after = _table(tmp_path, XS, [100, 120, 140, 160], words, skip={("v", 2, 1)})
    assert before[1] == {0: "Georgia", 1: "38076 121.9"}
    assert after == [{0: "Country", 1: "2004", 2: "2005"}, {0: "Georgia", 1: "38076", 2: "121.9"},
                     {0: "Moldova", 1: "31245", 2: "98.4"}]


def test_column_numbers_in_one_cell(tmp_path):
    # "A 1 2 | 3 4": the first cell is split too, or it would pass for the label of the row
    xs = [60, 140, 200, 260, 320, 380]
    middle = [100, 170, 230, 290, 350]
    head = [(x - 15, 114, text) for x, text in zip(middle, ["Country", "Code", "Units", "2004", "2005"], strict=True)]
    row = [(x - 15, 154, text) for x, text in zip(middle, ["Moldova", "10", "7", "31245", "98.4"], strict=True)]
    skip = {("v", 1, 1), ("v", 2, 1), ("v", 4, 1)}
    numbers = [(x, 134, text) for x, text in zip(middle, "A1234", strict=True)]
    before, after = _table(tmp_path, xs, [100, 120, 140, 160], [*head, *numbers, *row], skip=skip)
    assert before[1] == {0: "A 1 2", 3: "3 4"}
    assert after[1] == {0: "A", 1: "1", 2: "2", 3: "3", 4: "4"}
    numbers[0] = (100, 134, "2")  # the letter "Ա" in a legacy font
    before, after = _table(tmp_path, xs, [100, 120, 140, 160], [*head, *numbers, *row], skip=skip,
                           decoded=[(1, 0, "Ա 1 2")])
    assert after[1] == {0: "Ա", 1: "1", 2: "2", 3: "3", 4: "4"}
    numbers[0], numbers[1] = (100, 134, "A"), (170, 134, "7")  # not the numbers of the columns
    before, after = _table(tmp_path, xs, [100, 120, 140, 160], [*head, *numbers, *row], skip=skip)
    assert after[1][0] == before[1][0] == "A 7 2"


CUT = [(236, 134, "101.66"), (300, 134, "98.2"), (185, 154, "99.1"), (300, 154, "97.4")]


def test_numbers_cut_by_a_line(tmp_path):
    before, after = _table(tmp_path, XS, [100, 120, 140, 160],
                           [*HEAD, (65, 134, "Georgia"), (65, 154, "Moldova"), *CUT])
    assert before[1] == {0: "Georgia", 1: "101.6", 2: "6 98.2"}
    assert after[1:] == [{0: "Georgia", 1: "101.66", 2: "98.2"}, {0: "Moldova", 1: "99.1", 2: "97.4"}]


def test_notes_and_words_drawn_twice(tmp_path):
    # the number of a footnote stands above the line; bold is drawn as the same word twice
    words = [*HEAD, (65, 134, "Georgia"), (185, 134, "18 096.2"), (265, 134, "958"), (265.3, 134, "958"),
             (65, 148, "Moldova"), (185, 148, "12"), (265, 148, "104")]
    doc = pymupdf.open()
    page = doc.new_page()
    for x, y, text in words:
        page.insert_text((x, y), text, fontname="helv", fontsize=9)
    page = doc.reload_page(page)
    of = PageWords.of(page)
    assert [w.text for w in of.words].count("958") == 1
    note = Word(224, 121, 227, 127, "6")
    of.words.append(note)
    of.notes.append(note)
    assert [[w.text for w in line] for line in of.lines((180, 120, 260, 152))] == [["18 096.2 ⁶"], ["12"]]
    note.x0, note.x1 = 250, 253  # far from the figure: a word of its own
    assert [[w.text for w in line] for line in of.lines((180, 120, 260, 152))][0] != ["18 096.2 ⁶"]


def test_numbers_of_two_columns_set_close_to_each_other(tmp_path):
    # "8986" and "1" with the line between them are one word of the page, but not evenly set
    left = 260 - pymupdf.get_text_length("8986", "helv", 9)
    names = [*HEAD, (65, 134, "Georgia"), (300, 134, "55")]
    before, after = _table(tmp_path, XS, [100, 120, 140], [*names, (left, 134, "8986"), (261, 134, "1")])
    assert before[1] == {0: "Georgia", 1: "8986", 2: "1 55"} and after[1] == before[1]
    # the same digits set as one number: the line runs through it
    before, after = _table(tmp_path, XS, [100, 120, 140], [*names, (left, 134, "89861")])
    assert before[1] == {0: "Georgia", 1: "8986", 2: "1 55"} and after[1] == {0: "Georgia", 1: "89861", 2: "55"}


def test_captions_of_a_chart_stay_as_they_are(tmp_path):
    # the same without words: the lines are those of a chart, its numbers have no names
    before, after = _table(tmp_path, XS, [100, 120, 140, 160], CUT)
    assert before[0] == {1: "101.6", 2: "6 98.2"} and holds_several_numbers(after[0][2])
    assert after == [{1: "101.6│", 2: "6 98.2"}, before[1]]


@pytest.mark.parametrize(("words", "row", "mended"), [
    # no cell of these tables holds several numbers; a digit is 5 pt wide, the lines are at 180, 260 and 340
    ([(242.4, 134, "101.4")], {1: "101.", 2: "4"}, {1: "101.4"}),
    ([(255, 134, "0.4")], {1: "0", 2: ".4"}, {2: "0.4"}),
    ([(254.9, 134, "4853")], {1: "4", 2: "853"}, {2: "4853"}),  # its first digit
    ([(256.8, 134, "-93158.8")], {1: "-", 2: "93158.8"}, {2: "-93158.8"}),
    ([(185, 134, "7"), (322.4, 134, "101.4")], {1: "7", 2: "101."}, {1: "7", 2: "101.4"}),  # the side of the table
    ([(185, 134, "7"), (324.8, 134, "4853")], {1: "7", 2: "485"}, {1: "7", 2: "4853"}),
    ([(174.9, 134, "99.5"), (265, 134, "8")], {0: "Georgia 9", 1: "9.5", 2: "8"}, {1: "99.5", 2: "8"}),  # in the label
    # the middle of both is in one column, which only one of them can have
    ([(254.9, 134, "43.3"), (290, 134, "101.5")], {1: "4", 2: "3.3 101.5"}, {1: "43.3", 2: "101.5"}),
])
def test_cut_numbers_without_a_glued_cell(tmp_path, words, row, mended):
    moldova = [(65, 154, "Moldova"), (185, 154, "99.1"), (265, 154, "97.4")]
    before, after = _table(tmp_path, XS, [100, 120, 140, 160], [*HEAD, (65, 134, "Georgia"), *words, *moldova])
    assert before[1] == {0: "Georgia", **row}
    assert after == [before[0], {0: "Georgia", **mended}, before[2]]


@pytest.mark.parametrize("missing", ["Georgia", "2004"])
def test_cut_number_without_a_name_is_marked(tmp_path, missing):
    # without the label of its row or the heading of its column
    words = [w for w in [*HEAD, (65, 134, "Georgia"), (242.4, 134, "101.4")] if w[2] != missing]
    before, after = _table(tmp_path, XS, [100, 120, 140], words)
    assert (before[1][1], before[1][2]) == ("101.", "4")
    assert (after[1][1], after[1][2]) == ("101.│", "4│")
    assert after[0] == before[0]


def test_number_without_its_minus_is_marked(tmp_path):
    before, after = _table(tmp_path, XS, [100, 120, 140], [*HEAD, (256.8, 134, "-93158.8")])
    assert before[1] == {1: "-", 2: "93158.8"} and after[1] == {1: "-", 2: "93158.8│"}


def test_cut_numbers_whose_columns_cannot_be_told(tmp_path):
    # both numbers have their middle in the narrow column, either may be of the column beside it
    xs = [60, 180, 220, 260, 340]
    names = [(65, 114, "Country"), (185, 114, "2004"), (225, 114, "2005"), (265, 114, "2006"), (65, 134, "Georgia")]
    before, after = _table(tmp_path, xs, [100, 120, 140], [*names, (214.9, 134, "43.3"), (246, 134, "55.5")])
    assert before[1] == {0: "Georgia", 1: "4", 2: "3.3 55.", 3: "5"}
    assert after[1] == {0: "Georgia", 1: "4│", 2: "3.3 55.", 3: "5│"}


def test_two_numbers_that_touch_each_other_are_no_pieces(tmp_path):
    # the page has one word for them, "82266.896101.6", the line between them sets them apart
    left = 260 - pymupdf.get_text_length("82266.8", "helv", 9)
    before, after = _table(tmp_path, XS, [100, 120, 140], [*HEAD, (65, 134, "Georgia"), (left, 134, "82266.896101.6")])
    assert after == before and after[1] == {0: "Georgia", 1: "82266.8", 2: "96101.6"}


def _ruled(cells, boxes, words, spans=None, decode=lambda text, box: text):
    """A table of ``cells``, {(row, col): text}, with the lines around them and the words of its page.
    ``spans``: {(row, col): (rows, columns)} of the merged cells."""
    span = {at: {"row_span": 1, "col_span": 1} for at in cells} | {
        at: {"row_span": rows, "col_span": cols} for at, (rows, cols) in (spans or {}).items()}
    grid = Grid(source="pdf", cells=[make_cell(r, k, x, x, **span[r, k]) for (r, k), x in cells.items()])
    cols = [(min(b[0] for (_, k), b in boxes.items() if k == col), max(b[2] for (_, k), b in boxes.items() if k == col))
            for col in sorted({k for _, k in boxes})]
    rows = [(60, min(b[1] for (r, _), b in boxes.items() if r == row), 340, max(b[3] for (r, _), b in boxes.items() if r == row))
            for row in sorted({r for r, _ in boxes})]
    t = RuledTable(grid, boxes, cols, rows, PageWords(words), decode)
    return separate_numbers(t), _rows(grid)


BOXES = {(0, 0): (60, 100, 180, 120), (0, 1): (180, 100, 260, 120), (0, 2): (260, 100, 340, 120),
         (1, 0): (60, 120, 180, 140), (1, 1): (180, 120, 260, 140), (1, 2): (260, 120, 340, 140)}
NAMES = {(0, 0): "Country", (0, 1): "2004", (0, 2): "2005", (1, 0): "Georgia"}


def test_frame_of_a_chart_is_no_name():
    # the frame around the bars is a cell of all captions; it is neither beside a number nor over it
    word, pieces = Word(245, 124, 267, 136, "101.4"), {(1, 1): "101.", (1, 2): "4"}
    done, rows = _ruled({**NAMES, **pieces}, BOXES, [word])
    assert rows[1] == {0: "Georgia", 1: "101.4"} and (done["cut"], done["pieces"]) == (2, 0)
    frame = {**BOXES, (0, 0): (60, 100, 340, 200)}
    for other in ((0, 1), (0, 2)), ((1, 0),):  # the headings of the years or the label of the row beside it
        cells = {(0, 0): "Exports 101. 4 2004", **{at: NAMES[at] for at in other}, **pieces}
        done, rows = _ruled(cells, frame, [word], {(0, 0): (2, 3)})
        assert (rows[1][1], rows[1][2]) == ("101.│", "4│") and (done["cut"], done["pieces"]) == (0, 2)


def test_label_merged_over_the_figures_of_its_rows():
    # "Batteries" is a cell as wide as the table, which has the first row in it; the cell of the second is split
    boxes = {**{at: BOXES[at] for at in ((0, 0), (0, 1), (0, 2))}, (1, 0): (60, 120, 340, 160), (2, 1): (180, 140, 340, 160)}
    cells = {**{at: NAMES[at] for at in ((0, 0), (0, 1), (0, 2))}, (1, 0): "Batteries X", (2, 1): "38076 121.9"}
    words = [Word(65, 122, 110, 132, "Batteries"), Word(265, 122, 270, 132, "X"),
             Word(185, 144, 210, 154, "38076"), Word(265, 144, 290, 154, "121.9")]
    done, rows = _ruled(cells, boxes, words, {(1, 0): (2, 3), (2, 1): (1, 2)})
    assert rows[2] == {1: "38076", 2: "121.9"} and done["merged"] == 1


def test_piece_that_ends_at_the_point():
    # 126.9 has a gap between its digits on the page, which there is taken for the end of a number
    word, chars = Word(245, 124, 267, 134, "126.9"), [
        Word(245 + 5 * i + (4 if i == 4 else 0), 124, 249 + 5 * i + (4 if i == 4 else 0), 134, x) for i, x in enumerate("126.9")]
    boxes, names = {at: b for at, b in BOXES.items() if at[0]}, {(1, 0): "Bread"}
    for cells, words, pieces in (
            ({(1, 1): "126.", (1, 2): "9 128.9"}, [word, Word(290, 124, 312, 134, "128.9")], 1),
            ({(1, 1): "0111."}, [Word(170, 124, 200, 134, "111.0"), Word(240, 124, 262, 134, "111.2")], 1),
            ({(1, 1): "4."}, [Word(200, 124, 210, 134, "4.")], 0),  # the number of a row
            ({(1, 1): "4."}, [Word(140, 124, 210, 134, "4.Rest")], 0),
            ({(1, 1): "4."}, [Word(140, 124, 210, 134, "4."), Word(250, 124, 290, 134, "14.5")], 0)):  # its word takes in the space before it
        grid = Grid(source="pdf", cells=[make_cell(r, k, x, x) for (r, k), x in {**names, **cells}.items()])
        columns = [(60, 180), (180, 260), (260, 340)]
        t = RuledTable(grid, dict(boxes), columns, [None, (60, 120, 340, 140)], PageWords(words, [], lambda: chars), lambda x, b: x)
        assert separate_numbers(t)["pieces"] == pieces, cells


def test_interval_over_two_columns_is_one_heading():
    boxes = {(0, 0): (60, 100, 180, 120), (0, 1): (180, 100, 340, 120), (1, 0): (60, 120, 180, 140),
             (1, 1): (180, 120, 340, 140), **{(r, k): (x, 100 + 20 * r, x + 80, 120 + 20 * r) for r in (2, 3)
                                              for k, x in ((1, 180), (2, 260))}, (2, 0): (60, 140, 180, 160), (3, 0): (60, 160, 180, 180)}
    cells = {(0, 0): "Readers", (0, 1): "by age", (1, 0): "Years", (1, 1): "16 – 25", (2, 1): "all", (2, 2): "women",
             (3, 0): "Yerevan", (3, 1): "18278", (3, 2): "12350"}
    for text, second, whole in (("16 – 25", "– 25", True), ("16 25", "25", False)):
        done, rows = _ruled({**cells, (1, 1): text}, boxes, [Word(225, 124, 235, 134, "16"), Word(265, 124, 285, 134, second)],
                            {(0, 1): (1, 2), (1, 1): (1, 2)})
        assert (rows[1] == {0: "Years", 1: text}) is whole and done["merged"] == (0 if whole else 1)


def test_whole_number_with_a_space_between_its_digits():
    # 213677 reaches over the line before it, but all of its digits are in its cell
    words = [Word(188, 124, 213, 134, "211235"), Word(258, 124, 283, 134, "213677")]
    done, rows = _ruled({**NAMES, (1, 0): "Rent", (1, 1): "211235", (1, 2): "2 13677"}, BOXES, words)
    assert rows[1] == {0: "Rent", 1: "211235", 2: "213677"} and done["pieces"] == 0


def test_words_that_do_not_spell_the_cells():
    # a page may give its words wrong places: a number is joined of the pieces in the cells, not put over them
    word = Word(245, 124, 267, 136, "101.4")
    for pieces in ({(1, 1): "98.", (1, 2): "4"}, {(1, 1): "101.4", (1, 2): "4"}, {(1, 1): "Lori", (1, 2): "7"}):
        done, rows = _ruled({**NAMES, **pieces}, BOXES, [word])
        assert done["cut"] == 0 and [x.rstrip("│") for x in rows[1].values()] == ["Georgia", *pieces.values()]


@pytest.mark.parametrize(("text", "word"), [("101.4", "101.4"), ("101.4¹", "101.41"), ("101.4 ¹", "101.41")])
def test_whole_number_stays_in_its_cell(text, word):
    # some pages count the space before a number to its word, whose middle is then in the cell beside it
    done, rows = _ruled({**NAMES, (1, 2): text}, BOXES, [Word(183, 124, 335, 136, word)])
    assert rows[1] == {0: "Georgia", 2: text} and (done["cut"], done["pieces"]) == (0, 0)


def test_end_of_a_long_label_in_the_cell_of_a_cut_number():
    # the word "turnover" runs over the line after the label, 520992.5 over the next one
    words = [Word(155, 122, 199, 130, "turnover"), Word(222, 131, 266, 139, "520992.5")]
    for text in ("over\n520992.", "over 520992.", "OVER\n520992."):  # the last is in a legacy font
        done, rows = _ruled({**NAMES, (1, 0): "Retail turn", (1, 1): text, (1, 2): "5"}, BOXES, words,
                            decode=lambda x, box: x.upper())
        assert rows[1] == {0: "Retail turn", 1: "520992.5"}
    # other words of the cell are not lost: the number stays in pieces
    done, rows = _ruled({**NAMES, (1, 1): "Lori\n520992.", (1, 2): "5"}, BOXES, words[1:])
    assert rows[1] == {0: "Georgia", 1: "Lori\n520992.", 2: "5│"} and done["cut"] == 0


def test_mark_of_a_piece_in_the_staging_files():
    grid = _grid(["Country", "2004", "2005"], ["Georgia", "101.", "98.2"], ["Moldova", "99.1", "4"])
    for c in grid.cells:
        c.is_piece = c.text in ("101.", "4")
    texts = {(o["row"], o["col"]): (o["value"], o["value_text"]) for o in normalise(grid).observations}
    assert texts == {(1, 1): (101, "101.│"), (1, 2): (98.2, "98.2"), (2, 1): (99.1, "99.1"), (2, 2): (4, "4│")}
    assert [cell_record(c)["text"] for c in grid.cells if c.is_piece] == ["101.│", "4│"]
    assert is_piece_of_number("101.│") and not any(map(is_piece_of_number, ("101.", "", None, 7)))


# ------------------------------------------------------------------ the series

def test_series_leave_out_and_count_glued_cells():
    builder = SeriesBuilder.__new__(SeriesBuilder)
    builder.stats = {}
    texts = ("1 234", "9960\n1870", "101.1 ¹", "38076 31245", "101.│")
    obs = [Obs.__new__(Obs) for _ in texts]
    for o, text in zip(obs, texts, strict=True):
        o.value_text = text
    assert [o.value_text for o in builder.single_numbers(obs)] == ["1 234", "101.1 ¹"]
    assert builder.stats == {"cells_with_several_numbers": 2, "cells_with_a_piece_of_a_number": 1}


def test_tables_read_again_from_their_cells_keep_the_mark(tmp_path):
    rows = [["Country", "2004", "2005"], ["Georgia", "101.│", "98.2"], ["Moldova │", "99.1", "4│"]]
    cells = [{"sha256": "a", "run_id": "r", "table_no": 1, "row": r, "col": k, "row_span": 1, "col_span": 1, "text": x,
              "number": parse_number(x.rstrip("│"))} for r, row in enumerate(rows) for k, x in enumerate(row)]
    for dataset, records in (("cells", cells), ("documents", [{"sha256": "a", "run_id": "r"}])):
        (tmp_path / dataset).mkdir()
        pq.write_table(pa.Table.from_pylist(records), tmp_path / dataset / "part-0.parquet")
    context = Context.__new__(Context)
    context.paths, context._parts = SimpleNamespace(staging=tmp_path), None
    read = context.staging_cells([{"sha256": "a", "run_id": "r", "table_no": 1, "table_id": 5}])
    assert [c["text"] for c in read if c["is_piece"]] == ["101.", "4"] and read[6]["text"] == "Moldova │"
    for table in (normalise(to_grid("pdf", read)), block("pdf", read, 0, 3)):
        assert [o["value_text"] for o in table.observations] == ["101.│", "98.2", "99.1", "4│"]
