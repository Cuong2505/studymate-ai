"""Trang Tài liệu: danh sách tài liệu kèm số trang, số đoạn. Tải lên và xóa chỉ có ở chế độ đầy đủ."""

import streamlit as st

from app import database, document_service, embedding_service
from app.document_service import DocumentError
from app.embedding_service import EmbeddingError
from ui.common import REPO_URL, flash, is_demo, local_time, page_header, reset_quiz, sample_button


def upload_document(uploaded, read_visuals: bool):
    bar = None

    def progress(label):
        def update(done, total):
            nonlocal bar
            bar = bar or st.progress(0.0)
            bar.progress(done / total, text=f"{label}: {done}/{total} trang")

        return update

    with st.spinner("Đang đọc tài liệu (trang scan, bảng và hình được Gemini đọc, có thể mất vài phút)..."):
        with database.SessionLocal() as db:
            try:
                doc = document_service.process_pdf(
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
        with database.SessionLocal() as db:
            try:
                count = embedding_service.index_document(db, doc_id)
                flash(f"Đã xử lý {summary}, tạo embedding cho {count} đoạn.")
            except EmbeddingError as exc:
                flash(f"Đã lưu {summary} nhưng chưa tạo được embedding. {exc}", "warning")
    st.rerun()


def remove_document(doc_id: int, filename: str):
    with database.SessionLocal() as db:
        try:
            document_service.delete_document(db, doc_id)
        except DocumentError as exc:
            st.error(str(exc))
            return
    reset_quiz()  # bài quiz đang mở có thể thuộc tài liệu vừa xóa
    flash(f"Đã xóa '{filename}' cùng chủ đề, câu hỏi và lịch sử làm bài của nó.")
    st.rerun()


page_header(":material/description:", "Tài liệu", "Các tài liệu PDF đã xử lý, kèm số trang, số đoạn và nội dung từng đoạn.")
demo = is_demo()

if demo:
    st.info(
        "Bản demo dùng các tài liệu mẫu có sẵn, không cho tải PDF lên hay xóa tài liệu. Muốn dùng tài liệu của bạn, "
        f"hãy chạy ứng dụng trên máy theo hướng dẫn ở [GitHub]({REPO_URL}).",
        icon=":material/lock:",
    )
else:
    with st.container(border=True, key="card-upload"):
        st.markdown("#### :material/upload_file: Tải tài liệu mới")
        uploaded = st.file_uploader("Chọn file PDF", type=["pdf"])
        read_visuals = st.checkbox(
            "Đọc bảng và hình bằng Gemini (lâu hơn với tài liệu nhiều hình)",
            value=True,
            help="Trang có hình lớn hoặc nhiều dòng số liệu được gửi cho Gemini để chuyển bảng thành "
            "markdown và mô tả hình. Kết quả thành các đoạn riêng, cùng số trang.",
        )
        with st.container(horizontal=True):
            if st.button("Xử lý tài liệu", type="primary", icon=":material/play_arrow:", disabled=uploaded is None):
                upload_document(uploaded, read_visuals)
            sample_button("sample_docs")

with database.SessionLocal() as db:
    documents = document_service.list_documents(db)
    st.markdown(f"#### :material/folder_open: Thư viện tài liệu ({len(documents)})")
    if not documents:
        st.info("Chưa có tài liệu nào." + ("" if demo else " Hãy tải một file PDF ở trên."))
    for doc in documents:
        with st.container(border=True, key=f"card-doc-{doc.id}"):
            info, action = st.columns([5, 1], vertical_alignment="center")
            info.markdown(f"**:material/picture_as_pdf: {doc.filename}**")
            info.markdown(
                f":violet-badge[:material/article: {doc.page_count} trang] "
                f":blue-badge[:material/segment: {doc.chunk_count} đoạn] "
                f":gray-badge[:material/schedule: tải lúc {local_time(doc.created_at)}]"
            )
            if not demo:
                with action.popover("Xóa", icon=":material/delete:", width="stretch"):
                    st.markdown(f"Xóa **{doc.filename}**?")
                    st.caption("Chủ đề, câu hỏi và lịch sử làm bài của tài liệu này cũng bị xóa. Không hoàn tác được.")
                    if st.button("Xóa vĩnh viễn", key=f"delete_{doc.id}", type="primary"):
                        remove_document(doc.id, doc.filename)
            with st.expander("Xem nội dung", icon=":material/visibility:"):
                for chunk in document_service.get_chunks(db, doc.id):
                    st.markdown(f"**Trang {chunk.page_number} · đoạn {chunk.chunk_index}**")
                    st.text(chunk.content)
