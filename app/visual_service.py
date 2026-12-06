"""Đọc bảng và hình trong PDF bằng Gemini.

Lớp chữ của PDF làm rối cấu trúc bảng và không chứa nội dung biểu đồ, ảnh. Với các trang có bảng
hoặc hình, gửi riêng các trang đó (dạng PDF, Gemini nhìn trang như ảnh) cho Gemini, nhờ chuyển bảng
thành markdown và mô tả hình. Kết quả được thêm vào tài liệu thành đoạn riêng, cùng số trang.
"""

import io
import os
import time
from typing import Callable

from pypdf import PdfReader, PdfWriter

from app.config import ApiKeyError, get_gemini_client
from app.ocr_service import FALLBACK_MODEL, parse_pages
from app.rag_service import DEFAULT_CHAT_MODEL

PAGES_PER_CALL = 3
API_RETRIES = 4  # thử lại khi Gemini quá tải hoặc trả JSON hỏng
RETRY_PAUSE_SECONDS = 10  # chờ tăng dần: 10s, 20s, 40s
MIN_FIGURE_PIXELS = 100  # ảnh nhỏ hơn (biểu tượng, lá cờ) không tính là hình
MIN_TABLE_LINES = 4  # trang có từ chừng này dòng "nhiều số" trở lên được coi là có bảng

VISUAL_PROMPT = """File PDF này có {count} trang. Với mỗi trang, chỉ chép lại nội dung của BẢNG và HÌNH
(biểu đồ, sơ đồ, bản đồ, ảnh); bỏ qua các đoạn văn thường.
- Bảng (kể cả hộp thông tin): ghi tên bảng nếu có, rồi chuyển thành bảng markdown, giữ đúng mọi số liệu,
  tên hàng và tên cột.
- Mỗi hình: dòng đầu "Hình: <chú thích dưới hình>". Sau đó chép mọi chữ và số in trên hình (tiêu đề, nhãn,
  chú giải, nguồn, thanh tỷ lệ), rồi mô tả:
  - Biểu đồ: loại, trục và đơn vị, màu nào ứng với gì; liệt kê từng cột, điểm hoặc phần với nhãn và giá trị
    (số in trên hình, không có thì ước lượng theo vạch chia của trục và ghi "khoảng"); giá trị cao nhất,
    thấp nhất kèm nhãn; xu hướng chính.
  - Sơ đồ, bản đồ, ảnh: các thành phần, màu sắc, vị trí và điều hình muốn thể hiện.
- Chỉ ghi điều nhìn thấy trên trang, không thêm kiến thức bên ngoài. Viết bằng ngôn ngữ của tài liệu.
- Trang không có bảng hay hình thì để text rỗng.
Số trang tính theo thứ tự trong file này, trang đầu là 1.
Trả về JSON đúng dạng: {{"pages": [{{"page": 1, "text": "..."}}]}}"""

# Hàm đọc bảng, hình nhận (bytes của PDF, danh sách số trang, hàm báo tiến độ) và trả về {số trang: nội dung}.
VisualFn = Callable[[bytes, list[int], Callable[[int, int], None] | None], dict[int, str]]


class VisualError(Exception):
    """Lỗi có thể hiển thị thẳng cho người dùng."""


def is_data_line(line: str) -> bool:
    """Dòng có ít nhất một nửa số từ chứa chữ số, thường là một hàng của bảng."""
    words = line.split()
    with_digits = sum(any(ch.isdigit() for ch in word) for word in words)
    return with_digits > 0 and 2 * with_digits >= len(words)


def has_figure(page) -> bool:
    try:
        images = list(page.images)
    except Exception:  # PDF lạ pypdf không đọc được ảnh: coi như không có hình
        return False
    for image in images:
        try:
            if min(image.image.size) >= MIN_FIGURE_PIXELS:
                return True
        except Exception:
            continue
    return False


def find_visual_pages(file_bytes: bytes, pages: list[tuple[int, str]]) -> list[int]:
    """Số trang có hình (ảnh đủ lớn) hoặc có bảng (nhiều dòng toàn số). pages: (số trang, chữ)."""
    reader = PdfReader(io.BytesIO(file_bytes))
    found = []
    for number, text in pages:
        table_lines = sum(is_data_line(line) for line in text.splitlines())
        if table_lines >= MIN_TABLE_LINES or has_figure(reader.pages[number - 1]):
            found.append(number)
    return found


def page_subset(file_bytes: bytes, page_numbers: list[int]) -> bytes:
    """Tạo file PDF chỉ gồm các trang cần đọc, để không gửi cả tài liệu mỗi lần gọi."""
    reader = PdfReader(io.BytesIO(file_bytes))
    writer = PdfWriter()
    for number in page_numbers:
        writer.add_page(reader.pages[number - 1])
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def visual_model() -> str:
    return os.environ.get("GEMINI_VISUAL_MODEL", os.environ.get("GEMINI_CHAT_MODEL", DEFAULT_CHAT_MODEL))


def visual_config(model: str):
    from google.genai import types

    return types.GenerateContentConfig(
        temperature=0,
        response_mime_type="application/json",
        media_resolution=types.MediaResolution.MEDIA_RESOLUTION_HIGH,  # ảnh trang rõ hơn để đọc chữ nhỏ trên hình
        # suy nghĩ kỹ hơn giúp đọc số liệu trên biểu đồ; mức này chỉ có từ Gemini 3
        thinking_config=types.ThinkingConfig(thinking_level="HIGH") if model.startswith("gemini-3") else None,
    )


def gemini_read_visuals(
    file_bytes: bytes, page_numbers: list[int], on_progress: Callable[[int, int], None] | None = None
) -> dict[int, str]:
    from google.genai import types

    try:
        client = get_gemini_client()
    except ApiKeyError as exc:
        raise VisualError(str(exc)) from exc
    model = visual_model()
    models = [model] if model == FALLBACK_MODEL else [model, FALLBACK_MODEL]

    texts: dict[int, str] = {}
    for start in range(0, len(page_numbers), PAGES_PER_CALL):
        batch = page_numbers[start : start + PAGES_PER_CALL]
        part = types.Part.from_bytes(data=page_subset(file_bytes, batch), mime_type="application/pdf")
        prompt = VISUAL_PROMPT.format(count=len(batch))
        for attempt in range(API_RETRIES):
            try:
                current = models[attempt % len(models)]
                response = client.models.generate_content(
                    model=current, contents=[part, prompt], config=visual_config(current)
                )
                found = parse_pages(response.text or "", list(range(1, len(batch) + 1)))
                break
            except Exception as exc:
                if attempt == API_RETRIES - 1:
                    raise VisualError(
                        f"Gemini không đọc được bảng, hình ở trang {batch[0]}–{batch[-1]} sau {API_RETRIES} lần "
                        f"thử (Google có thể đang quá tải, hãy thử lại sau): {exc}"
                    ) from exc
                time.sleep(RETRY_PAUSE_SECONDS * 2**attempt)
        # số trang trong file nhỏ (1, 2, ...) -> số trang trong tài liệu gốc
        texts.update({batch[i - 1]: text for i, text in found.items() if text})
        if on_progress:
            on_progress(min(start + PAGES_PER_CALL, len(page_numbers)), len(page_numbers))
    return texts
