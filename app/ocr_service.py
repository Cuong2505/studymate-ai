"""OCR cho PDF scan bằng Gemini: tải file lên Gemini, nhờ đọc chữ theo từng lô trang."""

import io
import json
import os
import re
import time
from typing import Callable

from app.config import ApiKeyError, get_gemini_client
from app.rag_service import DEFAULT_CHAT_MODEL

PAGES_PER_CALL = 10
API_RETRIES = 4  # thử lại khi Gemini quá tải (503) hoặc trả JSON hỏng
RETRY_PAUSE_SECONDS = 10  # chờ tăng dần: 10s, 20s, 40s
FALLBACK_MODEL = "gemini-3.5-flash"  # dùng xen kẽ khi model chính quá tải

OCR_PROMPT = """Đây là một file PDF scan. Hãy chép lại NGUYÊN VĂN toàn bộ chữ trên các trang: {pages}.
Số trang tính theo thứ tự trang trong file, trang đầu tiên là 1.
- Giữ đúng chữ, dấu tiếng Việt và thứ tự đọc. Không tóm tắt, không dịch, không thêm nội dung.
- Bỏ qua số trang in ở đầu/cuối trang và các chi tiết trang trí.
- Trang không có chữ thì để text rỗng.
Trả về JSON đúng dạng: {{"pages": [{{"page": 1, "text": "..."}}]}}"""

# Hàm OCR nhận (bytes của PDF, danh sách số trang cần đọc, hàm báo tiến độ) và trả về {số trang: chữ}.
OcrFn = Callable[[bytes, list[int], Callable[[int, int], None] | None], dict[int, str]]


class OcrError(Exception):
    """Lỗi có thể hiển thị thẳng cho người dùng."""


def parse_pages(raw: str, wanted: list[int]) -> dict[int, str]:
    """Đọc JSON Gemini trả về, chỉ giữ các trang được yêu cầu."""
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    data = json.loads(raw)
    result = {}
    for item in data.get("pages", []):
        page, text = item.get("page"), item.get("text")
        if isinstance(page, int) and page in wanted and isinstance(text, str):
            result[page] = text.strip()
    return result


def gemini_ocr(
    file_bytes: bytes, page_numbers: list[int], on_progress: Callable[[int, int], None] | None = None
) -> dict[int, str]:
    from google.genai import types

    try:
        client = get_gemini_client()
    except ApiKeyError as exc:
        raise OcrError(str(exc)) from exc
    model = os.environ.get("GEMINI_OCR_MODEL", os.environ.get("GEMINI_CHAT_MODEL", DEFAULT_CHAT_MODEL))
    models = [model] if model == FALLBACK_MODEL else [model, FALLBACK_MODEL]
    config = types.GenerateContentConfig(temperature=0, response_mime_type="application/json")

    try:
        uploaded = client.files.upload(
            file=io.BytesIO(file_bytes), config=types.UploadFileConfig(mime_type="application/pdf")
        )
        while uploaded.state is not None and uploaded.state.name == "PROCESSING":
            time.sleep(2)
            uploaded = client.files.get(name=uploaded.name)
    except Exception as exc:
        raise OcrError(f"Không tải được file lên Gemini để đọc chữ: {exc}") from exc

    texts: dict[int, str] = {}
    try:
        for start in range(0, len(page_numbers), PAGES_PER_CALL):
            batch = page_numbers[start : start + PAGES_PER_CALL]
            prompt = OCR_PROMPT.format(pages=", ".join(map(str, batch)))
            for attempt in range(API_RETRIES):
                try:
                    response = client.models.generate_content(
                        model=models[attempt % len(models)], contents=[uploaded, prompt], config=config
                    )
                    texts.update(parse_pages(response.text or "", batch))
                    break
                except Exception as exc:
                    if attempt == API_RETRIES - 1:
                        raise OcrError(
                            f"Gemini không đọc được trang {batch[0]}–{batch[-1]} sau {API_RETRIES} lần thử "
                            f"(Google có thể đang quá tải, hãy thử lại sau): {exc}"
                        ) from exc
                    time.sleep(RETRY_PAUSE_SECONDS * 2**attempt)
            if on_progress:
                on_progress(min(start + PAGES_PER_CALL, len(page_numbers)), len(page_numbers))
    finally:
        try:
            client.files.delete(name=uploaded.name)  # không để file nằm lại trên Gemini
        except Exception:
            pass
    return texts
