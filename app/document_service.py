import io
import uuid
from pathlib import Path
from typing import Callable

from pypdf import PdfReader
from sqlalchemy.orm import Session

from app.database import UPLOAD_DIR, file_sha256
from app.embedding_service import remove_vectors
from app.models import Document, DocumentChunk, QuizAttempt, Topic
from app.ocr_service import OcrError, OcrFn, gemini_ocr
from app.visual_service import VisualError, VisualFn, find_visual_pages, gemini_read_visuals

MAX_FILE_SIZE_MB = 50
CHUNK_SIZE = 1000  # số ký tự tối đa trong một chunk
CHUNK_OVERLAP = 200  # số ký tự lặp lại giữa hai chunk liền nhau
MIN_PAGE_CHARS = 20  # trang có ít chữ hơn số này được coi là ảnh scan, cần OCR
VISUAL_CHUNK_SIZE = 2000  # đoạn bảng, hình dài hơn đoạn chữ để một bảng ít bị cắt ngang
VISUAL_PREFIX = "[Bảng, hình do Gemini đọc từ ảnh trang]"


class DocumentError(Exception):
    """Lỗi có thể hiển thị thẳng cho người dùng."""


def split_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    """Chia văn bản thành các đoạn (chunk) có phần gối đầu để không cắt mất ngữ cảnh."""
    if overlap >= chunk_size:
        raise ValueError("overlap phải nhỏ hơn chunk_size")
    text = " ".join(text.split())  # gom khoảng trắng và xuống dòng thừa
    if not text:
        return []
    chunks = []
    step = chunk_size - overlap
    for start in range(0, len(text), step):
        piece = text[start : start + chunk_size].strip()
        if piece:
            chunks.append(piece)
        if start + chunk_size >= len(text):
            break
    return chunks


