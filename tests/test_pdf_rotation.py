"""Captions of ruled tables on turned pages (armstat.extract.pdf). Text comes in the coordinates of
the unrotated page, tables in those of the displayed one."""

import pymupdf
import pytest

from armstat.extract.pdf import read_pdf

FONT = 9
X = (60, 200, 280, 360, 440)  # vertical lines of the grid, on the displayed page
TABLES = {  # heading: rows; same rows and columns, another subject
    "Table 3.9. Cattle by marzes": [("Marz", "2004", "2005", "2006"), ("Ararat", "54.1", "57.3", "58.2"),
                                    ("Lori", "61.4", "62.8", "63.9"), ("Shirak", "70.5", "71.6", "72.7")],
    "Table 3.10. Pigs by marzes": [("Marz", "2004", "2005", "2006"), ("Ararat", "11.1", "12.3", "13.2"),
                                   ("Lori", "14.4", "15.8", "16.9"), ("Shirak", "17.5", "18.6", "19.7")],
}


def _turned_pdf(tmp_path, rotation):
    """A page shown upright after ``rotation``, with two ruled tables below each other."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.set_rotation(rotation)
    back = page.derotation_matrix

    def put(x, y, text):
        page.insert_text(pymupdf.Point(x, y) * back, text, fontname="helv", fontsize=FONT, rotate=rotation)

    for (heading, rows), top in zip(TABLES.items(), (100, 300), strict=True):
        put(X[0], top - 20, heading)
        for i, row in enumerate(rows):
            for x, text in zip(X, row, strict=False):
                put(x + 5, top + 20 * i + 14, text)
        bottom = top + 20 * len(rows)
        for i in range(len(rows) + 1):
            page.draw_line(pymupdf.Point(X[0], top + 20 * i) * back, pymupdf.Point(X[-1], top + 20 * i) * back)
        for x in X:
            page.draw_line(pymupdf.Point(x, top) * back, pymupdf.Point(x, bottom) * back)
    path = tmp_path / f"turned_{rotation}.pdf"
    doc.save(path)
    doc.close()
    return path


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_caption_of_a_turned_page_is_the_heading(tmp_path, rotation):
    _, grids, _ = read_pdf(_turned_pdf(tmp_path, rotation))
    assert [g.caption for g in grids] == list(TABLES)
    for grid, rows in zip(grids, TABLES.values(), strict=True):
        assert [[c.text for c in grid.cells if c.row == r] for r in range(len(rows))] == [list(r) for r in rows]
