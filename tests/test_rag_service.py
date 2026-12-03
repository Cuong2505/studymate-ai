from types import SimpleNamespace

import pytest

from app import config, rag_service
from app.embedding_service import index_document
from app.rag_service import NOT_FOUND_MARKER, NOT_FOUND_MESSAGE, RagError, answer_question, cited_numbers

# Các fixture db, index_path, fake_embed, add_document nằm trong tests/conftest.py


@pytest.fixture
def indexed(db, index_path, fake_embed, add_document):
    """Hai tài liệu mẫu đã được đưa vào FAISS."""
    python_doc = add_document("python.pdf", ["vong lap for lap qua danh sach", "ham def dung lai code"])
    sql_doc = add_document("sql.pdf", ["cau lenh select lay du lieu tu bang"])
    index_document(db, python_doc.id, embed_fn=fake_embed, path=index_path)
    index_document(db, sql_doc.id, embed_fn=fake_embed, path=index_path)


def ask(db, index_path, fake_embed, question, generate_fn, k=2):
    return answer_question(
        db, question, k=k, embed_fn=fake_embed, generate_fn=generate_fn, index_path=index_path
    )


def test_answer_has_sources_matching_citations(db, index_path, fake_embed, indexed):
    seen = {}

    def fake_llm(system_prompt, user_prompt):
        seen["system"], seen["user"] = system_prompt, user_prompt
        return "Lenh select dung de lay du lieu [1]."

    result = ask(db, index_path, fake_embed, "cau lenh select lam gi", fake_llm)

    assert result.found is True
    assert result.answer == "Lenh select dung de lay du lieu [1]."
    assert len(result.sources) == 1
    assert result.sources[0].number == 1
    assert result.sources[0].filename == "sql.pdf"
    assert result.sources[0].page_number == 1
    # LLM nhận được câu hỏi, đoạn tài liệu kèm số [1], và quy tắc chống bịa
    assert "cau lenh select lam gi" in seen["user"]
    assert "[1] (sql.pdf, trang 1)" in seen["user"]
    assert NOT_FOUND_MARKER in seen["system"]


def test_llm_says_not_enough_information(db, index_path, fake_embed, indexed):
    result = ask(db, index_path, fake_embed, "thu do nuoc phap", lambda s, u: NOT_FOUND_MARKER)
    assert result.found is False
    assert result.answer == NOT_FOUND_MESSAGE
    assert result.sources == []


def test_empty_index_does_not_call_llm(db, index_path, fake_embed):
    def llm_must_not_run(system_prompt, user_prompt):
        raise AssertionError("Không được gọi LLM khi không có tài liệu")

    result = ask(db, index_path, fake_embed, "python la gi", llm_must_not_run)
    assert result.found is False


def test_empty_question_raises(db, index_path, fake_embed):
    with pytest.raises(RagError):
        ask(db, index_path, fake_embed, "   ", lambda s, u: "x")


def test_cited_numbers_ignores_invalid_and_duplicates():
    assert cited_numbers("A [2] B [1][2] C [9] D [0]", max_number=3) == [2, 1]
    assert cited_numbers("khong trich nguon", max_number=3) == []


def test_gemini_generate_without_key_raises(monkeypatch):
    monkeypatch.setattr(config, "load_env", lambda: None)  # không đọc .env thật
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(RagError):
        rag_service.gemini_generate("he thong", "cau hoi")


def test_gemini_generate_sends_system_prompt(monkeypatch):
    seen = {}

    def fake_generate_content(model, contents, config):
        seen["model"], seen["contents"], seen["system"] = model, contents, config.system_instruction
        return SimpleNamespace(text="tra loi")

    client = SimpleNamespace(models=SimpleNamespace(generate_content=fake_generate_content))
    monkeypatch.setattr(rag_service, "get_gemini_client", lambda: client)
    monkeypatch.delenv("GEMINI_CHAT_MODEL", raising=False)

    assert rag_service.gemini_generate("he thong", "cau hoi") == "tra loi"
    assert seen == {"model": rag_service.DEFAULT_CHAT_MODEL, "contents": "cau hoi", "system": "he thong"}
