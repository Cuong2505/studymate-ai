import json
from types import SimpleNamespace

import pytest

from app import quiz_service, rag_service
from app.document_service import delete_document
from app.embedding_service import index_document
from app.models import Question, QuizAttempt, Topic, UserAnswer
from app.quiz_service import (
    QuizError,
    generate_quiz,
    submit_quiz,
    suggest_topics,
    validate_question,
)

# Các fixture db, index_path, fake_embed, add_document nằm trong tests/conftest.py


def good_question(text="Vong lap for dung de lam gi?", source=1, correct=0):
    return {
        "question": text,
        "options": ["Duyet qua tung phan tu", "Dinh nghia ham", "Khai bao bien", "Ket thuc chuong trinh"],
        "correct_index": correct,
        "explanation": "Tai lieu noi vong lap for duyet qua tung phan tu.",
        "source": source,
    }


def llm_returning(payload):
    """AI giả: luôn trả về payload dưới dạng chữ JSON, và ghi lại lời nhắc nó nhận được."""
    calls = []

    def fake(system_prompt, user_prompt):
        calls.append((system_prompt, user_prompt))
        return payload if isinstance(payload, str) else json.dumps(payload)

    fake.calls = calls
    return fake


@pytest.fixture
def topic(db, add_document):
    doc = add_document("python.pdf", ["vong lap for duyet qua tung phan tu", "ham def dung lai code"])
    t = Topic(document_id=doc.id, name="vong lap")
    db.add(t)
    db.commit()
    return t


def make_quiz(db, topic, fake_embed, index_path, llm, n=3, difficulty="de"):
    return generate_quiz(
        db, topic.id, n, difficulty, embed_fn=fake_embed, generate_fn=llm, index_path=index_path
    )


# ---------- Chủ đề ----------


def test_suggest_topics_saves_and_reuses(db, add_document):
    doc = add_document("python.pdf", ["vong lap for", "ham def"])
    llm = llm_returning({"topics": ["Vòng lặp", "Hàm", "vòng lặp ", ""]})

    topics = suggest_topics(db, doc.id, generate_fn=llm)
    assert [t.name for t in topics] == ["Vòng lặp", "Hàm"]  # bỏ trùng và bỏ chủ đề rỗng

    again = suggest_topics(db, doc.id, generate_fn=llm)
    assert [t.id for t in again] == [t.id for t in topics]
    assert len(llm.calls) == 1  # lần hai dùng lại, không gọi AI


def test_suggest_topics_bad_json_raises(db, add_document):
    doc = add_document("a.pdf", ["noi dung"])
    with pytest.raises(QuizError):
        suggest_topics(db, doc.id, generate_fn=llm_returning("day khong phai json"))


# ---------- Kiểm tra câu hỏi ----------


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"question": "ngan"}, "thiếu nội dung câu hỏi"),
        ({"options": ["a", "b", "c"]}, "không có đúng 4 lựa chọn"),
        ({"options": ["A", "a", "c", "d"]}, "có lựa chọn trùng nhau"),
        ({"options": ["a", " ", "c", "d"]}, "có lựa chọn trống"),
        ({"correct_index": 4}, "vị trí đáp án đúng không hợp lệ"),
        ({"correct_index": "0"}, "vị trí đáp án đúng không hợp lệ"),
        ({"explanation": ""}, "thiếu giải thích"),
        ({"source": 3}, "không ghi đoạn tài liệu làm nguồn"),
    ],
)
def test_validate_question_rejects(change, reason):
    item = {**good_question(), **change}
    clean, why = validate_question(item, max_source=2)
    assert clean is None
    assert why == reason


def test_validate_question_accepts_good_one():
    clean, why = validate_question(good_question(), max_source=2)
    assert why == ""
    assert clean["correct_index"] == 0 and len(clean["options"]) == 4


# ---------- Sinh quiz ----------


