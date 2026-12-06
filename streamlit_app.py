import os
import threading
from datetime import timezone

import altair as alt
import pandas as pd
import streamlit as st

from app.analytics_service import LEVELS, MIN_ANSWERS, RECENT_ANSWERS, score_history, topic_progress
from app.database import BASE_DIR, SessionLocal, file_sha256, init_db
from app.document_service import (
    DocumentError,
    delete_document,
    get_chunks,
    list_documents,
    process_pdf,
)
from app.embedding_service import EmbeddingError, index_document, indexed_ids
from app.models import Question, QuizAttempt
from app.quiz_service import (
    DIFFICULTIES,
    MAX_QUESTIONS,
    QuizError,
    generate_quiz,
    list_attempts,
    list_topics,
    submit_quiz,
    suggest_topics,
)
from app.rag_service import RagError, answer_question

st.set_page_config(page_title="StudyMate AI", page_icon="📚", layout="wide")


def read_secret(name: str):
    """Đọc st.secrets (ô Secrets trên Streamlit Cloud hoặc file .streamlit/secrets.toml).

    Không có file secrets thì trả về None, khi đó khóa vẫn lấy từ .env như cũ.
    """
    return st.secrets.get(name) if st.secrets.load_if_toml_exists() else None


api_key = read_secret("GEMINI_API_KEY")
if api_key:
    os.environ.setdefault("GEMINI_API_KEY", str(api_key))
# Bản demo công khai: STUDYMATE_DEMO = true trong secrets (hoặc biến môi trường STUDYMATE_DEMO=1).
DEMO = str(read_secret("STUDYMATE_DEMO") or os.environ.get("STUDYMATE_DEMO", "")).lower() in ("1", "true")
DEMO_LIMITS = {"questions": 10, "quizzes": 2}  # số lượt mỗi phiên ở bản demo
REPO_URL = "https://github.com/Cuong2505/studymate-ai"

init_db()

SAMPLE_DIR = BASE_DIR / "evaluation" / "data"  # tài liệu mẫu đi kèm dự án

