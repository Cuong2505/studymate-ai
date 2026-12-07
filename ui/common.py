"""Phần dùng chung của giao diện: chế độ demo, lượt dùng, kiểu dáng và vài hàm hiển thị.

Module này chỉ được import một lần, còn các file trang chạy lại mỗi lần Streamlit vẽ trang.
Vì vậy ở đây các service được gọi qua tên module (database.SessionLocal(), ...) để test
thay được chúng bằng hàm giả.
"""

import json
import os
import shutil
import sqlite3
import threading
from contextlib import closing
from datetime import timezone
from pathlib import Path

import streamlit as st

from app import database, document_service, embedding_service
from app.database import BASE_DIR, file_sha256
from app.document_service import DocumentError
from app.embedding_service import EmbeddingError

DEMO_LIMITS = {"questions": 10, "quizzes": 2}  # số lượt mỗi phiên ở bản demo
REPO_URL = "https://github.com/Cuong2505/studymate-ai"
SAMPLE_DIR = BASE_DIR / "evaluation" / "data"  # tài liệu mẫu đi kèm dự án
SEED_DIR = BASE_DIR / "demo_seed"  # dữ liệu làm sẵn cho bản demo, xem demo_seed/README.md
DATASET_FILE = BASE_DIR / "evaluation" / "dataset.json"  # câu hỏi gợi ý lấy từ bộ đánh giá
WIKI_QUESTIONS_FILE = BASE_DIR / "evaluation" / "wiki" / "questions.json"
UI_DIR = BASE_DIR / "ui"

DEMO_HISTORY_NOTE = (
    ":material/info: Bản demo: các lần làm bài có sẵn là dữ liệu mẫu (câu hỏi do Gemini sinh, hệ thống chấm thật, "
    "đáp án do script chọn). Bài bạn làm được thêm vào lịch sử dùng chung này."
)

# Đường dẫn file của từng trang (tính từ streamlit_app.py), dùng cho st.navigation và st.page_link.
PAGES = {
    "tong_quan": "ui/tong_quan.py",
    "tai_lieu": "ui/tai_lieu.py",
    "hoi_dap": "ui/hoi_dap.py",
    "quiz": "ui/quiz.py",
    "phan_tich": "ui/phan_tich.py",
}

LEVEL_COLORS = {
    "can_cai_thien": "red",
    "dang_tien_bo": "orange",
    "tot": "blue",
    "thanh_thao": "green",
    "chua_du_du_lieu": "gray",
    "chua_lam": "gray",
}

