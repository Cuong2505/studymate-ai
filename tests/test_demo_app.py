"""Giao diện (bản demo và bản đầy đủ): chạy ứng dụng thật bằng AppTest của Streamlit.

Database, FAISS và thư mục upload nằm trong thư mục tạm của test; Gemini được thay bằng hàm giả.
Ứng dụng có 5 trang (st.navigation); at.switch_page(...) mở một trang như khi bấm ở thanh bên.
"""

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.errors import AppTestError

from app import database, document_service, embedding_service, quiz_service, rag_service
from app.database import Base
from app.document_service import list_documents
from app.embedding_service import EmbeddingError, indexed_ids
from app.models import Question, Topic
from app.rag_service import RagAnswer, Source
from ui import common

ROOT = Path(__file__).resolve().parent.parent
SEED_DIR = ROOT / "demo_seed"
APP_FILE = ROOT / "streamlit_app.py"
PAGES = {
    "tong_quan": "ui/tong_quan.py",
    "tai_lieu": "ui/tai_lieu.py",
    "hoi_dap": "ui/hoi_dap.py",
    "quiz": "ui/quiz.py",
    "phan_tich": "ui/phan_tich.py",
}


@pytest.fixture
def demo(tmp_path, monkeypatch, fake_embed):
    engine = create_engine(f"sqlite:///{tmp_path / 'demo.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    monkeypatch.setattr(database, "SessionLocal", session_factory)
    monkeypatch.setattr(database, "init_db", lambda: None)
    monkeypatch.setattr(document_service, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(embedding_service, "INDEX_PATH", tmp_path / "faiss" / "chunks.faiss")
    # Mặc định bỏ dữ liệu làm sẵn của bản demo, để các test bắt đầu từ 3 PDF mẫu; test riêng bật lại.
    monkeypatch.setattr(common, "SEED_DIR", tmp_path / "no_seed")

    calls = {"embed": 0, "answer": 0, "embed_fails": False, "questions": []}

    def embed(texts, task_type):
        if calls["embed_fails"]:
            raise EmbeddingError("Gemini đang quá tải.")
        calls["embed"] += 1
        return fake_embed(texts, task_type)

    real_index_document = embedding_service.index_document
    monkeypatch.setattr(embedding_service, "index_document", lambda db, doc_id: real_index_document(db, doc_id, embed))

    def answer(db, question):
        calls["answer"] += 1
        calls["questions"].append(question)
        if "TCP" in question:
            source = Source(number=1, filename="mang_may_tinh.pdf", page_number=4,
                            content="TCP bắt tay ba bước: SYN, SYN-ACK, ACK.", score=0.9)
            return RagAnswer(answer="Gồm SYN, SYN-ACK và ACK [1].", found=True, sources=[source])
        return RagAnswer(answer="Tài liệu không có thông tin này.", found=False)

    def generate(db, topic_id, num, difficulty):
        chunk = db.get(Topic, topic_id).document.chunks[0]
        question = Question(topic_id=topic_id, chunk_id=chunk.id, difficulty=difficulty, question_text="1 + 1 = ?",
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


def open_page(at: AppTest, name: str) -> AppTest:
    return at.switch_page(PAGES[name]).run()


def sidebar_progress(at: AppTest) -> list[str]:
    return [p.text for p in at.sidebar.get("progress")]


def add_topics(session_factory):
    with session_factory() as db:
        for doc in list_documents(db):
            db.add(Topic(document_id=doc.id, name="Chủ đề chung"))
        db.commit()


@pytest.mark.parametrize("demo_mode", [True, False])
def test_every_page_renders(demo, demo_mode):
    new_session, _, _ = demo
    at = new_session(demo_mode)
    titles = {
        "tong_quan": "Tổng quan",
        "tai_lieu": "Tài liệu",
        "hoi_dap": "Hỏi đáp",
        "quiz": "Quiz",
        "phan_tich": "Phân tích học tập",
    }
    for name, title in titles.items():
        open_page(at, name)
        assert not at.exception, name
        assert any(m.value.startswith("## ") and m.value.endswith(title) for m in at.markdown), name


def test_sidebar_shows_mode_and_demo_quota(demo):
    new_session, _, _ = demo
    at = new_session()
    assert any("Demo" in m.value for m in at.sidebar.markdown)
    assert sidebar_progress(at) == ["Câu hỏi còn lại: 10/10", "Lượt tạo quiz còn lại: 2/2"]

    at = new_session(demo_mode=False)
    assert any("Đầy đủ" in m.value for m in at.sidebar.markdown)
    assert sidebar_progress(at) == []  # bản đầy đủ không giới hạn lượt


def test_demo_loads_samples_and_hides_upload_and_delete(demo):
    new_session, session_factory, calls = demo
    at = new_session()
    assert not at.exception
    assert os.environ["GEMINI_API_KEY"] == "khoa-tu-secrets"  # khóa lấy từ st.secrets
    with session_factory() as db:
        docs = list_documents(db)
        assert sorted(d.filename for d in docs) == ["mang_may_tinh.pdf", "python_co_ban.pdf", "sql_co_ban.pdf"]
        assert indexed_ids() == {c.id for d in docs for c in d.chunks}
        counts = [f"{d.page_count} trang" for d in docs] + [f"{d.chunk_count} đoạn" for d in docs]

    open_page(at, "tai_lieu")
    assert not at.get("file_uploader")
    assert not any(b.label in ("Xóa vĩnh viễn", "Xử lý tài liệu") for b in at.button)
    page_text = " ".join(m.value for m in at.markdown)
    assert all(c in page_text for c in counts)  # số trang, số đoạn lấy từ database

    embed_calls = calls["embed"]
    assert not new_session().exception  # người xem thứ hai: không thêm trùng, không tạo embedding lại
    assert calls["embed"] == embed_calls
    with session_factory() as db:
        assert len(list_documents(db)) == 3


def test_normal_mode_keeps_upload_and_delete(demo):
    new_session, session_factory, _ = demo
    at = open_page(new_session(demo_mode=False), "tai_lieu")
    assert at.get("file_uploader")
    with session_factory() as db:
        assert list_documents(db) == []  # chế độ thường không tự nạp tài liệu mẫu
    button(at, "Dùng 3 tài liệu mẫu").click().run()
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


def seed_count(table: str) -> int:
    with closing(sqlite3.connect(SEED_DIR / "seed.db")) as con:
        return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_demo_starts_from_the_prepared_seed(demo, monkeypatch):
    new_session, session_factory, calls = demo
    monkeypatch.setattr(common, "SEED_DIR", SEED_DIR)
    at = new_session()
    assert not at.exception
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Tài liệu"] == str(seed_count("documents"))
    assert metrics["Lần làm quiz"] == str(seed_count("quiz_attempts"))
    assert any("dữ liệu mẫu" in c.value for c in at.caption)  # nói rõ lịch sử có sẵn là dữ liệu mẫu
    assert calls["embed"] == 0  # embedding có sẵn trong chỉ mục, không gọi Gemini
    with session_factory() as db:
        assert indexed_ids() == {c.id for d in list_documents(db) for c in d.chunks}

    at = open_page(at, "hoi_dap")
    wiki = json.loads((ROOT / "evaluation" / "wiki" / "questions.json").read_text(encoding="utf-8"))
    tables = {q["question"] for q in wiki if q["type"] == "table"}
    labels = [b.label for b in at.button if b.key and b.key.startswith("suggest_")]
    assert any(label in tables for label in labels)  # gợi ý có câu hỏi về bảng số liệu

    assert common.restore_demo_seed() is False  # đã có dữ liệu mẫu thì không chép lại


def test_demo_seed_never_replaces_other_documents(demo, monkeypatch):
    _, session_factory, _ = demo
    monkeypatch.setattr(common, "SEED_DIR", SEED_DIR)
    pdf = (ROOT / "samples" / "cau_truc_du_lieu.pdf").read_bytes()
    with session_factory() as db:
        document_service.process_pdf(db, "cau_truc_du_lieu.pdf", pdf, read_visuals=False)
    assert common.restore_demo_seed() is False
    with session_factory() as db:
        assert [d.filename for d in list_documents(db)] == ["cau_truc_du_lieu.pdf"]


def test_qa_is_a_chat_with_expandable_sources(demo):
    new_session, _, calls = demo
    at = open_page(new_session(), "hoi_dap")
    assert any("độc lập" in i.value for i in at.info)  # nói rõ không nhớ câu hỏi trước

    at.chat_input[0].set_value("Bắt tay ba bước của TCP gồm gì?").run()
    assert not at.exception
    assert calls["questions"] == ["Bắt tay ba bước của TCP gồm gì?"]
    assert [m.name for m in at.chat_message] == ["user", "assistant"]
    assert [e.label for e in at.chat_message[1].expander] == ["[1] mang_may_tinh.pdf · trang 4"]
    assert "Câu hỏi gợi ý" in [e.label for e in at.expander]  # gợi ý thu gọn khi đã có hội thoại
    assert sidebar_progress(at)[0] == "Câu hỏi còn lại: 9/10"

    at.chat_input[0].set_value("Python có lớp không?").run()  # câu thứ hai: trả lời riêng, không kèm câu trước
    assert calls["questions"][-1] == "Python có lớp không?"
    assert len(at.chat_message) == 4


def test_qa_suggestions_come_from_the_evaluation_set(demo):
    new_session, _, calls = demo
    at = open_page(new_session(), "hoi_dap")
    dataset = json.loads((ROOT / "evaluation" / "dataset.json").read_text(encoding="utf-8"))
    known = {q["question"] for q in dataset["answerable"]}
    suggestions = [b for b in at.button if b.key and b.key.startswith("suggest_")]
    assert suggestions and all(b.label in known for b in suggestions)

    suggestions[0].click().run()
    assert calls["questions"] == [suggestions[0].label]


def test_demo_limits_questions_per_session(demo):
    new_session, _, calls = demo
    at = open_page(new_session(), "hoi_dap")
    for _ in range(10):
        at.chat_input[0].set_value("TCP là gì?").run()
    assert calls["answer"] == 10
    assert any("dùng hết 10 câu hỏi" in w.value for w in at.warning)
    assert at.chat_input[0].disabled
    assert sidebar_progress(at)[0] == "Câu hỏi còn lại: 0/10"

    with pytest.raises(AppTestError):  # ô nhập bị khóa, người xem không gửi được câu thứ 11
        at.chat_input[0].set_value("UDP là gì?")
    assert all(b.disabled for b in at.button if b.key and b.key.startswith("suggest_"))
    assert calls["answer"] == 10

    assert not open_page(new_session(), "hoi_dap").chat_input[0].disabled  # phiên mới có lượt mới


def test_demo_limits_quiz_generation_per_session(demo):
    new_session, session_factory, _ = demo
    at = new_session()
    add_topics(session_factory)
    open_page(at, "quiz")
    for _ in range(2):
        assert not button(at, "Tạo quiz").disabled
        button(at, "Tạo quiz").click().run()
        button(at, "Bỏ bài này, tạo quiz khác").click().run()
    assert button(at, "Tạo quiz").disabled
    assert any("dùng hết 2 lần tạo quiz" in w.value for w in at.warning)
    assert sidebar_progress(at)[1] == "Lượt tạo quiz còn lại: 0/2"


def test_quiz_result_then_overview_and_analytics_use_real_data(demo):
    new_session, session_factory, _ = demo
    at = new_session()
    add_topics(session_factory)
    open_page(at, "quiz")
    button(at, "Tạo quiz").click().run()
    at.radio[0].set_value(0)  # chọn A. 1 (sai)
    button(at, "Nộp bài").click().run()
    assert not at.exception
    assert at.metric[0].value == "0%"
    page_text = " ".join(m.value for m in at.markdown)
    assert "**Đáp án đúng:** B. 2" in page_text and "**Giải thích:** Phép cộng." in page_text

    open_page(at, "tong_quan")
    metrics = {m.label: m.value for m in at.metric}
    assert metrics == {"Tài liệu": "3", "Chủ đề đã luyện": "1/3", "Lần làm quiz": "1", "Tỷ lệ đúng chung": "0%"}

    open_page(at, "phan_tich")
    assert not at.exception
    page_text = " ".join(m.value for m in at.markdown)
    assert "**Trang cần đọc lại:** 1" in page_text  # trang nguồn của câu trả lời sai
