"""Trang Hỏi đáp: dạng chat, mỗi câu hỏi được trả lời độc lập, nguồn trích dẫn mở ra xem được."""

import streamlit as st

from app import database, rag_service
from app.document_service import list_documents
from app.embedding_service import EmbeddingError
from app.rag_service import RagError
from ui.common import PAGES, is_demo, page_header, quota_left, quota_message, suggested_questions, use_quota

USER_AVATAR = ":material/person:"
BOT_AVATAR = ":material/smart_toy:"


def user_message(question: str, key: str):
    with st.container(key=key):  # key để CSS tô màu tin nhắn của người hỏi
        with st.chat_message("user", avatar=USER_AVATAR):
            st.markdown(question)


def show_answer(item: dict, n: int):
    """Một lượt hỏi đáp đã có kết quả (lưu trong st.session_state.qa_history)."""
    user_message(item["question"], f"qa-user-{n}")
    with st.chat_message("assistant", avatar=BOT_AVATAR):
        if "error" in item:
            st.error(item["error"])
            return
        result = item["result"]
        if not result.found:
            st.info(result.answer, icon=":material/search_off:")
            return
        st.markdown(result.answer)
        if not result.sources:
            st.warning("Câu trả lời không ghi nguồn, hãy kiểm tra lại với tài liệu.")
            return
        st.caption(f"Nguồn trích dẫn ({len(result.sources)}), bấm để xem đoạn gốc:")
        for source in result.sources:
            with st.expander(f"[{source.number}] {source.filename} · trang {source.page_number}",
                             icon=":material/format_quote:"):
                st.text(source.content)


def ask(question: str):
    """Gọi RAG cho một câu hỏi, lưu kết quả vào lịch sử trên màn hình rồi vẽ lại trang."""
    user_message(question, "qa-user-new")
    with st.chat_message("assistant", avatar=BOT_AVATAR):
        with st.spinner("Đang tìm trong tài liệu và soạn câu trả lời..."):
            with database.SessionLocal() as db:
                try:
                    item = {"question": question, "result": rag_service.answer_question(db, question)}
                except (EmbeddingError, RagError) as exc:
                    item = {"question": question, "error": str(exc)}
    if "result" in item:
        use_quota("questions")  # câu bị lỗi không tính lượt
    st.session_state.qa_history.append(item)
    st.rerun()  # vẽ lại để thanh bên và ô nhập cập nhật số lượt còn lại


def pick_suggestion(question: str):
    st.session_state.pending_question = question


page_header(
    ":material/forum:",
    "Hỏi đáp",
    "Câu trả lời chỉ dựa trên tài liệu đã tải và ghi rõ trang nguồn.",
)
st.info(
    "Mỗi câu hỏi được trả lời **độc lập**: hệ thống không nhớ các câu hỏi trước. Hãy hỏi đủ ý, ví dụ "
    "\"Vòng lặp while trong Python lặp lại khi nào?\" thay vì \"Còn while thì sao?\".",
    icon=":material/info:",
)

with database.SessionLocal() as db:
    filenames = {d.filename for d in list_documents(db)}
history = st.session_state.setdefault("qa_history", [])
left = quota_left("questions")
can_ask = bool(filenames) and left != 0

if not filenames:
    st.warning("Chưa có tài liệu nào để hỏi.", icon=":material/folder_off:")
    st.page_link(PAGES["tai_lieu"], label="Thêm tài liệu", icon=":material/arrow_forward:")

suggestions = suggested_questions(filenames)
if suggestions:
    # Khi chưa hỏi gì thì hiện rõ; đã có cuộc trò chuyện thì thu gọn lại cho đỡ chiếm chỗ.
    box = st.expander("Câu hỏi gợi ý", icon=":material/lightbulb:") if history else (
        st.container(border=True, key="card-suggestions")
    )
    with box:
        st.caption(":material/lightbulb: Câu hỏi gợi ý (lấy từ bộ đánh giá của tài liệu mẫu)")
        with st.container(horizontal=True):
            for i, question in enumerate(suggestions):
                st.button(question, key=f"suggest_{i}", disabled=not can_ask, on_click=pick_suggestion,
                          args=(question,))

for n, item in enumerate(history):
    show_answer(item, n)

if history:
    if st.button("Xóa cuộc trò chuyện trên màn hình", icon=":material/restart_alt:", type="tertiary"):
        st.session_state.qa_history = []
        st.rerun()

if is_demo():
    quota_message(st, "questions", "câu hỏi")

typed = st.chat_input("Đặt câu hỏi về nội dung tài liệu...", disabled=not can_ask)
question = (typed or st.session_state.pop("pending_question", None) or "").strip()
if question and can_ask:
    ask(question)
