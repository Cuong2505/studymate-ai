"""Điểm vào của giao diện: cấu hình trang, chế độ demo, thanh bên và điều hướng 5 trang.

Nội dung từng trang nằm trong ui/, phần dùng chung (chế độ demo, lượt dùng, kiểu dáng) trong ui/common.py.
"""

import os

import streamlit as st

from app import database
from ui.common import PAGES, apply_style, is_demo, prepare_demo_once, read_secret, render_sidebar, show_flash

st.set_page_config(page_title="StudyMate AI", page_icon=":material/school:", layout="wide")

api_key = read_secret("GEMINI_API_KEY")
if api_key:
    os.environ.setdefault("GEMINI_API_KEY", str(api_key))
DEMO = is_demo()

database.init_db()
apply_style()

page = st.navigation(
    [
        st.Page(PAGES["tong_quan"], title="Tổng quan", icon=":material/dashboard:", default=True),
        st.Page(PAGES["tai_lieu"], title="Tài liệu", icon=":material/description:"),
        st.Page(PAGES["hoi_dap"], title="Hỏi đáp", icon=":material/forum:"),
        st.Page(PAGES["quiz"], title="Quiz", icon=":material/quiz:"),
        st.Page(PAGES["phan_tich"], title="Phân tích học tập", icon=":material/insights:"),
    ]
)
render_sidebar(DEMO)
if DEMO:
    prepare_demo_once()
show_flash()
page.run()
