"""Giai đoạn 2: biến chunk thành vector (embedding) và tìm kiếm bằng FAISS.

Quy ước quan trọng: ID của vector trong FAISS chính là DocumentChunk.id trong SQLite.
Nhờ vậy, khi FAISS trả về ID, ta lấy đúng chunk (và tên tài liệu, số trang) từ database.
"""

import os
from typing import Callable

import faiss
import numpy as np
from sqlalchemy.orm import Session

from app.config import ApiKeyError, get_gemini_client
from app.database import STORAGE_DIR
from app.models import DocumentChunk

INDEX_PATH = STORAGE_DIR / "faiss_index" / "chunks.faiss"
EMBEDDING_DIM = 768  # độ dài mỗi vector
BATCH_SIZE = 100  # số đoạn gửi lên API trong một lần gọi
DEFAULT_MODEL = "gemini-embedding-001"

# Hàm embedding nhận (danh sách chữ, loại nhiệm vụ) và trả về ma trận vector.
EmbedFn = Callable[[list[str], str], np.ndarray]


class EmbeddingError(Exception):
    """Lỗi có thể hiển thị thẳng cho người dùng."""


def gemini_embed(texts: list[str], task_type: str) -> np.ndarray:
    """Gọi Gemini để tạo embedding. task_type: RETRIEVAL_DOCUMENT hoặc RETRIEVAL_QUERY."""
    from google.genai import types

    try:
        client = get_gemini_client()
    except ApiKeyError as exc:
        raise EmbeddingError(str(exc)) from exc
    model = os.environ.get("GEMINI_EMBEDDING_MODEL", DEFAULT_MODEL)
    config = types.EmbedContentConfig(task_type=task_type, output_dimensionality=EMBEDDING_DIM)
    vectors = []
    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start : start + BATCH_SIZE]
        try:
            response = client.models.embed_content(model=model, contents=batch, config=config)
        except Exception as exc:
            raise EmbeddingError(f"Gọi Gemini để tạo embedding thất bại: {exc}") from exc
        vectors.extend(e.values for e in response.embeddings)
    return np.array(vectors, dtype="float32").reshape(-1, EMBEDDING_DIM)


def _normalize(vectors: np.ndarray) -> np.ndarray:
    """Đưa mọi vector về độ dài 1, để tích vô hướng chính là độ giống nhau cosine."""
    vectors = np.ascontiguousarray(vectors, dtype="float32")
    faiss.normalize_L2(vectors)
    return vectors


def load_index(path=None) -> faiss.Index:
    path = path or INDEX_PATH
    if path.exists():
        return faiss.read_index(str(path))
    # IndexFlatIP: so sánh bằng tích vô hướng. IndexIDMap2: cho phép tự đặt ID cho vector.
    return faiss.IndexIDMap2(faiss.IndexFlatIP(EMBEDDING_DIM))


def save_index(index: faiss.Index, path=None) -> None:
    path = path or INDEX_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    faiss.write_index(index, str(path))


def index_document(db: Session, document_id: int, embed_fn: EmbedFn = gemini_embed, path=None) -> int:
    """Tạo embedding cho mọi chunk của một tài liệu và lưu vào FAISS. Trả về số vector đã thêm."""
    chunks = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index)
        .all()
    )
    if not chunks:
        return 0
    vectors = _normalize(embed_fn([c.content for c in chunks], "RETRIEVAL_DOCUMENT"))
    ids = np.array([c.id for c in chunks], dtype="int64")

    index = load_index(path)
    index.remove_ids(ids)  # xóa bản cũ nếu tài liệu đã được index, tránh trùng lặp
    index.add_with_ids(vectors, ids)
    save_index(index, path)
    return len(ids)


def indexed_ids(path=None) -> set[int]:
    """ID của các chunk đã có vector trong FAISS."""
    index = load_index(path)  # giữ biến này: id_map nằm trong index, index bị giải phóng thì id_map hỏng
    return set(faiss.vector_to_array(index.id_map).tolist())


def remove_vectors(chunk_ids: list[int], path=None) -> None:
    """Xóa vector của các chunk khỏi FAISS (dùng khi xóa tài liệu)."""
    path = path or INDEX_PATH
    if not chunk_ids or not path.exists():
        return
    index = load_index(path)
    index.remove_ids(np.array(chunk_ids, dtype="int64"))
    save_index(index, path)


def search(
    db: Session, query: str, k: int = 5, embed_fn: EmbedFn = gemini_embed, path=None
) -> list[tuple[DocumentChunk, float]]:
    """Tìm k chunk giống câu hỏi nhất. Trả về danh sách (chunk, điểm giống nhau từ -1 đến 1)."""
    index = load_index(path)
    if index.ntotal == 0 or not query.strip():
        return []
    query_vector = _normalize(embed_fn([query], "RETRIEVAL_QUERY"))
    scores, ids = index.search(query_vector, min(k, index.ntotal))

    results = []
    for chunk_id, score in zip(ids[0], scores[0]):
        if chunk_id == -1:  # FAISS dùng -1 khi không đủ kết quả
            continue
        chunk = db.get(DocumentChunk, int(chunk_id))
        if chunk is not None:  # bỏ qua vector của chunk đã bị xóa khỏi database
            results.append((chunk, float(score)))
    return results
