"""Giai đoạn 5: tiến độ học theo chủ đề và gợi ý ôn tập bằng quy tắc rõ ràng.

Tỷ lệ đúng tính trên RECENT_ANSWERS câu trả lời gần nhất của mỗi chủ đề,
nên khi người học làm bài mới, mức độ và gợi ý thay đổi theo.
"""

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import Question, QuizAttempt, Topic, UserAnswer

RECENT_ANSWERS = 10  # số câu trả lời gần nhất dùng để đánh giá
MIN_ANSWERS = 3  # ít hơn số này thì chưa đủ dữ liệu để kết luận

# (ngưỡng tỷ lệ đúng tối thiểu %, mã mức, tên hiển thị), xét từ cao xuống thấp
LEVELS = [
    (90, "thanh_thao", "Thành thạo"),
    (70, "tot", "Tốt"),
    (50, "dang_tien_bo", "Đang tiến bộ"),
    (0, "can_cai_thien", "Cần cải thiện"),
]
LEVEL_LABELS = {key: label for _, key, label in LEVELS}
LEVEL_LABELS.update({"chua_du_du_lieu": "Chưa đủ dữ liệu", "chua_lam": "Chưa làm"})
# Thứ tự ưu tiên khi gợi ý: chủ đề yếu lên đầu
PRIORITY = ["can_cai_thien", "dang_tien_bo", "chua_du_du_lieu", "chua_lam", "tot", "thanh_thao"]
NEXT_DIFFICULTY = {"de": "trung_binh", "trung_binh": "kho", "kho": "kho"}


@dataclass
class TopicProgress:
    topic_id: int
    topic_name: str
    document_name: str
    attempts: int = 0
    total_answers: int = 0
    total_correct: int = 0
    recent_answers: int = 0
    recent_correct: int = 0
    recent_rate: float | None = None  # % đúng trên các câu gần nhất
    level: str = "chua_lam"
    recommendation: str = ""
    review_pages: list[int] = field(default_factory=list)  # trang cần đọc lại (từ câu sai gần đây)
    last_attempt_at: datetime | None = None

    @property
    def level_label(self) -> str:
        return LEVEL_LABELS[self.level]


def classify(rate: float | None, answered: int) -> str:
    if answered == 0:
        return "chua_lam"
    if answered < MIN_ANSWERS or rate is None:
        return "chua_du_du_lieu"
    for threshold, key, _ in LEVELS:
        if rate >= threshold:
            return key
    return "can_cai_thien"


def recommend(level: str, review_pages: list[int], last_difficulty: str | None) -> str:
    pages = ", ".join(str(p) for p in review_pages)
    if level == "chua_lam":
        return "Làm quiz đầu tiên (độ khó Dễ) để hệ thống đánh giá chủ đề này."
    if level == "chua_du_du_lieu":
        return f"Làm thêm quiz để có ít nhất {MIN_ANSWERS} câu trả lời trước khi đánh giá."
    if level == "can_cai_thien":
        return f"Đọc lại tài liệu (trang {pages}) rồi làm quiz độ khó Dễ." if pages else (
            "Đọc lại tài liệu của chủ đề này rồi làm quiz độ khó Dễ."
        )
    if level == "dang_tien_bo":
        tail = f" Xem lại trang {pages} của các câu sai." if pages else ""
        return "Làm thêm một quiz cùng độ khó để luyện tập." + tail
    if level == "tot":
        nxt = NEXT_DIFFICULTY.get(last_difficulty or "de", "trung_binh")
        if nxt == last_difficulty:
            return "Làm thêm quiz độ khó Khó để đạt mức Thành thạo."
        label = {"trung_binh": "Trung bình", "kho": "Khó"}[nxt]
        return f"Thử quiz độ khó {label}."
    return "Đã nắm vững. Chuyển sang chủ đề khác."


def score_history(db: Session) -> list[dict]:
    """Điểm từng lần làm bài theo thời gian (cũ trước), kèm tỷ lệ đúng cộng dồn đến lần đó."""
    attempts = db.query(QuizAttempt).order_by(QuizAttempt.created_at, QuizAttempt.id).all()
    history, correct, total = [], 0, 0
    for number, a in enumerate(attempts, start=1):
        correct += a.correct_count
        total += a.total_questions
        history.append(
            {
                "lan": number,
                "thoi_gian": a.created_at,
                "chu_de": a.topic.name,
                "diem": a.score_percent,
                "dung_cong_don": round(100 * correct / total, 1),
            }
        )
    return history


def topic_progress(db: Session) -> list[TopicProgress]:
    """Tiến độ của mọi chủ đề, chủ đề cần ôn nhất xếp đầu."""
    rows = (
        db.query(UserAnswer, QuizAttempt, Question)
        .join(QuizAttempt, UserAnswer.attempt_id == QuizAttempt.id)
        .join(Question, UserAnswer.question_id == Question.id)
        .order_by(QuizAttempt.created_at.desc(), QuizAttempt.id.desc(), UserAnswer.id)
        .all()
    )
    by_topic: dict[int, list] = {}
    for answer, attempt, question in rows:
        by_topic.setdefault(attempt.topic_id, []).append((answer, attempt, question))

    result = []
    for topic in db.query(Topic).all():
        items = by_topic.get(topic.id, [])  # mới nhất trước
        p = TopicProgress(topic_id=topic.id, topic_name=topic.name, document_name=topic.document.filename)
        recent = items[:RECENT_ANSWERS]
        p.attempts = len({a.id for _, a, _ in items})
        p.total_answers = len(items)
        p.total_correct = sum(ans.is_correct for ans, _, _ in items)
        p.recent_answers = len(recent)
        p.recent_correct = sum(ans.is_correct for ans, _, _ in recent)
        if recent:
            p.recent_rate = round(100 * p.recent_correct / p.recent_answers, 1)
            p.last_attempt_at = recent[0][1].created_at
        p.review_pages = sorted(
            {q.chunk.page_number for ans, _, q in recent if not ans.is_correct and q.chunk is not None}
        )
        p.level = classify(p.recent_rate, p.recent_answers)
        last_difficulty = recent[0][2].difficulty if recent else None
        p.recommendation = recommend(p.level, p.review_pages, last_difficulty)
        result.append(p)

    result.sort(key=lambda p: (PRIORITY.index(p.level), p.recent_rate if p.recent_rate is not None else 0))
    return result