CSS = """
<style>
.block-container {padding-top: 2.6rem; padding-bottom: 5rem; max-width: 1180px;}
h1, h2, h3, h4 {letter-spacing: -0.015em;}

/* Thẻ trắng: container có viền, form, metric, expander, tin nhắn chat */
[class*="st-key-card"], [data-testid="stForm"], [data-testid="stMetric"] {
  background: #FFFFFF;
  box-shadow: 0 1px 2px rgba(15, 23, 42, .04), 0 6px 18px rgba(15, 23, 42, .05);
}
[class*="st-key-card"] {border-radius: 1rem;}
[data-testid="stMetric"] {padding: 1rem 1.15rem;}
[data-testid="stMetricValue"] {color: #4F46E5; font-weight: 700;}
/* Màn hình hẹp (laptop nhỏ, máy tính bảng): bớt lề, số nhỏ lại, nhãn xuống dòng thay vì bị cắt thành "..." */
[data-testid="stMetricLabel"] [data-testid="stMarkdownContainer"], [data-testid="stMetricLabel"] p {white-space: normal;}
@media (max-width: 1280px) {
  [data-testid="stMetric"] {padding: .25rem .3rem;}
  [data-testid="stMetricValue"] {font-size: 1.75rem;}
}
[data-testid="stExpander"] details {background: #FFFFFF;}
[data-testid="stChatMessage"] {
  background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 1rem;
  padding: 1rem 1.15rem; box-shadow: 0 1px 2px rgba(15, 23, 42, .04);
}
[class*="st-key-qa-user"] [data-testid="stChatMessage"] {background: #EEF2FF; border-color: #E0E7FF;}

/* Nút chính: dải màu chàm sang tím */
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {
  background: linear-gradient(135deg, #4F46E5 0%, #7C3AED 100%); border: none;
}
[data-testid="stBaseButton-primary"]:hover, [data-testid="stBaseButton-primaryFormSubmit"]:hover {
  filter: brightness(1.07); border: none;
}
[data-testid="stBaseButton-primary"]:disabled, [data-testid="stBaseButton-primaryFormSubmit"]:disabled {
  background: #E2E8F0; color: #94A3B8; filter: none;
}

/* Ô tải file: Streamlit chỉ có chữ tiếng Anh, thay bằng tiếng Việt (50 MB khớp maxUploadSize) */
[data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"] p {font-size: 0;}
[data-testid="stFileUploaderDropzone"] button [data-testid="stMarkdownContainer"] p::after {
  content: "Chọn file"; font-size: .875rem;
}
[data-testid="stFileUploaderDropzoneInstructions"] span {font-size: 0;}
[data-testid="stFileUploaderDropzoneInstructions"] span::after {
  content: "Kéo thả hoặc chọn một file PDF, tối đa 50 MB"; font-size: .875rem;
}

/* Thanh bên */
[data-testid="stSidebarNav"] a[aria-current="page"] {background: #EEF2FF;}
[data-testid="stSidebarNav"] a[aria-current="page"] span {color: #4338CA; font-weight: 600;}
</style>
"""


def read_secret(name: str):
    """Đọc st.secrets (ô Secrets trên Streamlit Cloud hoặc file .streamlit/secrets.toml).

    Không có file secrets thì trả về None, khi đó khóa vẫn lấy từ .env như cũ.
    """
    return st.secrets.get(name) if st.secrets.load_if_toml_exists() else None


def is_demo() -> bool:
    """Bản demo công khai: STUDYMATE_DEMO = true trong secrets (hoặc biến môi trường STUDYMATE_DEMO=1)."""
    return str(read_secret("STUDYMATE_DEMO") or os.environ.get("STUDYMATE_DEMO", "")).lower() in ("1", "true")


def apply_style():
    st.markdown(CSS, unsafe_allow_html=True)


def page_header(icon: str, title: str, subtitle: str):
    st.markdown(f"## {icon} {title}")
    st.caption(subtitle)


def local_time(dt):
    """Database lưu giờ UTC, hiển thị theo giờ máy."""
    return dt.replace(tzinfo=timezone.utc).astimezone().strftime("%d/%m/%Y %H:%M")


def flash(message: str, kind: str = "success"):
    """Lưu thông báo để hiện sau khi trang tải lại (st.rerun)."""
    st.session_state.flash = (kind, message)


def show_flash():
    if "flash" in st.session_state:
        kind, message = st.session_state.pop("flash")
        getattr(st, kind)(message)


@st.cache_resource
def shared_lock() -> threading.Lock:
    """Khóa dùng chung cho mọi phiên đang mở, để hai người bấm cùng lúc không thêm trùng dữ liệu."""
    return threading.Lock()


# ---------------- Lượt dùng ở bản demo ----------------
def quota_left(kind: str) -> int | None:
    """Số lượt còn lại của phiên này ở bản demo; None khi không phải bản demo (không giới hạn)."""
    if not is_demo():
        return None
    return DEMO_LIMITS[kind] - st.session_state.get(f"used_{kind}", 0)


def use_quota(kind: str):
    if is_demo():
        st.session_state[f"used_{kind}"] = st.session_state.get(f"used_{kind}", 0) + 1


