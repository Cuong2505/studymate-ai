"""Giai đoạn 4: gợi ý chủ đề, sinh câu hỏi trắc nghiệm, kiểm tra câu hỏi, chấm điểm.

Luồng: chọn tài liệu -> gợi ý chủ đề -> chọn chủ đề, số câu, độ khó -> AI sinh câu hỏi
-> code kiểm tra từng câu, bỏ câu lỗi/trùng -> lưu -> người học làm bài -> chấm điểm và lưu kết quả.
"""

import json
import re

from sqlalchemy.orm import Session

from app.embedding_service import EmbedFn, EmbeddingError, gemini_embed, search
from app.models import Document, DocumentChunk, Question, QuizAttempt, Topic, UserAnswer
from app.rag_service import GenerateFn, RagError, gemini_generate

DIFFICULTIES = {"de": "Dễ", "trung_binh": "Trung bình", "kho": "Khó"}
MAX_QUESTIONS = 10
MAX_TOPICS = 8
TOPIC_SOURCE_CHARS = 12000  # lượng chữ tối đa đưa cho AI khi gợi ý chủ đề
QUIZ_CONTEXT_CHUNKS = 6  # số đoạn tài liệu đưa cho AI khi sinh câu hỏi

TOPIC_SYSTEM_PROMPT = f"""Bạn giúp chia tài liệu học tập thành các chủ đề.
Đọc tài liệu và liệt kê từ 2 đến {MAX_TOPICS} chủ đề chính, mỗi chủ đề là một cụm từ ngắn (2-6 từ),
bằng ngôn ngữ của tài liệu. Chỉ dùng chủ đề thực sự có trong tài liệu.
Trả về JSON đúng dạng: {{"topics": ["chủ đề 1", "chủ đề 2"]}}"""

QUIZ_SYSTEM_PROMPT = """Bạn là giáo viên soạn câu hỏi trắc nghiệm từ tài liệu học tập.
Quy tắc:
- Mọi câu hỏi phải thuộc đúng chủ đề được yêu cầu. Bỏ qua nội dung của chủ đề khác trong tài liệu.
  Nếu tài liệu không đủ nội dung cho số câu yêu cầu, hãy sinh ít câu hơn, không lạc sang chủ đề khác.
- Chỉ hỏi những gì có trong các đoạn tài liệu được cung cấp. Đáp án đúng phải được tài liệu nêu rõ.
- Mỗi câu có đúng 4 lựa chọn khác nhau, chỉ 1 lựa chọn đúng, không có lựa chọn "tất cả đều đúng".
- Câu hỏi rõ ràng, không mơ hồ, không trùng nhau.
- Giải thích ngắn vì sao đáp án đúng, dựa trên tài liệu. Không nhắc số đoạn như [1] trong giải thích.
- "source" là số của đoạn tài liệu chứa đáp án.
- Viết bằng ngôn ngữ của tài liệu.
Trả về JSON đúng dạng:
{"questions": [{"question": "...", "options": ["...", "...", "...", "..."],
"correct_index": 0, "explanation": "...", "source": 1}]}
correct_index là vị trí đáp án đúng, tính từ 0."""

DIFFICULTY_HINTS = {
    "de": "Dễ: hỏi định nghĩa, khái niệm được nêu trực tiếp.",
    "trung_binh": "Trung bình: hỏi cách dùng hoặc so sánh các ý trong tài liệu.",
    "kho": "Khó: hỏi tình huống áp dụng, cần hiểu và kết hợp nhiều ý trong tài liệu.",
}


class QuizError(Exception):
    """Lỗi có thể hiển thị thẳng cho người dùng."""


def gemini_generate_json(system_prompt: str, user_prompt: str) -> str:
    return gemini_generate(system_prompt, user_prompt, json_output=True)


def _call_llm_json(generate_fn: GenerateFn, system_prompt: str, user_prompt: str) -> dict:
    try:
        raw = generate_fn(system_prompt, user_prompt)
    except RagError as exc:
        raise QuizError(str(exc)) from exc
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())  # bỏ khung ```json nếu có
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise QuizError("AI trả về dữ liệu không đúng định dạng, hãy thử lại.") from exc
    if not isinstance(data, dict):
        raise QuizError("AI trả về dữ liệu không đúng định dạng, hãy thử lại.")
    return data


