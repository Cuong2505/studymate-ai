"""Trang Tổng quan: số liệu thật từ database và biểu đồ điểm theo thời gian."""

import altair as alt
import pandas as pd
import streamlit as st

from app import database
from app.analytics_service import score_history, topic_progress
from app.document_service import list_documents
from app.models import QuizAttempt
from ui.common import PAGES, is_demo, local_time, page_header, sample_button


def score_chart(history):
    df = pd.DataFrame([{**h, "thoi_gian": local_time(h["thoi_gian"])} for h in history])
    x = alt.X("lan:O", title="Lần làm bài", axis=alt.Axis(labelAngle=0))
    y_scale = alt.Scale(domain=[0, 100])
    points = (
        alt.Chart(df)
        .mark_circle(size=120, opacity=0.9)
        .encode(
            x=x,
            y=alt.Y("diem:Q", title="Điểm (%)", scale=y_scale),
            color=alt.Color("tai_lieu:N", title="Tài liệu", legend=alt.Legend(orient="bottom", labelLimit=0, columns=4)),
            tooltip=[
                alt.Tooltip("thoi_gian:N", title="Thời gian"),
                alt.Tooltip("tai_lieu:N", title="Tài liệu"),
                alt.Tooltip("chu_de:N", title="Chủ đề"),
                alt.Tooltip("diem:Q", title="Điểm (%)"),
            ],
        )
    )
    running = (
        alt.Chart(df)
        .mark_line(color="#94A3B8", strokeDash=[4, 3])
        .encode(
            x=x,
            y=alt.Y("dung_cong_don:Q", scale=y_scale),
            tooltip=[alt.Tooltip("dung_cong_don:Q", title="Tỷ lệ đúng cộng dồn (%)")],
        )
    )
    return (running + points).properties(height=320, background="transparent")


page_header(
    ":material/dashboard:",
    "Tổng quan",
    "Học từ chính tài liệu của bạn: hỏi đáp có trích nguồn, quiz tự động, theo dõi tiến độ theo chủ đề.",
)

with database.SessionLocal() as db:
    documents = list_documents(db)
    progress = topic_progress(db)
    history = score_history(db)
    # Tài liệu của từng lần làm bài, để tô màu biểu đồ theo tài liệu (ít màu hơn theo chủ đề)
    doc_at = {a.created_at: a.topic.document.filename for a in db.query(QuizAttempt)}
for h in history:
    h["tai_lieu"] = doc_at.get(h["thoi_gian"], "")

done = [p for p in progress if p.total_answers]
answers = sum(p.total_answers for p in done)
correct = sum(p.total_correct for p in done)
c1, c2, c3, c4 = st.columns(4)
c1.metric("Tài liệu", len(documents), icon=":material/description:", border=True,
          help="Số tài liệu PDF đã xử lý.")
c2.metric("Chủ đề đã luyện", f"{len(done)}/{len(progress)}", icon=":material/topic:", border=True,
          help="Số chủ đề đã làm quiz ít nhất một lần / tổng số chủ đề.")
c3.metric("Lần làm quiz", len(history), icon=":material/quiz:", border=True,
          help="Số bài quiz đã nộp.")
c4.metric("Tỷ lệ đúng chung", f"{100 * correct / answers:.0f}%" if answers else "–", icon=":material/task_alt:",
          border=True, help="Số câu đúng / số câu đã trả lời trong mọi bài quiz (câu bỏ trống tính là sai).")
if is_demo():
    st.caption(
        ":material/info: Bản demo: lịch sử làm bài dùng chung cho mọi người xem và mất khi ứng dụng khởi động lại."
    )

if not documents:
    with st.container(border=True, key="card-start"):
        st.markdown("#### :material/rocket_launch: Bắt đầu trong 3 bước")
        st.markdown(
            "1. Thêm tài liệu: tải PDF ở trang **Tài liệu**, hoặc dùng 3 tài liệu mẫu.\n"
            "2. Đặt câu hỏi ở trang **Hỏi đáp**, câu trả lời kèm trang nguồn.\n"
            "3. Làm quiz ở trang **Quiz**, rồi xem mức độ thành thạo ở trang **Phân tích học tập**."
        )
        with st.container(horizontal=True, vertical_alignment="center"):
            if not is_demo():
                st.page_link(PAGES["tai_lieu"], label="Tải tài liệu lên", icon=":material/upload_file:")
            sample_button("sample_home")

with st.container(border=True, key="card-chart"):
    st.markdown("#### :material/show_chart: Điểm theo thời gian")
    if history:
        st.caption("Mỗi chấm là một lần làm bài, màu theo tài liệu. Đường nét đứt là tỷ lệ đúng cộng dồn.")
        st.altair_chart(score_chart(history), width="stretch")
    else:
        st.caption("Chưa có lần làm bài nào. Biểu đồ hiện sau bài quiz đầu tiên.")
        st.page_link(PAGES["quiz"], label="Làm quiz đầu tiên", icon=":material/arrow_forward:")