def quota_message(place, kind: str, unit: str):
    """Hiện số lượt còn lại; hết lượt thì hiện cảnh báo (nút đã bị khóa nên bấm không có tác dụng)."""
    left, limit = quota_left(kind), DEMO_LIMITS[kind]
    if left:
        place.caption(f"Bản demo: còn {left}/{limit} {unit} trong phiên này.")
    else:
        place.warning(f"Bạn đã dùng hết {limit} {unit} của phiên demo này.")


def reset_quiz():
    """Bỏ bài quiz đang mở (câu hỏi đang làm và kết quả vừa chấm)."""
    for key in ("quiz_ids", "quiz_rejected", "attempt_id"):
        st.session_state.pop(key, None)


# ---------------- Thanh bên ----------------
def render_sidebar(demo: bool):
    st.logo(str(UI_DIR / "logo.svg"), size="large", icon_image=str(UI_DIR / "logo_icon.svg"))
    with st.sidebar:
        with st.container(border=True, key="card-mode"):
            st.caption("Chế độ")
            if demo:
                st.badge("Demo", icon=":material/science:", color="violet")
                for kind, label in (("questions", "Câu hỏi"), ("quizzes", "Lượt tạo quiz")):
                    left, limit = max(quota_left(kind), 0), DEMO_LIMITS[kind]
                    st.progress(left / limit, text=f"{label} còn lại: {left}/{limit}")
                st.caption(
                    "Dùng tài liệu mẫu có sẵn, không tải lên hay xóa. Lịch sử làm bài dùng chung cho mọi người xem "
                    "và trở về dữ liệu mẫu khi ứng dụng khởi động lại."
                )
            else:
                st.badge("Đầy đủ", icon=":material/verified:", color="green")
                st.caption("Tải PDF lên, hỏi đáp và tạo quiz không giới hạn lượt.")
        st.markdown(f":material/code: [Mã nguồn trên GitHub]({REPO_URL})")


# ---------------- Tài liệu mẫu ----------------
def document_hashes(db_file: Path) -> set[str]:
    """Mã băm các tài liệu trong một file database (tập rỗng nếu chưa có file hoặc chưa có bảng)."""
    if not db_file.exists():
        return set()
    try:
        with closing(sqlite3.connect(db_file)) as con:
            return {row[0] for row in con.execute("SELECT file_hash FROM documents")}
    except sqlite3.Error:
        return set()


def restore_demo_seed() -> bool:
    """Bản demo: chép database và chỉ mục FAISS làm sẵn trong demo_seed/ vào thay database hiện tại.

    Chỉ chép khi database chưa có gì hoặc chỉ có các PDF mẫu của evaluation/data (bản demo cũ),
    database có tài liệu khác thì không bao giờ bị thay. Embedding đã có sẵn trong chỉ mục nên
    không tốn lượt gọi Gemini. Gọi bên trong shared_lock(). Trả về True nếu đã chép.
    """
    seed_db, seed_index = SEED_DIR / "seed.db", SEED_DIR / "seed.faiss"
    if not (seed_db.exists() and seed_index.exists()):
        return False
    engine = database.SessionLocal.kw["bind"]  # lấy từ SessionLocal để test trỏ được sang database tạm
    db_file = Path(engine.url.database)
    current = document_hashes(db_file)
    samples = {file_sha256(path.read_bytes()) for path in SAMPLE_DIR.glob("*.pdf")}
    if not current <= samples or document_hashes(seed_db) <= current:
        return False
    engine.dispose()  # đóng các kết nối đang mở tới file database cũ
    try:
        # Chép database trước: nếu chép chỉ mục bị lỗi, prepare_demo sẽ tạo lại embedding còn thiếu.
        for source, target in ((seed_db, db_file), (seed_index, Path(embedding_service.INDEX_PATH))):
            target.parent.mkdir(parents=True, exist_ok=True)
            temp = target.with_name(target.name + ".tmp")
            try:
                shutil.copyfile(source, temp)
                os.replace(temp, target)  # thay cả file một lần, không ghi đè dần lên file đang mở
            finally:
                temp.unlink(missing_ok=True)
    except OSError:
        return False
    return True


