"""Fixture dùng chung cho nhiều file test. Pytest tự đọc file này."""

import zlib

import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.embedding_service import EMBEDDING_DIM
from app.models import Document, DocumentChunk


def _fake_embed(texts: list[str], task_type: str) -> np.ndarray:
    """Embedding giả để test không cần gọi API: mỗi từ bật một ô trong vector.

    Hai đoạn có chung từ thì vector giống nhau hơn, đủ để kiểm tra việc tìm kiếm.
    """
    vectors = np.zeros((len(texts), EMBEDDING_DIM), dtype="float32")
    for row, text in enumerate(texts):
        for word in text.lower().split():
            vectors[row, zlib.crc32(word.encode()) % EMBEDDING_DIM] += 1.0
    return vectors


@pytest.fixture
def fake_embed():
    return _fake_embed


@pytest.fixture
def db(tmp_path):
    from app import models  # noqa: F401  (để Base biết các bảng)

    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


@pytest.fixture
def index_path(tmp_path):
    return tmp_path / "faiss" / "chunks.faiss"


@pytest.fixture
def add_document(db):
    """Trả về hàm tạo nhanh một tài liệu, mỗi phần tử trong pages là một trang một chunk."""

    def _add(filename: str, pages: list[str]) -> Document:
        doc = Document(filename=filename, stored_path="x.pdf", page_count=len(pages))
        for i, text in enumerate(pages):
            doc.chunks.append(DocumentChunk(page_number=i + 1, chunk_index=i, content=text))
        doc.chunk_count = len(pages)
        db.add(doc)
        db.commit()
        return doc

    return _add