CSS = """
<style>
.block-container {padding-top: 2rem; max-width: 1200px;}
.hero {
  background: linear-gradient(120deg, #4F46E5 0%, #7C3AED 55%, #DB2777 100%);
  border-radius: 1.25rem; padding: 1.8rem 2.2rem; color: white; margin-bottom: 1.2rem;
  box-shadow: 0 10px 30px rgba(79, 70, 229, .25);
}
.hero h1 {color: white; font-size: 2.1rem; margin: 0; padding: 0;}
.hero p {color: rgba(255,255,255,.9); margin: .35rem 0 .9rem; font-size: 1.02rem;}
.chip {
  display: inline-block; background: rgba(255,255,255,.18); border: 1px solid rgba(255,255,255,.3);
  border-radius: 999px; padding: .2rem .8rem; margin: 0 .4rem .3rem 0; font-size: .85rem;
}
.stTabs [role="tablist"] {gap: .5rem; border-bottom: none; box-shadow: none;}
.stTabs [role="tab"] {
  background: white; border: 1px solid #E2E5F1; border-radius: .75rem !important;
  padding: .55rem 1.2rem !important; height: auto;
}
.stTabs [role="tab"] p {font-size: 1rem;}
.stTabs [role="tab"][aria-selected="true"] {background: #4F46E5; border-color: #4F46E5;}
.stTabs [role="tab"][aria-selected="true"] p {color: white; font-weight: 600;}
div[data-testid="stMetric"] {background: white; box-shadow: 0 2px 10px rgba(30, 27, 75, .05);}
div[data-testid="stMetricValue"] {color: #4F46E5; font-weight: 700;}
div[data-testid="stVerticalBlockBorderWrapper"]:has(> div > div[data-testid="stVerticalBlock"]) {
  background: white;
}
.step {display: flex; gap: .8rem; align-items: flex-start; margin: .5rem 0;}
.step b.num {
  background: #EEF0FA; color: #4F46E5; border-radius: 999px; min-width: 1.8rem; height: 1.8rem;
  display: inline-flex; align-items: center; justify-content: center;
}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

LEVEL_COLORS = {
    "can_cai_thien": "red",
    "dang_tien_bo": "orange",
    "tot": "blue",
    "thanh_thao": "green",
    "chua_du_du_lieu": "gray",
    "chua_lam": "gray",
}


def local_time(dt):
    """Database lưu giờ UTC, hiển thị theo giờ máy."""
    return dt.replace(tzinfo=timezone.utc).astimezone().strftime("%d/%m/%Y %H:%M")


def flash(message: str, kind: str = "success"):
    """Lưu thông báo để hiện sau khi trang tải lại (st.rerun)."""
    st.session_state.flash = (kind, message)


@st.cache_resource
def shared_lock() -> threading.Lock:
    """Khóa dùng chung cho mọi phiên đang mở, để hai người bấm cùng lúc không thêm trùng dữ liệu."""
    return threading.Lock()


def quota_left(kind: str) -> int | None:
    """Số lượt còn lại của phiên này ở bản demo; None khi không phải bản demo (không giới hạn)."""
    if not DEMO:
        return None
    return DEMO_LIMITS[kind] - st.session_state.get(f"used_{kind}", 0)


def use_quota(kind: str):
    if DEMO:
        st.session_state[f"used_{kind}"] = st.session_state.get(f"used_{kind}", 0) + 1


def quota_message(place, kind: str, unit: str):
    """Hiện số lượt còn lại; hết lượt thì hiện cảnh báo (nút đã bị khóa nên bấm không có tác dụng)."""
    left, limit = quota_left(kind), DEMO_LIMITS[kind]
    if left:
        place.caption(f"Bản demo: còn {left}/{limit} {unit} trong phiên này.")
    else:
        place.warning(f"Bạn đã dùng hết {limit} {unit} của phiên demo này.")


def prepare_demo():
    """Bản demo: thêm tài liệu mẫu còn thiếu và tạo embedding cho tài liệu chưa có trong FAISS.

    Ổ đĩa trên Streamlit Cloud bị xóa khi ứng dụng khởi động lại, nên người xem đầu tiên
    sau mỗi lần khởi động sẽ nạp lại tài liệu mẫu. Lần tạo embedding trước bị lỗi thì lần sau làm lại.
    """
    with shared_lock(), SessionLocal() as db:
        known = {d.file_hash for d in list_documents(db)}
        for path in sorted(SAMPLE_DIR.glob("*.pdf")):
            data = path.read_bytes()
            if file_sha256(data) not in known:
                process_pdf(db, path.name, data)
        indexed = indexed_ids()
        for doc in list_documents(db):
            if any(chunk.id not in indexed for chunk in doc.chunks):
                index_document(db, doc.id)


def load_samples():
    """Thêm các PDF mẫu trong evaluation/data (bỏ qua file đã có)."""
    added, skipped, failed = [], [], []
    with st.spinner("Đang xử lý tài liệu mẫu và tạo embedding..."), shared_lock():
        for path in sorted(SAMPLE_DIR.glob("*.pdf")):
            with SessionLocal() as db:
                try:
                    doc = process_pdf(db, path.name, path.read_bytes())
                except DocumentError:
                    skipped.append(path.name)  # đã tải trước đó
                    continue
                try:
                    index_document(db, doc.id)
                    added.append(path.name)
                except EmbeddingError as exc:
                    failed.append(f"{path.name} ({exc})")
    parts = []
    if added:
        parts.append(f"Đã thêm {len(added)} tài liệu mẫu: {', '.join(added)}.")
    if skipped:
        parts.append(f"Đã có sẵn: {', '.join(skipped)}.")
    if failed:
        parts.append(f"Lưu được nhưng chưa tạo embedding: {'; '.join(failed)}.")
    flash(" ".join(parts), "warning" if failed else "success")
    st.rerun()


def sample_button(key: str):
    if st.button("✨ Dùng 3 tài liệu mẫu", key=key, help="Python cơ bản, SQL cơ bản, Mạng máy tính",
                 width="stretch"):
        load_samples()


st.markdown(
    """<div class="hero"><h1>📚 StudyMate AI</h1>