def prepare_demo():
    """Bản demo: dùng dữ liệu làm sẵn, rồi thêm tài liệu mẫu còn thiếu và tạo embedding cho đoạn chưa có trong FAISS.

    Ổ đĩa trên Streamlit Cloud bị xóa khi ứng dụng khởi động lại, nên người xem đầu tiên
    sau mỗi lần khởi động sẽ nạp lại dữ liệu mẫu. Lần tạo embedding trước bị lỗi thì lần sau làm lại.
    """
    with shared_lock():
        restore_demo_seed()
        with database.SessionLocal() as db:
            known = {d.file_hash for d in document_service.list_documents(db)}
            for path in sorted(SAMPLE_DIR.glob("*.pdf")):
                data = path.read_bytes()
                if file_sha256(data) not in known:
                    document_service.process_pdf(db, path.name, data)
            indexed = embedding_service.indexed_ids()
            for doc in document_service.list_documents(db):
                if any(chunk.id not in indexed for chunk in doc.chunks):
                    embedding_service.index_document(db, doc.id)


def prepare_demo_once():
    """Mỗi phiên kiểm tra tài liệu mẫu một lần."""
    if st.session_state.get("demo_ready"):
        return
    with st.spinner("Đang chuẩn bị tài liệu mẫu cho bản demo..."):
        try:
            prepare_demo()
        except (DocumentError, EmbeddingError) as exc:
            st.warning(f"Chưa chuẩn bị xong tài liệu mẫu, hãy tải lại trang sau ít phút. {exc}")
    st.session_state.demo_ready = True


def load_samples():
    """Thêm các PDF mẫu trong evaluation/data (bỏ qua file đã có)."""
    added, skipped, failed = [], [], []
    with st.spinner("Đang xử lý tài liệu mẫu và tạo embedding..."), shared_lock():
        for path in sorted(SAMPLE_DIR.glob("*.pdf")):
            with database.SessionLocal() as db:
                try:
                    doc = document_service.process_pdf(db, path.name, path.read_bytes())
                except DocumentError:
                    skipped.append(path.name)  # đã tải trước đó
                    continue
                try:
                    embedding_service.index_document(db, doc.id)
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
    if st.button("Dùng 3 tài liệu mẫu", key=key, icon=":material/auto_awesome:",
                 help="Python cơ bản, SQL cơ bản, Mạng máy tính"):
        load_samples()


# ---------------- Câu hỏi gợi ý ----------------
@st.cache_data
def dataset_questions() -> list[dict]:
    """Câu hỏi có đáp án trong các bộ đánh giá, mỗi câu ghi tài liệu chứa đáp án.

    Gồm câu có đáp án của evaluation/dataset.json và câu hỏi về bảng số liệu của bộ Wikipedia
    (evaluation/wiki/questions.json), để người xem thử được phần Gemini đọc bảng.
    """
    questions = []
    try:
        with open(DATASET_FILE, encoding="utf-8") as f:
            questions += json.load(f)["answerable"]
    except (OSError, ValueError, KeyError):
        pass
    try:
        with open(WIKI_QUESTIONS_FILE, encoding="utf-8") as f:
            questions += [q for q in json.load(f) if q.get("type") == "table"]
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return questions


def suggested_questions(filenames: set[str], limit: int = 6) -> list[str]:
    """Vài câu trong bộ đánh giá thuộc các tài liệu đang có, lấy lần lượt từng tài liệu."""
    by_doc: dict[str, list[str]] = {}
    for item in dataset_questions():
        if item.get("doc") in filenames:
            by_doc.setdefault(item["doc"], []).append(item["question"])
    picked, round_ = [], 0
    while len(picked) < limit and any(len(qs) > round_ for qs in by_doc.values()):
        picked += [qs[round_] for qs in by_doc.values() if len(qs) > round_]
        round_ += 1
    return picked[:limit]
