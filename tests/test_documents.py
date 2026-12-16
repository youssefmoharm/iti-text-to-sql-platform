from pathlib import Path

from docx import Document
from openpyxl import Workbook

from app.services.core import chunks, extract
from app.services.storage import local_path, remove, save_bytes


def test_txt_csv_docx_xlsx_parsers(tmp_path):
    txt = tmp_path / "contract.txt"
    txt.write_text("Approved contract value is 9,000,000 EGP.", encoding="utf-8")

    csv = tmp_path / "forecast.csv"
    csv.write_text("month,value\nAugust,100\n", encoding="utf-8")

    docx = tmp_path / "policy.docx"
    doc = Document()
    doc.add_paragraph("Payment is due within thirty days.")
    doc.save(docx)

    xlsx = tmp_path / "sheet.xlsx"
    workbook = Workbook()
    workbook.active["A1"] = "Revenue"
    workbook.active["B1"] = 8400000
    workbook.save(xlsx)

    assert "contract value" in extract(txt, ".txt")[0][0]
    assert "August" in extract(csv, ".csv")[0][0]
    assert "Payment is due" in extract(docx, ".docx")[0][0]
    assert "8400000" in extract(xlsx, ".xlsx")[0][0]


def test_chunk_overlap_and_local_storage():
    text = " ".join(f"w{i}" for i in range(12))
    parts = chunks([(text, 1, "section")], size=5, overlap=2)
    assert len(parts) == 4
    assert parts[0][0].split()[-2:] == parts[1][0].split()[:2]

    uri = save_bytes("tenant-a", "sample.txt", b"hello")
    assert local_path(uri).read_bytes() == b"hello"
    remove(uri)
    assert not Path(uri).exists()
