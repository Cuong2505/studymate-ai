"""Bản demo (STUDYMATE_DEMO): chạy giao diện thật bằng AppTest của Streamlit.

Database, FAISS và thư mục upload nằm trong thư mục tạm của test; Gemini được thay bằng hàm giả.
"""

import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from streamlit.testing.v1 import AppTest

from app import database, document_service, embedding_service, quiz_service, rag_service
from app.database import Base
from app.document_service import list_documents
from app.embedding_service import EmbeddingError, indexed_ids
from app.models import Question, Topic
from app.rag_service import RagAnswer

APP_FILE = Path(__file__).resolve().parent.parent / "streamlit_app.py"


@pytest.fixture
def demo(tmp_path, monkeypatch, fake_embed):
    engine = create_engine(f"sqlite:///{tmp_path / 'demo.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    monkeypatch.setattr(database, "SessionLocal", session_factory)
    monkeypatch.setattr(database, "init_db", lambda: None)
    monkeypatch.setattr(document_service, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(embedding_service, "INDEX_PATH", tmp_path / "faiss" / "chunks.faiss")

    calls = {"embed": 0, "answer": 0, "embed_fails": False}

    def embed(texts, task_type):
        if calls["embed_fails"]:
            raise EmbeddingError("Gemini đang quá tải.")
        calls["embed"] += 1
        return fake_embed(texts, task_type)

    real_index_document = embedding_service.index_document
    monkeypatch.setattr(embedding_service, "index_document", lambda db, doc_id: real_index_document(db, doc_id, embed))

    def answer(db, question):
        calls["answer"] += 1
        return RagAnswer(answer="Tài liệu không có thông tin này.", found=False)

    def generate(db, topic_id, num, difficulty):
        question = Question(topic_id=topic_id, difficulty=difficulty, question_text="1 + 1 = ?",
                            options=["1", "2", "3", "4"], correct_index=1, explanation="Phép cộng.")
        db.add(question)
        db.commit()
        return [question], []

    monkeypatch.setattr(rag_service, "answer_question", answer)
    monkeypatch.setattr(quiz_service, "generate_quiz", generate)
    # Ứng dụng chép khóa từ st.secrets vào biến môi trường. setenv rồi delenv để pytest xóa nó sau test.
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.delenv("GEMINI_API_KEY")

    def new_session(demo_mode: bool = True) -> AppTest:
        """Mỗi AppTest là một phiên mới, như một người xem mới mở trang."""
        at = AppTest.from_file(str(APP_FILE), default_timeout=30)
        at.secrets["STUDYMATE_DEMO"] = demo_mode
        at.secrets["GEMINI_API_KEY"] = "khoa-tu-secrets"
        return at.run()

    return new_session, session_factory, calls


def button(at: AppTest, label: str):
    return next(b for b in at.button if b.label == label)


def test_demo_loads_samples_and_hides_upload_and_delete(demo):
    new_session, session_factory, calls = demo
    at = new_session()
    assert not at.exception
    assert os.environ["GEMINI_API_KEY"] == "khoa-tu-secrets"  # khóa lấy từ st.secrets
    with session_factory() as db:
        docs = list_documents(db)
        assert sorted(d.filename for d in docs) == ["mang_may_tinh.pdf", "python_co_ban.pdf", "sql_co_ban.pdf"]
        assert indexed_ids() == {c.id for d in docs for c in d.chunks}
    assert not at.get("file_uploader")
    assert not any(b.label in ("Xóa vĩnh viễn", "Xử lý tài liệu") for b in at.button)

    embed_calls = calls["embed"]
    assert not new_session().exception  # người xem thứ hai: không thêm trùng, không tạo embedding lại
    assert calls["embed"] == embed_calls
    with session_factory() as db:
        assert len(list_documents(db)) == 3


def test_normal_mode_keeps_upload_and_delete(demo):
    new_session, session_factory, _ = demo
    at = new_session(demo_mode=False)
    assert at.get("file_uploader")
    with session_factory() as db:
        assert list_documents(db) == []  # chế độ thường không tự nạp tài liệu mẫu
    button(at, "✨ Dùng 3 tài liệu mẫu").click().run()
    assert not at.exception
    assert sum(b.label == "Xóa vĩnh viễn" for b in at.button) == 3


def test_demo_retries_embedding_in_the_next_session(demo):
    new_session, session_factory, calls = demo
    calls["embed_fails"] = True
    at = new_session()
    assert any("Chưa chuẩn bị xong" in w.value for w in at.warning)
    assert indexed_ids() == set()

    calls["embed_fails"] = False
    assert not new_session().exception
    with session_factory() as db:
        docs = list_documents(db)
        assert len(docs) == 3
        assert indexed_ids() == {c.id for d in docs for c in d.chunks}


def test_demo_limits_questions_per_session(demo):
    new_session, _, calls = demo
    at = new_session()
    for _ in range(10):
        next(t for t in at.text_input if t.label == "Câu hỏi").input("TCP là gì?")
        button(at, "Hỏi").click().run()
    assert calls["answer"] == 10
    assert any("dùng hết 10 câu hỏi" in w.value for w in at.warning)

    next(t for t in at.text_input if t.label == "Câu hỏi").input("UDP là gì?")
    button(at, "Hỏi").click().run()
    assert calls["answer"] == 10  # câu thứ 11 không gọi AI
    assert button(at, "Hỏi").disabled

    assert not button(new_session(), "Hỏi").disabled  # phiên mới có lượt mới


def test_demo_limits_quiz_generation_per_session(demo):
    new_session, session_factory, _ = demo
    at = new_session()
    with session_factory() as db:
        for doc in list_documents(db):
            db.add(Topic(document_id=doc.id, name="Chủ đề chung"))
        db.commit()
    at.run()
    for _ in range(2):
        assert not button(at, "Tạo quiz").disabled
        button(at, "Tạo quiz").click().run()
        button(at, "Bỏ bài này, tạo quiz khác").click().run()
    assert button(at, "Tạo quiz").disabled
    assert any("dùng hết 2 lần tạo quiz" in w.value for w in at.warning)
