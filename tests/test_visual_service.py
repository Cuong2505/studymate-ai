import io
import json
from types import SimpleNamespace

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter

from app import config, visual_service
from app.ocr_service import FALLBACK_MODEL
from app.visual_service import VisualError, find_visual_pages, gemini_read_visuals


def numbered_pdf(count: int) -> bytes:
    """PDF gồm các trang trống, trang n rộng 100 + n điểm để biết trang nào đã được gửi đi."""
    writer = PdfWriter()
    for n in range(1, count + 1):
        writer.add_blank_page(width=100 + n, height=100)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def image_pdf(*sizes: tuple[int, int]) -> bytes:
    """PDF mỗi trang là một ảnh có kích thước cho trước."""
    images = [Image.new("RGB", size, "white") for size in sizes]
    buffer = io.BytesIO()
    images[0].save(buffer, format="PDF", save_all=True, append_images=images[1:])
    return buffer.getvalue()


def test_page_with_large_image_is_detected():
    assert find_visual_pages(image_pdf((400, 300), (40, 40)), [(1, ""), (2, "")]) == [1]  # trang 2 chỉ có biểu tượng nhỏ


def test_page_with_lines_of_numbers_is_detected():
    table = "Năm GDP Dân số\n2019 262 96,5\n2020 271 97,6\n2021 366 98,5\n2022 409 99,5"
    prose = "Kinh tế tăng trưởng nhanh từ năm 1990 nhờ đổi mới.\nDòng này không có số."
    assert find_visual_pages(numbered_pdf(2), [(1, prose), (2, table)]) == [2]


class FakeClient:
    """Giả lập client Gemini: ghi lại các trang nhận được, trang gốc số chẵn thì 'có bảng'."""

    def __init__(self):
        self.sent, self.models_used, self.fail_times = [], [], 0
        self.models = SimpleNamespace(generate_content=self.generate)

    def generate(self, model, contents, config):
        part, prompt = contents
        self.models_used.append(model)
        if self.fail_times:
            self.fail_times -= 1
            raise RuntimeError("503 UNAVAILABLE")
        pages = [int(p.mediabox.width) - 100 for p in PdfReader(io.BytesIO(part.inline_data.data)).pages]
        self.sent.append(pages)
        items = [{"page": i, "text": f"bang trang {n}" if n % 2 == 0 else ""} for i, n in enumerate(pages, 1)]
        return SimpleNamespace(text=json.dumps({"pages": items}))


@pytest.fixture
def client(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(visual_service, "get_gemini_client", lambda: fake)
    monkeypatch.setattr(visual_service, "RETRY_PAUSE_SECONDS", 0)
    return fake


def test_reads_only_requested_pages_in_batches(client):
    progress = []
    result = gemini_read_visuals(numbered_pdf(9), [2, 4, 5, 7, 8], lambda done, total: progress.append((done, total)))
    assert client.sent == [[2, 4, 5], [7, 8]]  # mỗi lần tối đa 3 trang, chỉ gửi các trang được hỏi
    assert result == {2: "bang trang 2", 4: "bang trang 4", 8: "bang trang 8"}  # trang không có gì thì bỏ
    assert progress == [(3, 5), (5, 5)]


def test_retries_with_fallback_model(client, monkeypatch):
    monkeypatch.setenv("GEMINI_VISUAL_MODEL", "model-chinh")
    client.fail_times = 1
    assert gemini_read_visuals(numbered_pdf(2), [2]) == {2: "bang trang 2"}
    assert client.models_used == ["model-chinh", FALLBACK_MODEL]  # lần 2 đổi model


def test_gives_up_after_retries(client):
    client.fail_times = visual_service.API_RETRIES
    with pytest.raises(VisualError, match="trang 2–2"):
        gemini_read_visuals(numbered_pdf(2), [2])


def test_without_key(monkeypatch):
    monkeypatch.setattr(config, "load_env", lambda: None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(VisualError):
        gemini_read_visuals(numbered_pdf(1), [1])