def split_lines(text: str, chunk_size: int = VISUAL_CHUNK_SIZE) -> list[str]:
    """Chia nội dung bảng, hình theo dòng, giữ xuống dòng để bảng markdown không vỡ.

    Bảng dài bị cắt sang đoạn sau thì đoạn sau lặp lại dòng tên cột, để vẫn biết mỗi cột là gì.
    """
    chunks: list[str] = []
    current: list[str] = []
    header: list[str] = []  # dòng tên cột và dòng |---| của bảng đang đọc
    previous = ""
    for line in (raw.strip() for raw in text.splitlines()):
        is_row = line.startswith("|")
        if is_row and not previous.startswith("|"):
            header = [line]  # dòng đầu của một bảng mới
        elif is_row and len(header) == 1:
            header.append(line)
        body_row = is_row and len(header) == 2 and line not in header
        previous = line
        if not line:  # giữ một dòng trống ngăn cách các khối
            if current and current[-1]:
                current.append("")
            continue
        if len(line) > chunk_size:  # một khối chữ quá dài: cắt như văn bản thường
            chunks.append("\n".join(current))
            chunks.extend(split_text(line, chunk_size, chunk_size // 5))
            current = []
            continue
        if current and len("\n".join(current)) + 1 + len(line) > chunk_size:
            chunks.append("\n".join(current))
            current = header.copy() if body_row else []
        current.append(line)
    chunks.append("\n".join(current))
    return [chunk.strip() for chunk in chunks if chunk.strip()]


def extract_pages(file_bytes: bytes) -> list[tuple[int, str]]:
    """Đọc PDF, trả về danh sách (số trang, nội dung chữ). Số trang bắt đầu từ 1."""
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        if reader.is_encrypted:
            raise DocumentError("PDF đang đặt mật khẩu, hãy gỡ mật khẩu rồi tải lại.")
        pages = []
        for number, page in enumerate(reader.pages, start=1):
            pages.append((number, page.extract_text() or ""))
        return pages
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError("Không đọc được file này, có thể file PDF bị hỏng.") from exc


def process_pdf(
    db: Session,
    filename: str,
    file_bytes: bytes,
    ocr_fn: OcrFn | None = None,
    on_ocr_progress: Callable[[int, int], None] | None = None,
    read_visuals: bool = True,
    visual_fn: VisualFn | None = None,
    on_visual_progress: Callable[[int, int], None] | None = None,
) -> Document:
    """Kiểm tra, lưu file, trích chữ (OCR các trang scan), đọc bảng và hình, chia chunk và ghi vào database."""
    if not filename.lower().endswith(".pdf"):
        raise DocumentError("Chỉ hỗ trợ file PDF.")
    if not file_bytes:
        raise DocumentError("File rỗng.")
    if len(file_bytes) > MAX_FILE_SIZE_MB * 1024 * 1024:
        raise DocumentError(f"File quá lớn, tối đa {MAX_FILE_SIZE_MB} MB.")
    if not file_bytes.startswith(b"%PDF"):
        raise DocumentError("File này không phải PDF hợp lệ.")

    file_hash = file_sha256(file_bytes)
    existing = db.query(Document).filter(Document.file_hash == file_hash).first()
    if existing is not None:
        raise DocumentError(f"Tài liệu này đã được tải lên trước đó (tên '{existing.filename}').")

    pages = extract_pages(file_bytes)
    scanned = [number for number, text in pages if len(text.strip()) < MIN_PAGE_CHARS]
    if scanned:  # trang không có lớp chữ (ảnh scan): nhờ Gemini đọc
        ocr = ocr_fn or gemini_ocr
        try:
            ocr_texts = ocr(file_bytes, scanned, on_ocr_progress)
        except OcrError as exc:
            raise DocumentError(f"Không đọc được chữ trong các trang scan. {exc}") from exc
        pages = [(number, ocr_texts.get(number) or text) for number, text in pages]
    if not any(text.strip() for _, text in pages):
        raise DocumentError("PDF không có chữ để đọc (kể cả sau khi nhận dạng chữ trong ảnh).")

    visuals: dict[int, str] = {}
    if read_visuals:  # trang có bảng hoặc hình: nhờ Gemini nhìn trang, chuyển bảng thành markdown, mô tả hình
        # trang scan đã được OCR đọc cả trang nên không gửi lại
        wanted = find_visual_pages(file_bytes, [(n, text) for n, text in pages if n not in scanned])
        if wanted:
            try:
                visuals = (visual_fn or gemini_read_visuals)(file_bytes, wanted, on_visual_progress)
            except VisualError as exc:
                raise DocumentError(
                    f"{exc} Nếu vẫn lỗi, có thể bỏ chọn đọc bảng và hình để chỉ lấy phần chữ."
                ) from exc

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    stored_path = UPLOAD_DIR / f"{uuid.uuid4().hex}.pdf"
    stored_path.write_bytes(file_bytes)

    document = Document(
        filename=Path(filename).name,
        stored_path=str(stored_path),
        file_hash=file_hash,
        page_count=len(pages),
    )
    chunk_index = 0
    for page_number, text in pages:
        pieces = split_text(text)
        # bảng, hình của trang thành đoạn riêng ngay sau phần chữ, cùng số trang để trích nguồn
        pieces += [f"{VISUAL_PREFIX}\n{piece}" for piece in split_lines(visuals.get(page_number, ""))]
        for piece in pieces:
            document.chunks.append(
                DocumentChunk(page_number=page_number, chunk_index=chunk_index, content=piece)
            )
            chunk_index += 1
    document.chunk_count = chunk_index

    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def delete_document(db: Session, document_id: int, index_path=None) -> None:
    """Xóa hẳn một tài liệu: vector trong FAISS, các chunk và bản ghi trong database, file PDF đã lưu."""
    document = db.get(Document, document_id)
    if document is None:
        raise DocumentError("Không tìm thấy tài liệu cần xóa.")
    remove_vectors([chunk.id for chunk in document.chunks], path=index_path)
    stored_path = Path(document.stored_path)
    # Xóa dữ liệu quiz gắn với tài liệu: lần làm bài (kèm câu trả lời), rồi chủ đề (kèm câu hỏi).
    topics = db.query(Topic).filter(Topic.document_id == document_id).all()
    topic_ids = [t.id for t in topics]
    for attempt in db.query(QuizAttempt).filter(QuizAttempt.topic_id.in_(topic_ids)).all():
        db.delete(attempt)
    for topic in topics:
        db.delete(topic)
    db.delete(document)  # cascade="all, delete-orphan" xóa luôn các chunk
    db.commit()
    stored_path.unlink(missing_ok=True)


def list_documents(db: Session) -> list[Document]:
    return db.query(Document).order_by(Document.created_at.desc()).all()


def get_chunks(db: Session, document_id: int) -> list[DocumentChunk]:
    return (
        db.query(DocumentChunk)
        .filter(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index)
        .all()
    )
