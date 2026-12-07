"""Trang Phân tích học tập: mức độ thành thạo theo chủ đề và trang cần đọc lại, chỉ từ kết quả làm bài thật."""

import altair as alt
import pandas as pd
import streamlit as st

from app import database
from app.analytics_service import LEVEL_LABELS, LEVELS, MIN_ANSWERS, RECENT_ANSWERS, topic_progress
from ui.common import DEMO_HISTORY_NOTE, LEVEL_COLORS, PAGES, is_demo, page_header

BAR_COLORS = {  # màu cột theo mức độ, khớp với màu nhãn
    "can_cai_thien": "#EF4444",
    "dang_tien_bo": "#F59E0B",
    "tot": "#3B82F6",
    "thanh_thao": "#10B981",
    "chua_du_du_lieu": "#94A3B8",
}


def rate_chart(progress):
    rated = [p for p in progress if p.recent_rate is not None]
    df = pd.DataFrame(
        [
            {
                "chu_de": p.topic_name,
                "ty_le": p.recent_rate,
                "muc_do": p.level_label,
                "cau": f"{p.recent_correct}/{p.recent_answers}",
            }
            for p in rated
        ]
    )
    levels = [key for key in BAR_COLORS if any(p.level == key for p in rated)]
    color = alt.Color(
        "muc_do:N",
        title="Mức độ",
        scale=alt.Scale(domain=[LEVEL_LABELS[k] for k in levels], range=[BAR_COLORS[k] for k in levels]),
        legend=alt.Legend(orient="bottom"),
    )
    return (
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=4, size=18)
        .encode(
            x=alt.X("ty_le:Q", title=f"% đúng ({RECENT_ANSWERS} câu gần nhất)", scale=alt.Scale(domain=[0, 100]),
                    axis=alt.Axis(values=[0, 25, 50, 75, 100])),
            y=alt.Y("chu_de:N", title=None, sort="x", axis=alt.Axis(labelLimit=260)),
            color=color,
            tooltip=[
                alt.Tooltip("chu_de:N", title="Chủ đề"),
                alt.Tooltip("ty_le:Q", title="% đúng"),
                alt.Tooltip("cau:N", title="Đúng / số câu"),
                alt.Tooltip("muc_do:N", title="Mức độ"),
            ],
        )
        .properties(height=alt.Step(32), background="transparent")
    )


page_header(
    ":material/insights:",
    "Phân tích học tập",
    f"Mức độ thành thạo từng chủ đề, tính trên {RECENT_ANSWERS} câu trả lời gần nhất. Chỉ dùng kết quả làm bài thật.",
)
if is_demo():
    st.caption(DEMO_HISTORY_NOTE)

with database.SessionLocal() as db:
    progress = topic_progress(db)

if not progress:
    st.info(
        "Chưa có chủ đề nào. Vào trang Quiz, chọn tài liệu và bấm **Gợi ý chủ đề bằng AI**, rồi làm bài đầu tiên.",
        icon=":material/info:",
    )
    st.page_link(PAGES["quiz"], label="Đến trang Quiz", icon=":material/arrow_forward:")
    st.stop()

counts = {key: sum(p.level == key for p in progress) for key in LEVEL_COLORS}
cols = st.columns(5)
for col, (keys, label, icon) in zip(
    cols,
    [
        (["can_cai_thien"], "Cần cải thiện", ":material/priority_high:"),
        (["dang_tien_bo"], "Đang tiến bộ", ":material/trending_up:"),
        (["tot"], "Tốt", ":material/thumb_up:"),
        (["thanh_thao"], "Thành thạo", ":material/workspace_premium:"),
        (["chua_du_du_lieu", "chua_lam"], "Chưa có mức", ":material/hourglass_empty:"),
    ],
):
    col.metric(label, sum(counts[k] for k in keys), icon=icon, border=True)
st.caption(f"Số chủ đề ở mỗi mức. Chưa có mức: chủ đề chưa làm hoặc có ít hơn {MIN_ANSWERS} câu trả lời.")

if any(p.recent_rate is not None for p in progress):
    with st.container(border=True, key="card-rates"):
        st.markdown("#### :material/bar_chart: Tỷ lệ đúng theo chủ đề")
        st.altair_chart(rate_chart(progress), width="stretch")

st.markdown("#### :material/menu_book: Gợi ý ôn tập")
st.caption("Chủ đề cần ôn nhất xếp trước. Trang cần đọc lại lấy từ nguồn của các câu trả lời sai gần đây.")
cols = st.columns(2)
for i, p in enumerate(progress):
    with cols[i % 2].container(border=True, key=f"card-topic-{p.topic_id}"):
        st.markdown(f"**{p.topic_name}** &nbsp; :{LEVEL_COLORS[p.level]}-badge[{p.level_label}]")
        st.caption(f":material/description: {p.document_name} · {p.attempts} lần làm")
        if p.recent_rate is not None:
            st.progress(p.recent_rate / 100,
                        text=f"{p.recent_rate:g}% đúng ({p.recent_correct}/{p.recent_answers} câu gần nhất)")
        if p.review_pages:
            st.markdown(f":material/bookmark: **Trang cần đọc lại:** {', '.join(map(str, p.review_pages))}")
        st.markdown(f":material/lightbulb: {p.recommendation}")

with st.expander("Bảng chi tiết theo chủ đề", icon=":material/table_chart:"):
    st.dataframe(
        [
            {
                "Chủ đề": p.topic_name,
                "Tài liệu": p.document_name,
                "Mức độ": p.level_label,
                f"% đúng ({RECENT_ANSWERS} câu gần nhất)": p.recent_rate,
                "Đúng / tổng (tất cả)": f"{p.total_correct}/{p.total_answers}",
                "Số lần làm": p.attempts,
                "Trang cần đọc lại": ", ".join(map(str, p.review_pages)),
            }
            for p in progress
        ],
        hide_index=True,
    )
with st.expander("Cách đánh giá", icon=":material/help:"):
    rules = " · ".join(f"{label}: từ {t}%" for t, _, label in LEVELS)
    st.markdown(
        f"Tính trên {RECENT_ANSWERS} câu trả lời gần nhất của mỗi chủ đề (câu bỏ trống tính là sai). "
        f"Cần ít nhất {MIN_ANSWERS} câu mới đánh giá. {rules}."
    )
