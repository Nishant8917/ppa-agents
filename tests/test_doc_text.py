from ppa.intake import doc_text, ocr
from ppa.intake.profiler import kind_of
from ppa.intake.uploads import guess_role


def test_html_filing_is_read_as_text(tmp_path):
    p = tmp_path / "SPA_Example.html"
    p.write_text("<html><head><style>x{}</style></head><body><p>3.1 <b>Purchase Price.</b> The Purchase Price "
                 "shall be USD&nbsp;10,000,000.</p><div>3.2 Earn-out. Up to USD 2,000,000.</div></body></html>")
    pages = doc_text.pages_of(p)
    text = doc_text.full_text(pages)
    assert "Purchase Price shall be USD 10,000,000." in text and "x{}" not in text
    assert kind_of(p.name) == "html" and guess_role("SPA_Example.html", "html") == "spa"


def test_ocr_line_rebuild_and_switch(monkeypatch):
    box = lambda x, y: [[x, y], [x + 50, y], [x + 50, y + 10], [x, y + 10]]
    res = [[box(80, 0), "Price", 0.9], [box(0, 1), "3.1", 0.9], [box(0, 30), "3.2 Earn-out", 0.9]]
    assert ocr._lines(res) == "3.1 Price\n3.2 Earn-out"
    monkeypatch.setenv("OCR", "off")
    assert not ocr.enabled()