def _normalize(text: str) -> str:
    """Chuẩn hóa để so trùng: chữ thường, gom khoảng trắng, bỏ dấu câu ở cuối."""
    return " ".join(text.lower().split()).rstrip(" ?.!:")


# ---------- Chủ đề ----------


def list_topics(db: Session, document_id: int) -> list[Topic]:
    return db.query(Topic).filter(Topic.document_id == document_id).order_by(Topic.id).all()


def suggest_topics(db: Session, document_id: int, generate_fn: GenerateFn = gemini_generate_json) -> list[Topic]:
    """Nhờ AI đọc tài liệu và đề xuất chủ đề. Đã có chủ đề thì dùng lại, không gọi AI nữa."""
    existing = list_topics(db, document_id)
    if existing:
        return existing
    document = db.get(Document, document_id)
    if document is None:
        raise QuizError("Không tìm thấy tài liệu.")

    text, chunks = "", sorted(document.chunks, key=lambda c: c.chunk_index)
    for chunk in chunks:
        if len(text) + len(chunk.content) > TOPIC_SOURCE_CHARS:
            break
        text += chunk.content + "\n\n"
    if not text.strip():
        raise QuizError("Tài liệu không có nội dung để gợi ý chủ đề.")

    data = _call_llm_json(generate_fn, TOPIC_SYSTEM_PROMPT, f"Tài liệu:\n\n{text}")
    names, seen = [], set()
    for name in data.get("topics", []):
        if not isinstance(name, str) or not name.strip():
            continue
        name = " ".join(name.split())[:200]
        if _normalize(name) not in seen:
            seen.add(_normalize(name))
            names.append(name)
    if not names:
        raise QuizError("AI không tìm được chủ đề nào, hãy thử lại.")

    for name in names[:MAX_TOPICS]:
        db.add(Topic(document_id=document_id, name=name))
    db.commit()
    return list_topics(db, document_id)


# ---------- Sinh và kiểm tra câu hỏi ----------


def validate_question(item, max_source: int) -> tuple[dict | None, str]:
    """Kiểm tra một câu hỏi AI sinh ra. Trả về (câu đã làm sạch, "") hoặc (None, lý do loại)."""
    if not isinstance(item, dict):
        return None, "không đúng dạng"
    question = item.get("question")
    if not isinstance(question, str) or len(question.strip()) < 10:
        return None, "thiếu nội dung câu hỏi"
    options = item.get("options")
    if not isinstance(options, list) or len(options) != 4:
        return None, "không có đúng 4 lựa chọn"
    if not all(isinstance(o, str) and o.strip() for o in options):
        return None, "có lựa chọn trống"
    options = [" ".join(o.split()) for o in options]
    if len({_normalize(o) for o in options}) != 4:
        return None, "có lựa chọn trùng nhau"
    correct = item.get("correct_index")
    if isinstance(correct, bool) or not isinstance(correct, int) or not 0 <= correct <= 3:
        return None, "vị trí đáp án đúng không hợp lệ"
    explanation = item.get("explanation")
    if not isinstance(explanation, str) or not explanation.strip():
        return None, "thiếu giải thích"
    source = item.get("source")
    if isinstance(source, bool) or not isinstance(source, int) or not 1 <= source <= max_source:
        return None, "không ghi đoạn tài liệu làm nguồn"
    return {
        "question_text": " ".join(question.split()),
        "options": options,
        "correct_index": correct,
        "explanation": explanation.strip(),
        "source": source,
    }, ""


def _context_chunks(db: Session, topic: Topic, embed_fn: EmbedFn, index_path) -> list[DocumentChunk]:
    """Lấy các đoạn của đúng tài liệu này, liên quan nhất tới chủ đề."""
    chunks = []
    try:
        results = search(db, topic.name, k=QUIZ_CONTEXT_CHUNKS * 4, embed_fn=embed_fn, path=index_path)
        chunks = [c for c, _ in results if c.document_id == topic.document_id][:QUIZ_CONTEXT_CHUNKS]
    except EmbeddingError:  # lỗi khi tạo embedding cho chủ đề: dùng các đoạn đầu tài liệu
        chunks = []
    if not chunks:
        chunks = (
            db.query(DocumentChunk)
            .filter(DocumentChunk.document_id == topic.document_id)
            .order_by(DocumentChunk.chunk_index)
            .limit(QUIZ_CONTEXT_CHUNKS)
            .all()
        )
    return chunks


