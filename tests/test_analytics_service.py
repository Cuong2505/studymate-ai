import pytest

from app.analytics_service import classify, score_history, topic_progress
from app.models import Question, Topic
from app.quiz_service import submit_quiz


@pytest.fixture
def setup(db, add_document):
    doc = add_document("python.pdf", ["trang mot", "trang hai"])
    loops = Topic(document_id=doc.id, name="Vong lap")
    funcs = Topic(document_id=doc.id, name="Ham")
    db.add_all([loops, funcs])
    db.commit()
    return doc, loops, funcs


def add_questions(db, topic, chunk, n, difficulty="de"):
    qs = [
        Question(topic_id=topic.id, chunk_id=chunk.id, difficulty=difficulty, question_text=f"{topic.name} {i}?",
                 options=["a", "b", "c", "d"], correct_index=0, explanation="vi")
        for i in range(n)
    ]
    db.add_all(qs)
    db.commit()
    return qs


def take(db, questions, correct: int):
    """Làm bài: `correct` câu đầu đúng, còn lại chọn sai."""
    answers = {q.id: (0 if i < correct else 1) for i, q in enumerate(questions)}
    return submit_quiz(db, [q.id for q in questions], answers)


def by_name(db):
    return {p.topic_name: p for p in topic_progress(db)}


@pytest.mark.parametrize(
    "rate, answered, level",
    [(None, 0, "chua_lam"), (100, 2, "chua_du_du_lieu"), (90, 10, "thanh_thao"), (89.9, 10, "tot"),
     (70, 10, "tot"), (65, 10, "dang_tien_bo"), (50, 10, "dang_tien_bo"), (45, 10, "can_cai_thien")],
)
def test_classify_thresholds(rate, answered, level):
    assert classify(rate, answered) == level


def test_untouched_topic_suggests_first_quiz(db, setup):
    p = by_name(db)["Ham"]
    assert p.level == "chua_lam" and p.attempts == 0
    assert "quiz đầu tiên" in p.recommendation


def test_weak_topic_lists_pages_to_review(db, setup):
    doc, loops, _ = setup
    qs = add_questions(db, loops, doc.chunks[1], 4)
    take(db, qs, correct=1)  # 25%
    p = by_name(db)["Vong lap"]
    assert p.recent_rate == 25.0
    assert p.level == "can_cai_thien"
    assert p.review_pages == [2]
    assert "trang 2" in p.recommendation


def test_recommendation_changes_after_new_attempt(db, setup):
    doc, loops, _ = setup
    first = add_questions(db, loops, doc.chunks[0], 5)
    take(db, first, correct=2)  # 40%
    assert by_name(db)["Vong lap"].level == "can_cai_thien"

    second = [Question(topic_id=loops.id, chunk_id=doc.chunks[0].id, difficulty="de", question_text=f"moi {i}?",
                       options=["a", "b", "c", "d"], correct_index=0, explanation="vi") for i in range(5)]
    db.add_all(second)
    db.commit()
    take(db, second, correct=5)  # 10 câu gần nhất: 7/10 = 70%

    p = by_name(db)["Vong lap"]
    assert p.attempts == 2 and p.recent_rate == 70.0
    assert p.level == "tot"
    assert "Trung bình" in p.recommendation  # vừa làm Dễ -> gợi ý lên Trung bình


def test_only_recent_answers_count(db, setup):
    doc, loops, _ = setup
    old = add_questions(db, loops, doc.chunks[0], 10)
    take(db, old, correct=0)
    new = [Question(topic_id=loops.id, chunk_id=doc.chunks[0].id, difficulty="kho", question_text=f"moi {i}?",
                    options=["a", "b", "c", "d"], correct_index=0, explanation="vi") for i in range(10)]
    db.add_all(new)
    db.commit()
    take(db, new, correct=10)

    p = by_name(db)["Vong lap"]
    assert p.total_answers == 20 and p.total_correct == 10
    assert p.recent_rate == 100.0 and p.level == "thanh_thao"


def test_score_history_in_order_with_running_rate(db, setup):
    doc, loops, funcs = setup
    assert score_history(db) == []
    take(db, add_questions(db, loops, doc.chunks[0], 4), correct=1)  # 25%
    take(db, add_questions(db, funcs, doc.chunks[1], 4), correct=4)  # 100%
    history = score_history(db)
    assert [h["lan"] for h in history] == [1, 2]
    assert [h["chu_de"] for h in history] == ["Vong lap", "Ham"]
    assert [h["diem"] for h in history] == [25.0, 100.0]
    assert [h["dung_cong_don"] for h in history] == [25.0, 62.5]  # 5/8 câu


def test_weakest_topic_listed_first(db, setup):
    doc, loops, funcs = setup
    take(db, add_questions(db, loops, doc.chunks[0], 4), correct=4)
    take(db, add_questions(db, funcs, doc.chunks[1], 4), correct=1)
    assert [p.topic_name for p in topic_progress(db)] == ["Ham", "Vong lap"]
