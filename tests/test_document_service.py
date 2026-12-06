import io
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app import document_service
from app.database import Base, file_sha256, upgrade_db
from app.document_service import DocumentError, process_pdf, split_lines, split_text
from app.embedding_service import index_document, load_index
from app.models import DocumentChunk
from app.ocr_service import OcrError
from app.visual_service import VisualError


def make_pdf(pages_text: list[str]) -> bytes:
    """Tạo một file PDF nhỏ có chữ, chỉ dùng cho kiểm thử."""
    objects = []
    n = len(pages_text)
    kids = " ".join(f"{3 + i * 2} 0 R" for i in range(n))
    objects.append("<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {n} >>")
    font_id = 3 + n * 2
    for i, text in enumerate(pages_text):
        content_id = 4 + i * 2
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R /Resources << /Font << /F1 {font_id} 0 R >> >> >>"
        )
        stream = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET"
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    out = b"%PDF-1.4\n"
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{obj}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(document_service, "UPLOAD_DIR", tmp_path / "uploads")

    def no_real_gemini(*args, **kwargs):
        raise AssertionError("Test không được gọi Gemini thật")

    monkeypatch.setattr(document_service, "gemini_ocr", no_real_gemini)
    monkeypatch.setattr(document_service, "gemini_read_visuals", no_real_gemini)
    from app import models  # noqa: F401

    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def test_split_text_empty():
    assert split_text("   \n  ") == []


def test_split_text_overlap_and_size():
    text = "a" * 2500
    chunks = split_text(text, chunk_size=1000, overlap=200)
    assert all(len(c) <= 1000 for c in chunks)
    assert len(chunks) == 3  # bắt đầu tại 0, 800, 1600; đoạn cuối (1600-2500) phủ tới hết
    assert chunks[0][-200:] == chunks[1][:200]


def test_split_text_invalid_overlap():
    with pytest.raises(ValueError):
        split_text("abc", chunk_size=100, overlap=100)


def test_process_pdf_saves_chunks_with_page_numbers(db):
    pdf = make_pdf(["Trang mot noi ve Python", "Trang hai noi ve SQL"])
    doc = process_pdf(db, "bai_hoc.pdf", pdf)
    assert doc.page_count == 2
    assert doc.chunk_count == 2
    chunks = document_service.get_chunks(db, doc.id)
    assert [c.page_number for c in chunks] == [1, 2]
    assert [c.chunk_index for c in chunks] == [0, 1]
    assert "Python" in chunks[0].content
    assert "SQL" in chunks[1].content


def test_process_pdf_rejects_non_pdf_extension(db):
    with pytest.raises(DocumentError):
        process_pdf(db, "ghi_chu.txt", b"hello")


def test_process_pdf_rejects_empty_file(db):
    with pytest.raises(DocumentError):
        process_pdf(db, "a.pdf", b"")


def test_process_pdf_rejects_too_large_file(db):
    too_big = b"%PDF" + b"0" * (document_service.MAX_FILE_SIZE_MB * 1024 * 1024)
    with pytest.raises(DocumentError, match="quá lớn"):
        process_pdf(db, "lon.pdf", too_big)


def test_process_pdf_rejects_fake_pdf(db):
    with pytest.raises(DocumentError):
        process_pdf(db, "a.pdf", b"day khong phai pdf")


def test_process_pdf_rejects_corrupted_pdf(db):
    with pytest.raises(DocumentError):
        process_pdf(db, "a.pdf", b"%PDF-1.4 hong het roi")


def test_process_pdf_rejects_duplicate_file(db):
    pdf = make_pdf(["Trang mot noi ve Python"])
    process_pdf(db, "bai_hoc.pdf", pdf)
    with pytest.raises(DocumentError, match="đã được tải lên"):
        process_pdf(db, "ten_khac.pdf", pdf)  # đổi tên nhưng cùng nội dung vẫn bị chặn
    assert len(document_service.list_documents(db)) == 1


def test_delete_document_removes_everything(db, index_path, fake_embed):
    doc = process_pdf(db, "bai_hoc.pdf", make_pdf(["Trang mot noi ve Python"]))
    index_document(db, doc.id, embed_fn=fake_embed, path=index_path)
    stored = Path(doc.stored_path)
    assert stored.exists() and load_index(index_path).ntotal == 1

    document_service.delete_document(db, doc.id, index_path=index_path)

    assert document_service.list_documents(db) == []
    assert db.query(DocumentChunk).count() == 0
    assert not stored.exists()
    assert load_index(index_path).ntotal == 0


def test_upgrade_db_adds_hash_to_old_table(tmp_path):
    pdf_path = tmp_path / "cu.pdf"
    pdf_path.write_bytes(b"%PDF noi dung cu")
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:  # bảng documents kiểu giai đoạn 1, chưa có cột file_hash
        conn.execute(text(
            "CREATE TABLE documents (id INTEGER PRIMARY KEY, filename VARCHAR(255), "
            "stored_path VARCHAR(500), page_count INTEGER, chunk_count INTEGER, created_at DATETIME)"
        ))
        conn.execute(text("INSERT INTO documents (id, filename, stored_path) VALUES (1, 'cu.pdf', :p)"),
                     {"p": str(pdf_path)})

    upgrade_db(engine)
    upgrade_db(engine)  # chạy lần hai không được lỗi

    with engine.connect() as conn:
        stored_hash = conn.execute(text("SELECT file_hash FROM documents WHERE id = 1")).scalar()
    assert stored_hash == file_sha256(b"%PDF noi dung cu")


