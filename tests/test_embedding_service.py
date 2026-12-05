from types import SimpleNamespace

import pytest

from app import config, embedding_service
from app.embedding_service import EMBEDDING_DIM, EmbeddingError, index_document, indexed_ids, load_index, search

# Các fixture db, index_path, fake_embed, add_document nằm trong tests/conftest.py


def test_search_on_empty_index_returns_nothing(db, index_path, fake_embed):
    assert search(db, "python", embed_fn=fake_embed, path=index_path) == []


def test_faiss_ids_map_back_to_chunks(db, index_path, fake_embed, add_document):
    python_doc = add_document("python.pdf", ["vong lap for trong python", "ham def trong python"])
    sql_doc = add_document("sql.pdf", ["cau lenh select trong sql"])
    assert index_document(db, python_doc.id, embed_fn=fake_embed, path=index_path) == 2
    assert index_document(db, sql_doc.id, embed_fn=fake_embed, path=index_path) == 1

    results = search(db, "cau lenh select", k=1, embed_fn=fake_embed, path=index_path)
    chunk, score = results[0]
    assert chunk.document.filename == "sql.pdf"
    assert chunk.page_number == 1
    assert 0 < score <= 1.0001

    results = search(db, "ham def", k=1, embed_fn=fake_embed, path=index_path)
    assert results[0][0].id == python_doc.chunks[1].id
    assert results[0][0].page_number == 2


def test_reindexing_does_not_duplicate_vectors(db, index_path, fake_embed, add_document):
    doc = add_document("a.pdf", ["mot", "hai", "ba"])
    index_document(db, doc.id, embed_fn=fake_embed, path=index_path)
    index_document(db, doc.id, embed_fn=fake_embed, path=index_path)
    assert load_index(index_path).ntotal == 3


def test_index_is_saved_to_disk(db, index_path, fake_embed, add_document):
    doc = add_document("a.pdf", ["mot", "hai"])
    index_document(db, doc.id, embed_fn=fake_embed, path=index_path)
    assert index_path.exists()
    assert load_index(index_path).ntotal == 2  # đọc lại từ file vẫn đủ vector


def test_indexed_ids_lists_chunks_in_faiss(db, index_path, fake_embed, add_document):
    assert indexed_ids(index_path) == set()
    doc = add_document("a.pdf", ["mot", "hai"])
    add_document("b.pdf", ["ba"])  # chưa tạo embedding
    index_document(db, doc.id, embed_fn=fake_embed, path=index_path)
    assert indexed_ids(index_path) == {c.id for c in doc.chunks}


def test_search_skips_chunks_deleted_from_database(db, index_path, fake_embed, add_document):
    doc = add_document("a.pdf", ["python co ban"])
    index_document(db, doc.id, embed_fn=fake_embed, path=index_path)
    db.delete(doc)
    db.commit()
    assert search(db, "python", embed_fn=fake_embed, path=index_path) == []


def test_gemini_embed_without_key_raises(monkeypatch):
    monkeypatch.setattr(config, "load_env", lambda: None)  # không đọc .env thật
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(EmbeddingError):
        embedding_service.gemini_embed(["xin chao"], "RETRIEVAL_DOCUMENT")


def test_gemini_embed_sends_batches(monkeypatch):
    calls = []

    def fake_embed_content(model, contents, config):
        calls.append(len(contents))
        assert config.task_type == "RETRIEVAL_DOCUMENT"
        assert config.output_dimensionality == EMBEDDING_DIM
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.1] * EMBEDDING_DIM)] * len(contents))

    client = SimpleNamespace(models=SimpleNamespace(embed_content=fake_embed_content))
    monkeypatch.setattr(embedding_service, "get_gemini_client", lambda: client)

    vectors = embedding_service.gemini_embed([f"doan {i}" for i in range(150)], "RETRIEVAL_DOCUMENT")
    assert calls == [100, 50]
    assert vectors.shape == (150, EMBEDDING_DIM)