def test_generate_quiz_saves_valid_and_drops_bad(db, topic, fake_embed, index_path):
    index_document(db, topic.document_id, embed_fn=fake_embed, path=index_path)
    bad = {**good_question("Cau hoi nay thieu giai thich?"), "explanation": ""}
    duplicate = good_question("vong lap FOR dung de lam gi")  # khác hoa thường và dấu ? vẫn là trùng
    llm = llm_returning({"questions": [good_question(), bad, duplicate]})

    saved, rejected = make_quiz(db, topic, fake_embed, index_path, llm)

    assert len(saved) == 1
    assert rejected == ["Câu 2: thiếu giải thích", "Câu 3: trùng với câu đã có"]
    question = db.query(Question).one()
    assert question.difficulty == "de"
    assert question.chunk.content == "vong lap for duyet qua tung phan tu"  # nguồn là đoạn [1]
    # AI nhận đúng chủ đề, độ khó và đoạn tài liệu có đánh số
    _, user_prompt = llm.calls[0]
    assert "Chủ đề: vong lap" in user_prompt and "[1] (trang 1)" in user_prompt


def test_generate_quiz_skips_questions_already_in_topic(db, topic, fake_embed, index_path):
    make_quiz(db, topic, fake_embed, index_path, llm_returning({"questions": [good_question()]}))
    with pytest.raises(QuizError, match="trùng"):
        make_quiz(db, topic, fake_embed, index_path, llm_returning({"questions": [good_question()]}))


def test_generate_quiz_works_without_embeddings(db, topic, fake_embed, index_path):
    # Chưa index tài liệu: vẫn lấy các đoạn đầu tài liệu để sinh câu hỏi
    saved, _ = make_quiz(db, topic, fake_embed, index_path, llm_returning({"questions": [good_question()]}))
    assert len(saved) == 1


def test_generate_quiz_caps_question_count(db, topic, fake_embed, index_path):
    items = [good_question(f"Cau hoi so {i} ve vong lap?") for i in range(5)]
    saved, _ = make_quiz(db, topic, fake_embed, index_path, llm_returning({"questions": items}), n=2)
    assert len(saved) == 2


def test_generate_quiz_rejects_bad_input(db, topic, fake_embed, index_path):
    llm = llm_returning({"questions": [good_question()]})
    with pytest.raises(QuizError):
        make_quiz(db, topic, fake_embed, index_path, llm, n=0)
    with pytest.raises(QuizError):
        make_quiz(db, topic, fake_embed, index_path, llm, difficulty="sieu_kho")
    with pytest.raises(QuizError):
        make_quiz(db, topic, fake_embed, index_path, llm_returning("{khong phai json"))


# ---------- Chấm điểm ----------


def test_submit_quiz_scores_and_saves(db, topic, fake_embed, index_path):
    items = [good_question(f"Cau hoi so {i} ve vong lap?", correct=i % 4) for i in range(4)]
    saved, _ = make_quiz(db, topic, fake_embed, index_path, llm_returning({"questions": items}), n=4)
    q = saved
    answers = {q[0].id: q[0].correct_index, q[1].id: q[1].correct_index, q[2].id: (q[2].correct_index + 1) % 4}
    # q[3] bỏ trống

    attempt = submit_quiz(db, [x.id for x in q], answers)

    assert attempt.total_questions == 4
    assert attempt.correct_count == 2
    assert attempt.score_percent == 50.0
    stored = {a.question_id: a for a in db.query(UserAnswer).all()}
    assert stored[q[2].id].is_correct is False
    assert stored[q[3].id].selected_index is None and stored[q[3].id].is_correct is False
    assert db.query(QuizAttempt).count() == 1


def test_submit_quiz_rejects_unknown_question(db):
    with pytest.raises(QuizError):
        submit_quiz(db, [999], {999: 0})


def test_delete_document_also_removes_quiz_data(db, topic, fake_embed, index_path):
    saved, _ = make_quiz(db, topic, fake_embed, index_path, llm_returning({"questions": [good_question()]}))
    submit_quiz(db, [saved[0].id], {saved[0].id: 0})

    delete_document(db, topic.document_id, index_path=index_path)

    for model in (Topic, Question, QuizAttempt, UserAnswer):
        assert db.query(model).count() == 0


def test_gemini_generate_json_mode(monkeypatch):
    seen = {}

    def fake_generate_content(model, contents, config):
        seen["mime"] = config.response_mime_type
        return SimpleNamespace(text="{}")

    client = SimpleNamespace(models=SimpleNamespace(generate_content=fake_generate_content))
    monkeypatch.setattr(rag_service, "get_gemini_client", lambda: client)
    quiz_service.gemini_generate_json("he thong", "noi dung")
    assert seen["mime"] == "application/json"