<p>Học từ chính tài liệu của bạn: hỏi đáp có trích nguồn, quiz tự động, theo dõi tiến độ.</p>
<span class="chip">🔎 RAG + FAISS</span><span class="chip">🤖 Gemini</span>
<span class="chip">📝 Quiz tự kiểm tra</span><span class="chip">📈 Gợi ý ôn tập</span></div>""",
    unsafe_allow_html=True,
)
if DEMO:
    st.info(
        f"**Bản demo:** dùng 3 tài liệu mẫu có sẵn, không tải PDF lên. Mỗi phiên được hỏi "
        f"{DEMO_LIMITS['questions']} câu và tạo quiz {DEMO_LIMITS['quizzes']} lần. Lịch sử làm bài dùng chung "
        f"cho mọi người xem và mất khi ứng dụng khởi động lại. Mã nguồn và cách chạy bản đầy đủ: [GitHub]({REPO_URL}).",
        icon="🧪",
    )
    if not st.session_state.get("demo_ready"):  # mỗi phiên kiểm tra một lần
        with st.spinner("Đang chuẩn bị tài liệu mẫu cho bản demo..."):
            try:
                prepare_demo()
            except (DocumentError, EmbeddingError) as exc:
                st.warning(f"Chưa chuẩn bị xong tài liệu mẫu, hãy tải lại trang sau ít phút. {exc}")
        st.session_state.demo_ready = True
if "flash" in st.session_state:
    kind, message = st.session_state.pop("flash")
    getattr(st, kind)(message)

tab_home, tab_docs, tab_qa, tab_quiz = st.tabs(["📊 Tổng quan", "📄 Tài liệu", "💬 Hỏi đáp", "📝 Quiz"])


# ---------------- Tổng quan ----------------
def score_chart(history):
    df = pd.DataFrame([{**h, "thoi_gian": local_time(h["thoi_gian"])} for h in history])
    x = alt.X("lan:O", title="Lần làm bài", axis=alt.Axis(labelAngle=0))
    y_scale = alt.Scale(domain=[0, 100])
    points = (
        alt.Chart(df)
        .mark_circle(size=110)
        .encode(
            x=x,
            y=alt.Y("diem:Q", title="Điểm (%)", scale=y_scale),
            color=alt.Color("chu_de:N", title="Chủ đề", legend=alt.Legend(orient="bottom", labelLimit=0, columns=4)),
            tooltip=[
                alt.Tooltip("thoi_gian:N", title="Thời gian"),
                alt.Tooltip("chu_de:N", title="Chủ đề"),
                alt.Tooltip("diem:Q", title="Điểm (%)"),
            ],
        )
    )
    running = (
        alt.Chart(df)
        .mark_line(color="#888", strokeDash=[4, 3])
        .encode(
            x=x,
            y=alt.Y("dung_cong_don:Q", scale=y_scale),
            tooltip=[alt.Tooltip("dung_cong_don:Q", title="Tỷ lệ đúng cộng dồn (%)")],
        )
    )
    return (running + points).properties(height=320)


with tab_home:
    with SessionLocal() as db:
        documents = list_documents(db)
        progress = topic_progress(db)
        history = score_history(db)

    done = [p for p in progress if p.total_answers]
    answers = sum(p.total_answers for p in done)
    correct = sum(p.total_correct for p in done)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Tài liệu", len(documents), border=True)
    c2.metric("Chủ đề đã luyện", f"{len(done)}/{len(progress)}", border=True)
    c3.metric("Số lần làm bài", len(history), border=True)
    c4.metric("Tỷ lệ đúng chung", f"{100 * correct / answers:.0f}%" if answers else "–", border=True)

    if not documents:
        with st.container(border=True):
            st.subheader("👋 Bắt đầu trong 3 bước")
            first_step = "Dùng tài liệu mẫu bên dưới." if DEMO else (
                "Tải PDF ở tab <b>📄 Tài liệu</b>, hoặc dùng tài liệu mẫu bên dưới."
            )
            st.markdown(
                f"""<div class="step"><b class="num">1</b><div>{first_step}</div></div>