def generate_quiz(
    db: Session,
    topic_id: int,
    num_questions: int,
    difficulty: str,
    embed_fn: EmbedFn = gemini_embed,
    generate_fn: GenerateFn = gemini_generate_json,
    index_path=None,
) -> tuple[list[Question], list[str]]:
    """Sinh câu hỏi cho một chủ đề. Trả về (câu hỏi đã lưu, lý do các câu bị loại)."""
    if difficulty not in DIFFICULTIES:
        raise QuizError("Độ khó không hợp lệ.")
    if not 1 <= num_questions <= MAX_QUESTIONS:
        raise QuizError(f"Số câu hỏi phải từ 1 đến {MAX_QUESTIONS}.")
    topic = db.get(Topic, topic_id)
    if topic is None:
        raise QuizError("Không tìm thấy chủ đề.")

    chunks = _context_chunks(db, topic, embed_fn, index_path)
    if not chunks:
        raise QuizError("Tài liệu không có nội dung để tạo câu hỏi.")
    context = "\n\n".join(
        f"[{n}] (trang {c.page_number})\n{c.content}" for n, c in enumerate(chunks, start=1)
    )
    user_prompt = (
        f"Chủ đề: {topic.name}\nSố câu hỏi: {num_questions}\n"
        f"Độ khó: {DIFFICULTY_HINTS[difficulty]}\n\nCác đoạn tài liệu:\n\n{context}"
    )
    data = _call_llm_json(generate_fn, QUIZ_SYSTEM_PROMPT, user_prompt)
    items = data.get("questions")
    if not isinstance(items, list):
        raise QuizError("AI trả về dữ liệu không đúng định dạng, hãy thử lại.")

    seen = {_normalize(q.question_text) for q in topic.questions}  # câu đã có trong chủ đề
    saved, rejected = [], []
    for number, item in enumerate(items[:num_questions], start=1):
        clean, reason = validate_question(item, max_source=len(chunks))
        if clean is None:
            rejected.append(f"Câu {number}: {reason}")
            continue
        key = _normalize(clean["question_text"])
        if key in seen:
            rejected.append(f"Câu {number}: trùng với câu đã có")
            continue
        seen.add(key)
        question = Question(
            topic_id=topic.id,
            chunk_id=chunks[clean["source"] - 1].id,
            difficulty=difficulty,
            question_text=clean["question_text"],
            options=clean["options"],
            correct_index=clean["correct_index"],
            explanation=clean["explanation"],
        )
        db.add(question)
        saved.append(question)
    if not saved:
        raise QuizError("Không có câu hỏi nào đạt yêu cầu, hãy thử lại. " + "; ".join(rejected))
    db.commit()
    return saved, rejected


# ---------- Làm bài và chấm điểm ----------


def submit_quiz(db: Session, question_ids: list[int], answers: dict[int, int | None]) -> QuizAttempt:
    """Chấm bài và lưu. answers: {id câu hỏi: vị trí lựa chọn 0..3, hoặc None nếu bỏ trống}."""
    if not question_ids:
        raise QuizError("Bài quiz không có câu hỏi nào.")
    questions = db.query(Question).filter(Question.id.in_(question_ids)).all()
    if len(questions) != len(set(question_ids)):
        raise QuizError("Có câu hỏi không còn tồn tại.")
    topic_ids = {q.topic_id for q in questions}
    if len(topic_ids) != 1:
        raise QuizError("Mỗi bài quiz chỉ được thuộc một chủ đề.")

    attempt = QuizAttempt(topic_id=topic_ids.pop(), total_questions=len(questions), correct_count=0, score_percent=0)
    for question in questions:
        selected = answers.get(question.id)
        is_correct = selected == question.correct_index
        attempt.answers.append(
            UserAnswer(question_id=question.id, selected_index=selected, is_correct=is_correct)
        )
        attempt.correct_count += int(is_correct)
    attempt.score_percent = round(100 * attempt.correct_count / attempt.total_questions, 1)
    db.add(attempt)
    db.commit()
    return attempt


def list_attempts(db: Session) -> list[QuizAttempt]:
    return db.query(QuizAttempt).order_by(QuizAttempt.created_at.desc()).all()