def blank_pdf(text_pages: list[str], blank_count: int) -> bytes:
    """PDF gồm các trang có chữ, theo sau là `blank_count` trang trống (giả làm trang scan)."""
    writer = PdfWriter()
    if text_pages:
        for page in PdfReader(io.BytesIO(make_pdf(text_pages))).pages:
            writer.add_page(page)
    for _ in range(blank_count):
        writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def fake_reader(result: dict[int, str]):
    """Giả lập hàm OCR hoặc hàm đọc bảng, hình: ghi lại các trang được hỏi, trả kết quả cho sẵn."""
    calls = []

    def read(file_bytes, page_numbers, on_progress=None):
        calls.append(page_numbers)
        return result

    read.calls = calls
    return read


def test_process_pdf_rejects_pdf_without_text(db):
    ocr = fake_reader({})  # OCR cũng không thấy chữ
    with pytest.raises(DocumentError, match="không có chữ"):
        process_pdf(db, "trang.pdf", blank_pdf([], 1), ocr_fn=ocr)
    assert ocr.calls == [[1]]


def test_scanned_pages_are_read_by_ocr(db):
    ocr = fake_reader({1: "Chu doc tu anh trang mot", 2: "Chu doc tu anh trang hai"})
    doc = process_pdf(db, "scan.pdf", blank_pdf([], 2), ocr_fn=ocr)
    chunks = document_service.get_chunks(db, doc.id)
    assert [(c.page_number, c.content) for c in chunks] == [
        (1, "Chu doc tu anh trang mot"),
        (2, "Chu doc tu anh trang hai"),
    ]


def test_ocr_only_runs_on_pages_without_text(db):
    ocr = fake_reader({2: "Trang scan duoc OCR doc"})
    doc = process_pdf(db, "tron.pdf", blank_pdf(["Trang co san lop chu Python"], 1), ocr_fn=ocr)
    assert ocr.calls == [[2]]
    contents = [c.content for c in document_service.get_chunks(db, doc.id)]
    assert "Python" in contents[0] and contents[1] == "Trang scan duoc OCR doc"


def test_ocr_failure_saves_nothing(db):
    def broken_ocr(file_bytes, page_numbers, on_progress=None):
        raise OcrError("Gemini qua tai")

    with pytest.raises(DocumentError, match="Gemini qua tai"):
        process_pdf(db, "scan.pdf", blank_pdf([], 1), ocr_fn=broken_ocr)
    assert document_service.list_documents(db) == []


def test_split_lines_repeats_table_header():
    rows = [f"| {year} | {year - 1700} |" for year in range(2000, 2010)]
    text = "Bảng: GDP\n| Năm | GDP |\n|---|---|\n" + "\n".join(rows) + "\n\nHình: biểu đồ cột"
    chunks = split_lines(text, chunk_size=60)
    assert len(chunks) == 6 and all(len(c) <= 60 for c in chunks)
    assert all(c.startswith("| Năm | GDP |\n|---|---|\n") for c in chunks[1:])  # đoạn sau có lại dòng tên cột
    assert all(any(row in c for c in chunks) for row in rows)  # không hàng nào bị cắt hay mất
    assert chunks[-1].endswith("\n\nHình: biểu đồ cột")
    assert [len(c) for c in split_lines("x" * 150, chunk_size=60)] == [60, 60, 54]  # dòng quá dài: cắt như chữ


def test_tables_and_figures_become_chunks_on_their_page(db, monkeypatch):
    monkeypatch.setattr(document_service, "find_visual_pages", lambda file_bytes, pages: [2])
    reader = fake_reader({2: "| Năm | GDP |\n|---|---|\n| 2020 | 271 |"})
    doc = process_pdf(db, "kinh_te.pdf", make_pdf(["Trang mot noi ve kinh te", "Trang hai co bang so lieu GDP"]), visual_fn=reader)
    assert reader.calls == [[2]]
    chunks = document_service.get_chunks(db, doc.id)
    assert [(c.page_number, c.chunk_index) for c in chunks] == [(1, 0), (2, 1), (2, 2)]
    assert chunks[2].content == f"{document_service.VISUAL_PREFIX}\n| Năm | GDP |\n|---|---|\n| 2020 | 271 |"
    assert doc.chunk_count == 3


def test_scanned_pages_are_not_read_again_for_visuals(db, monkeypatch):
    monkeypatch.setattr(document_service, "find_visual_pages", lambda file_bytes, pages: [n for n, _ in pages])
    reader = fake_reader({})
    pdf = blank_pdf(["Trang co san lop chu Python"], 1)
    process_pdf(db, "tron.pdf", pdf, ocr_fn=fake_reader({2: "Chu OCR"}), visual_fn=reader)
    assert reader.calls == [[1]]  # trang 2 là trang scan, OCR đã đọc cả trang


def test_visual_reading_can_be_turned_off(db, monkeypatch):
    monkeypatch.setattr(document_service, "find_visual_pages", lambda file_bytes, pages: [1])
    doc = process_pdf(db, "a.pdf", make_pdf(["Trang mot noi ve Python"]), read_visuals=False)  # fixture chặn gọi Gemini
    assert doc.chunk_count == 1


def test_visual_failure_saves_nothing(db, monkeypatch):
    monkeypatch.setattr(document_service, "find_visual_pages", lambda file_bytes, pages: [1])

    def broken(file_bytes, page_numbers, on_progress=None):
        raise VisualError("Gemini qua tai")

    with pytest.raises(DocumentError, match="Gemini qua tai"):
        process_pdf(db, "a.pdf", make_pdf(["Trang mot noi ve Python"]), visual_fn=broken)
    assert document_service.list_documents(db) == []
