import hashlib
import threading
from pathlib import Path

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent
DATABASE_URL = f"sqlite:///{BASE_DIR / 'studymate.db'}"
STORAGE_DIR = BASE_DIR / "storage"
UPLOAD_DIR = STORAGE_DIR / "uploads"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()


def file_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def upgrade_db(bind) -> None:
    """Nâng cấp database cũ lên cấu trúc mới mà không mất dữ liệu.

    create_all chỉ tạo bảng mới, không thêm cột vào bảng đã có, nên cột mới phải thêm bằng tay.
    """
    columns = {c["name"] for c in inspect(bind).get_columns("documents")}
    with bind.begin() as conn:
        if "file_hash" not in columns:
            conn.execute(text("ALTER TABLE documents ADD COLUMN file_hash VARCHAR(64)"))
            conn.execute(
                text("CREATE INDEX IF NOT EXISTS ix_documents_file_hash ON documents (file_hash)")
            )
        # Tính dấu vân tay cho các tài liệu cũ còn trống, nếu file gốc vẫn còn.
        rows = conn.execute(
            text("SELECT id, stored_path FROM documents WHERE file_hash IS NULL")
        ).all()
        for doc_id, stored_path in rows:
            path = Path(stored_path)
            if path.exists():
                conn.execute(
                    text("UPDATE documents SET file_hash = :h WHERE id = :id"),
                    {"h": file_sha256(path.read_bytes()), "id": doc_id},
                )


_init_lock = threading.Lock()


def init_db():
    """Tạo các bảng nếu chưa có và nâng cấp bảng cũ.

    Có khóa vì nhiều phiên Streamlit có thể gọi cùng lúc trên database mới (ví dụ ngay sau khi deploy):
    hai luồng cùng thấy bảng chưa có rồi cùng tạo thì SQLite báo "table already exists".
    """
    from app import models  # noqa: F401  (cần import để Base biết các bảng)

    with _init_lock:
        Base.metadata.create_all(bind=engine)
        upgrade_db(engine)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
