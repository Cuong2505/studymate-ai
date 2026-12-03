import json
from types import SimpleNamespace

import pytest

from app import config, ocr_service
from app.ocr_service import OcrError, gemini_ocr, parse_pages


class FakeClient:
    """Giả lập client Gemini: ghi lại các lần gọi, trả chữ cho đúng các trang được hỏi."""

    def __init__(self, fail_times=0):
        self.prompts, self.deleted, self.fail_times = [], [], fail_times
        self.files = SimpleNamespace(
            upload=lambda file, config: SimpleNamespace(name="files/abc", state=None),
            get=lambda name: SimpleNamespace(name=name, state=None),
            delete=lambda name: self.deleted.append(name),
        )
        self.models = SimpleNamespace(generate_content=self.generate)

    def generate(self, model, contents, config):
        uploaded, prompt = contents
        self.models_used = getattr(self, "models_used", []) + [model]
        assert uploaded.name == "files/abc"
        if self.fail_times:
            self.fail_times -= 1
            raise RuntimeError("503 UNAVAILABLE")
        self.prompts.append(prompt)
        pages = [int(p) for p in prompt.split("các trang: ")[1].split(".")[0].split(", ")]
        payload = {"pages": [{"page": p, "text": f"chu trang {p}"} for p in pages] + [{"page": 999, "text": "x"}]}
        return SimpleNamespace(text=json.dumps(payload))


@pytest.fixture
def client(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(ocr_service, "get_gemini_client", lambda: fake)
    monkeypatch.setattr(ocr_service, "RETRY_PAUSE_SECONDS", 0)
    return fake


def test_gemini_ocr_reads_in_batches_and_cleans_up(client):
    progress = []
    pages = list(range(1, 26))
    result = gemini_ocr(b"%PDF", pages, lambda done, total: progress.append((done, total)))

    assert len(client.prompts) == 3  # 10 + 10 + 5 trang
    assert result == {p: f"chu trang {p}" for p in pages}  # trang 999 không được hỏi nên bị bỏ
    assert progress == [(10, 25), (20, 25), (25, 25)]
    assert client.deleted == ["files/abc"]


def test_gemini_ocr_retries_with_fallback_model(client, monkeypatch):
    monkeypatch.setenv("GEMINI_OCR_MODEL", "model-chinh")
    client.fail_times = 1
    assert gemini_ocr(b"%PDF", [1], None) == {1: "chu trang 1"}
    assert client.models_used == ["model-chinh", ocr_service.FALLBACK_MODEL]  # lần 2 đổi model


def test_gemini_ocr_gives_up_after_retries(client):
    client.fail_times = ocr_service.API_RETRIES
    with pytest.raises(OcrError, match="trang 1–1"):
        gemini_ocr(b"%PDF", [1], None)
    assert client.deleted == ["files/abc"]  # vẫn xóa file trên Gemini


def test_gemini_ocr_without_key(monkeypatch):
    monkeypatch.setattr(config, "load_env", lambda: None)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(OcrError):
        gemini_ocr(b"%PDF", [1], None)


def test_parse_pages_handles_code_fence():
    raw = '```json\n{"pages": [{"page": 2, "text": " abc "}, {"page": "3", "text": "bo"}]}\n```'
    assert parse_pages(raw, [2, 3]) == {2: "abc"}
