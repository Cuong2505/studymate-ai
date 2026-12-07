"""Trang Quiz: chọn chủ đề và độ khó, làm bài, xem đáp án kèm giải thích.

st.session_state giữ dữ liệu giữa các lần Streamlit chạy lại trang (mỗi lần bấm nút).
quiz_ids: các câu hỏi của bài đang làm. attempt_id: kết quả vừa chấm.
"""

import streamlit as st

from app import database, quiz_service
from app.document_service import list_documents
from app.models import Question, QuizAttempt
from app.quiz_service import DIFFICULTIES, MAX_QUESTIONS, QuizError, list_attempts, list_topics, submit_quiz
from ui.common import DEMO_HISTORY_NOTE, PAGES, is_demo, local_time, page_header, quota_left, quota_message, reset_quiz, shared_lock, use_quota


def quiz_setup(db):
    st.markdown("#### :material/tune: Tạo bài quiz")
    documents = list_documents(db)
    if not documents:
        st.info("Chưa có tài liệu nào. Hãy thêm tài liệu ở trang Tài liệu.")
        st.page_link(PAGES["tai_lieu"], label="Đến trang Tài liệu", icon=":material/arrow_forward:")
        return
    names = {d.id: d.filename for d in documents}
    doc_id = st.selectbox("Tài liệu", list(names), format_func=names.get)
    topics = list_topics(db, doc_id)
    if not topics:
        st.info("Tài liệu này chưa có chủ đề. AI sẽ đọc tài liệu và đề xuất các chủ đề chính.")
        if st.button("Gợi ý chủ đề bằng AI", type="primary", icon=":material/auto_awesome:"):
            # Có khóa: người bấm sau chờ người bấm trước xong rồi dùng lại chủ đề đã có, không gọi AI lần nữa.
            with st.spinner("AI đang đọc tài liệu và tìm chủ đề..."), shared_lock():
                try:
                    quiz_service.suggest_topics(db, doc_id)
                    st.rerun()
                except QuizError as exc:
                    st.error(str(exc))
        return

    topic_names = {t.id: t.name for t in topics}
    topic_id = st.selectbox("Chủ đề", list(topic_names), format_func=topic_names.get)
    col1, col2 = st.columns(2)
    num = col1.slider("Số câu hỏi", 1, MAX_QUESTIONS, 5)
    difficulty = col2.selectbox("Độ khó", list(DIFFICULTIES), format_func=DIFFICULTIES.get)
    left = quota_left("quizzes")
    if is_demo():
        quota_message(st, "quizzes", "lần tạo quiz")
    if st.button("Tạo quiz", type="primary", icon=":material/play_arrow:", disabled=left == 0) and left != 0:
        with st.spinner("AI đang soạn câu hỏi và hệ thống đang kiểm tra từng câu..."):
            try:
                saved, rejected = quiz_service.generate_quiz(db, topic_id, num, difficulty)
            except QuizError as exc:
                st.error(str(exc))
                return
        use_quota("quizzes")
        st.session_state.quiz_ids = [q.id for q in saved]
        st.session_state.quiz_rejected = rejected
        st.session_state.pop("attempt_id", None)
        st.rerun()


def quiz_form(db):
    questions = db.query(Question).filter(Question.id.in_(st.session_state.quiz_ids)).all()
    if len(questions) != len(st.session_state.quiz_ids):  # tài liệu đã bị xóa
        reset_quiz()
        st.rerun()
    questions.sort(key=lambda q: st.session_state.quiz_ids.index(q.id))
    rejected = st.session_state.get("quiz_rejected", [])
    st.markdown(f"#### :material/edit_note: {questions[0].topic.name}")
    st.markdown(
        f":violet-badge[:material/format_list_numbered: {len(questions)} câu] "
        f":blue-badge[:material/signal_cellular_alt: {DIFFICULTIES[questions[0].difficulty]}]"
    )
    if rejected:
        st.caption(f"Đã loại {len(rejected)} câu AI sinh không đạt: " + "; ".join(rejected))

    with st.form("quiz_form", border=False):
        for n, q in enumerate(questions, start=1):
            st.radio(
                f"**Câu {n}.** {q.question_text}",
                options=range(4),
                format_func=lambda i, q=q: f"{'ABCD'[i]}. {q.options[i]}",
                index=None,
                key=f"answer_{q.id}",
            )
        submitted = st.form_submit_button("Nộp bài", type="primary", icon=":material/send:")
    if submitted:
        answers = {q.id: st.session_state.get(f"answer_{q.id}") for q in questions}
        attempt = submit_quiz(db, [q.id for q in questions], answers)
        st.session_state.attempt_id = attempt.id
        st.rerun()
    if st.button("Bỏ bài này, tạo quiz khác", icon=":material/close:", type="tertiary"):
        reset_quiz()
        st.rerun()


def quiz_result(db):
    attempt = db.get(QuizAttempt, st.session_state.attempt_id)
    if attempt is None:  # tài liệu đã bị xóa
        reset_quiz()
        st.rerun()
    st.markdown(f"#### :material/grading: Kết quả: {attempt.topic.name}")
    st.metric("Điểm", f"{attempt.score_percent:g}%", f"{attempt.correct_count}/{attempt.total_questions} câu đúng",
              delta_color="off", delta_arrow="off", border=True, width=260)
    for n, answer in enumerate(attempt.answers, start=1):
        q = answer.question
        mark = ":green[:material/check_circle:]" if answer.is_correct else ":red[:material/cancel:]"
        with st.expander(f"{mark} Câu {n}. {q.question_text}", expanded=not answer.is_correct):
            chosen = "bỏ trống" if answer.selected_index is None else (
                f"{'ABCD'[answer.selected_index]}. {q.options[answer.selected_index]}"
            )
            st.markdown(f"**Bạn chọn:** {chosen}")
            st.markdown(f"**Đáp án đúng:** {'ABCD'[q.correct_index]}. {q.options[q.correct_index]}")
            st.markdown(f"**Giải thích:** {q.explanation}")
            if q.chunk is not None:
                st.caption(f":material/description: Nguồn: {q.chunk.document.filename} · trang {q.chunk.page_number}")
    with st.container(horizontal=True):
        if st.button("Làm quiz mới", type="primary", icon=":material/replay:"):
            reset_quiz()
            st.rerun()
        st.page_link(PAGES["phan_tich"], label="Xem phân tích học tập", icon=":material/insights:")


page_header(":material/quiz:", "Quiz", "Chọn chủ đề và độ khó, làm bài rồi xem đáp án kèm giải thích.")

with database.SessionLocal() as db:
    with st.container(border=True, key="card-quiz"):
        if "attempt_id" in st.session_state:
            quiz_result(db)
        elif "quiz_ids" in st.session_state:
            quiz_form(db)
        else:
            quiz_setup(db)

    with st.container(border=True, key="card-attempts"):
        st.markdown("#### :material/history: Lịch sử làm bài")
        if is_demo():
            st.caption(DEMO_HISTORY_NOTE)
        attempts = list_attempts(db)
        if not attempts:
            st.caption("Chưa có lần làm bài nào.")
        else:
            st.dataframe(
                [
                    {
                        "Thời gian": local_time(a.created_at),
                        "Chủ đề": a.topic.name,
                        "Độ khó": DIFFICULTIES.get(a.answers[0].question.difficulty, "") if a.answers else "",
                        "Đúng": f"{a.correct_count}/{a.total_questions}",
                        "Điểm (%)": a.score_percent,
                    }
                    for a in attempts
                ],
                hide_index=True,
            )