<div class="step"><b class="num">2</b><div>Hỏi bất kỳ điều gì trong tài liệu ở tab <b>💬 Hỏi đáp</b>,
câu trả lời kèm trang nguồn.</div></div>
<div class="step"><b class="num">3</b><div>Làm quiz ở tab <b>📝 Quiz</b>, quay lại đây xem tiến độ
và gợi ý ôn tập.</div></div>""",
                unsafe_allow_html=True,
            )
            sample_button("sample_home")
    elif not progress:
        st.info("Vào tab **📝 Quiz**, bấm **Gợi ý chủ đề bằng AI** để bắt đầu luyện tập.")

    if history:
        with st.container(border=True):
            st.subheader("Điểm theo thời gian")
            st.caption("Mỗi chấm là một lần làm bài. Đường nét đứt là tỷ lệ đúng cộng dồn.")
            st.altair_chart(score_chart(history), width="stretch")

    if progress:
        st.subheader("Gợi ý ôn tập")
        cols = st.columns(2)
        for i, p in enumerate(progress):
            with cols[i % 2].container(border=True):
                st.markdown(f"**{p.topic_name}** &nbsp; :{LEVEL_COLORS[p.level]}-badge[{p.level_label}]")
                if p.recent_rate is not None:
                    st.progress(p.recent_rate / 100, text=f"{p.recent_rate:g}% đúng ({p.recent_correct}/{p.recent_answers} câu gần nhất)")
                st.caption(f"{p.document_name} · {p.attempts} lần làm")
                st.markdown(f"👉 {p.recommendation}")

        with st.expander("Chi tiết theo chủ đề"):
            st.dataframe(
                [
                    {
                        "Chủ đề": p.topic_name,
                        "Tài liệu": p.document_name,
                        "Mức độ": p.level_label,
                        f"% đúng ({RECENT_ANSWERS} câu gần nhất)": p.recent_rate,
                        "Đúng / tổng (tất cả)": f"{p.total_correct}/{p.total_answers}",
                        "Số lần làm": p.attempts,
                        "Trang cần xem lại": ", ".join(map(str, p.review_pages)),
                    }
                    for p in progress
                ],
                hide_index=True,
            )
        with st.expander("Cách đánh giá"):
            rules = " · ".join(f"{label}: từ {t}%" for t, _, label in LEVELS)
            st.markdown(
                f"Tính trên {RECENT_ANSWERS} câu trả lời gần nhất của mỗi chủ đề (câu bỏ trống tính là sai). "
                f"Cần ít nhất {MIN_ANSWERS} câu mới đánh giá. {rules}."
            )


# ---------------- Tài liệu ----------------
def upload_document(uploaded, read_visuals: bool):
    bar = None

    def progress(label):
        def update(done, total):
            nonlocal bar
            bar = bar or st.progress(0.0)
            bar.progress(done / total, text=f"{label}: {done}/{total} trang")

        return update

    with st.spinner("Đang đọc tài liệu (trang scan, bảng và hình được Gemini đọc, có thể mất vài phút)..."):
        with SessionLocal() as db:
            try:
                doc = process_pdf(
                    db,
                    uploaded.name,
                    uploaded.getvalue(),
                    on_ocr_progress=progress("Đang nhận dạng chữ trong trang scan bằng Gemini"),
                    read_visuals=read_visuals,
                    on_visual_progress=progress("Đang đọc bảng và hình bằng Gemini"),
                )
            except DocumentError as exc:
                st.error(str(exc))
                return
            doc_id, summary = doc.id, f"'{doc.filename}': {doc.page_count} trang, {doc.chunk_count} đoạn"
    with st.spinner("Đang tạo embedding và lưu vào FAISS..."):
        with SessionLocal() as db:
            try:
                count = index_document(db, doc_id)
                flash(f"Đã xử lý {summary}, tạo embedding cho {count} đoạn.")
            except EmbeddingError as exc:
                flash(f"Đã lưu {summary} nhưng chưa tạo được embedding. {exc}", "warning")
    st.rerun()


def remove_document(doc_id: int, filename: str):
    with SessionLocal() as db:
        try:
            delete_document(db, doc_id)
        except DocumentError as exc:
            st.error(str(exc))
            return
    for key in ("quiz_ids", "quiz_rejected", "attempt_id"):  # bài quiz đang mở có thể thuộc tài liệu vừa xóa
        st.session_state.pop(key, None)
    flash(f"Đã xóa '{filename}' cùng chủ đề, câu hỏi và lịch sử làm bài của nó.")
    st.rerun()


with tab_docs:
    if DEMO:
        st.info(
            "Bản demo không cho tải PDF lên hay xóa tài liệu. Muốn dùng tài liệu của bạn, "
            f"hãy chạy ứng dụng trên máy theo hướng dẫn ở [GitHub]({REPO_URL})."
        )
    else:
        with st.container(border=True):
            st.subheader("Tải tài liệu mới")
            uploaded = st.file_uploader("Chọn file PDF", type=["pdf"])
            read_visuals = st.checkbox(
                "Đọc bảng và hình bằng Gemini (lâu hơn với tài liệu nhiều hình)",
                value=True,
                help="Trang có hình lớn hoặc nhiều dòng số liệu được gửi cho Gemini để chuyển bảng thành "
                "markdown và mô tả hình. Kết quả thành các đoạn riêng, cùng số trang.",
            )
            b1, b2, _ = st.columns([1, 1, 3])
            with b1:
                if st.button("Xử lý tài liệu", type="primary", disabled=uploaded is None, width="stretch"):
                    upload_document(uploaded, read_visuals)
            with b2:
                sample_button("sample_docs")

    st.subheader("Thư viện tài liệu")
    with SessionLocal() as db:
        documents = list_documents(db)
        if not documents:
            st.info("Chưa có tài liệu nào. Hãy tải một file PDF ở trên.")
        for doc in documents:
            with st.container(border=True):
                info, action = st.columns([5, 1])
                info.markdown(f"**📄 {doc.filename}**")
                info.caption(
                    f"{doc.page_count} trang · {doc.chunk_count} đoạn · tải lúc {local_time(doc.created_at)}"
                )
                if not DEMO:
                    with action.popover("🗑️ Xóa", width="stretch"):
                        st.markdown(f"Xóa **{doc.filename}**?")
                        st.caption("Chủ đề, câu hỏi và lịch sử làm bài của tài liệu này cũng bị xóa. Không hoàn tác được.")
                        if st.button("Xóa vĩnh viễn", key=f"delete_{doc.id}", type="primary"):
                            remove_document(doc.id, doc.filename)
                with st.expander("Xem nội dung"):
                    for chunk in get_chunks(db, doc.id):
                        st.markdown(f"**Trang {chunk.page_number} · đoạn {chunk.chunk_index}**")
                        st.text(chunk.content)


# ---------------- Hỏi đáp ----------------
def show_answer(question):
    with st.spinner("Đang tìm trong tài liệu và soạn câu trả lời..."):
        with SessionLocal() as db:
            try:
                result = answer_question(db, question)
            except (EmbeddingError, RagError) as exc:
                st.error(str(exc))
                return
    use_quota("questions")
    with st.chat_message("user"):
        st.markdown(question)
    with st.chat_message("assistant", avatar="📚"):
        if not result.found:
            st.info(result.answer)
            return
        st.markdown(result.answer)
        if not result.sources:
            st.warning("Câu trả lời không ghi nguồn, hãy kiểm tra lại với tài liệu.")
            return
        st.markdown(" ".join(f":violet-badge[📄 [{s.number}] {s.filename} · tr. {s.page_number}]" for s in result.sources))
        for source in result.sources:
            with st.expander(f"Xem đoạn nguồn [{source.number}] · trang {source.page_number}"):
                st.text(source.content)


with tab_qa:
    st.subheader("Hỏi đáp tài liệu")
    st.caption("Câu trả lời chỉ dựa trên tài liệu đã tải và ghi rõ trang nguồn.")
    left = quota_left("questions")
    with st.form("qa_form"):
        question = st.text_input("Câu hỏi", placeholder="Ví dụ: Vòng lặp for dùng để làm gì?")
        asked = st.form_submit_button("Hỏi", type="primary", disabled=left == 0)
    quota_note = st.empty()  # điền sau khi trả lời để số lượt còn lại luôn đúng
    if asked and question.strip() and left != 0:
        show_answer(question)
    if DEMO:
        quota_message(quota_note, "questions", "câu hỏi")


# ---------------- Quiz ----------------
# st.session_state giữ dữ liệu giữa các lần Streamlit chạy lại trang (mỗi lần bấm nút).
# quiz_ids: các câu hỏi của bài đang làm. attempt_id: kết quả vừa chấm.


def reset_quiz():
    for key in ("quiz_ids", "quiz_rejected", "attempt_id"):
        st.session_state.pop(key, None)


def quiz_setup(db):
    documents = list_documents(db)
    if not documents:
        st.info("Chưa có tài liệu nào. Hãy tải PDF ở tab Tài liệu.")
        return
    names = {d.id: d.filename for d in documents}
    doc_id = st.selectbox("Tài liệu", list(names), format_func=names.get)
    topics = list_topics(db, doc_id)
    if not topics:
        st.info("Tài liệu này chưa có chủ đề.")
        if st.button("Gợi ý chủ đề bằng AI", type="primary"):
            # Có khóa: người bấm sau chờ người bấm trước xong rồi dùng lại chủ đề đã có, không gọi AI lần nữa.
            with st.spinner("AI đang đọc tài liệu và tìm chủ đề..."), shared_lock():
                try:
                    suggest_topics(db, doc_id)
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
    if DEMO:
        quota_message(st, "quizzes", "lần tạo quiz")
    if st.button("Tạo quiz", type="primary", disabled=left == 0) and left != 0:
        with st.spinner("AI đang soạn câu hỏi và hệ thống đang kiểm tra từng câu..."):
            try:
                saved, rejected = generate_quiz(db, topic_id, num, difficulty)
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
    st.markdown(f"**{questions[0].topic.name}** · {len(questions)} câu · {DIFFICULTIES[questions[0].difficulty]}")
    if rejected:
        st.caption(f"Đã loại {len(rejected)} câu AI sinh không đạt: " + "; ".join(rejected))

    with st.form("quiz_form"):
        for n, q in enumerate(questions, start=1):
            st.radio(
                f"**Câu {n}.** {q.question_text}",
                options=range(4),
                format_func=lambda i, q=q: f"{'ABCD'[i]}. {q.options[i]}",
                index=None,
                key=f"answer_{q.id}",
            )
        submitted = st.form_submit_button("Nộp bài", type="primary")
    if submitted:
        answers = {q.id: st.session_state.get(f"answer_{q.id}") for q in questions}
        attempt = submit_quiz(db, [q.id for q in questions], answers)
        st.session_state.attempt_id = attempt.id
        st.rerun()
    if st.button("Bỏ bài này, tạo quiz khác"):
        reset_quiz()
        st.rerun()


def quiz_result(db):
    attempt = db.get(QuizAttempt, st.session_state.attempt_id)
    if attempt is None:  # tài liệu đã bị xóa
        reset_quiz()
        st.rerun()
    st.metric("Điểm", f"{attempt.score_percent:g}%", f"{attempt.correct_count}/{attempt.total_questions} câu đúng",
              border=True)
    for n, answer in enumerate(attempt.answers, start=1):
        q = answer.question
        icon = "✅" if answer.is_correct else "❌"
        with st.expander(f"{icon} Câu {n}. {q.question_text}", expanded=not answer.is_correct):
            chosen = "bỏ trống" if answer.selected_index is None else (
                f"{'ABCD'[answer.selected_index]}. {q.options[answer.selected_index]}"
            )
            st.markdown(f"**Bạn chọn:** {chosen}")
            st.markdown(f"**Đáp án đúng:** {'ABCD'[q.correct_index]}. {q.options[q.correct_index]}")
            st.markdown(f"**Giải thích:** {q.explanation}")
            if q.chunk is not None:
                st.caption(f"Nguồn: {q.chunk.document.filename} · trang {q.chunk.page_number}")
    if st.button("Làm quiz mới", type="primary"):
        reset_quiz()
        st.rerun()


with tab_quiz:
    with SessionLocal() as db:
        with st.container(border=True):
            if "attempt_id" in st.session_state:
                quiz_result(db)
            elif "quiz_ids" in st.session_state:
                quiz_form(db)
            else:
                quiz_setup(db)

        st.subheader("Lịch sử làm bài")
        attempts = list_attempts(db)
        if not attempts:
            st.caption("Chưa có lần làm bài nào.")
        else:
            st.dataframe(
                [
                    {
                        "Thời gian": local_time(a.created_at),
                        "Chủ đề": a.topic.name,
                        "Đúng": f"{a.correct_count}/{a.total_questions}",
                        "Điểm (%)": a.score_percent,
                    }
                    for a in attempts
                ],
                hide_index=True,
            )
