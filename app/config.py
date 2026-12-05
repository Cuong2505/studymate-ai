import os

from app.database import BASE_DIR

ENV_FILE = BASE_DIR / ".env"


def load_env(path=ENV_FILE) -> None:
    """Đọc file .env (dạng TEN=gia_tri) vào biến môi trường.

    Biến đã có sẵn trong môi trường thì giữ nguyên, không ghi đè.
    """
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


class ApiKeyError(Exception):
    """Thiếu khóa API."""


def get_gemini_client():
    """Tạo kết nối tới Gemini bằng GEMINI_API_KEY trong .env."""
    load_env()
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ApiKeyError("Chưa có GEMINI_API_KEY. Hãy thêm khóa vào file .env (hoặc ô Secrets trên Streamlit Cloud).")
    from google import genai

    return genai.Client(api_key=api_key)
