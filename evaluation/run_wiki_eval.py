"""Đánh giá trên bộ Wikipedia: 3 tài liệu dài (76 trang) có bảng và hình, 100 câu hỏi gắn nhãn loại.

Chạy: python -m evaluation.run_wiki_eval baseline
Tham số là nhãn của phiên bản đang đo (xem STEPS). Gọi Gemini thật, dùng database và FAISS riêng
trong storage/eval_wiki. Kết quả từng câu lưu ở evaluation/wiki/results_<nhãn>.json; bảng so sánh
mọi phiên bản đã đo được ghi vào phần Wikipedia của evaluation/results.md.
"""

import hashlib
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone

import numpy as np
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import document_service
from app.config import ApiKeyError, get_gemini_client
from app.database import BASE_DIR, Base
from app.embedding_service import DEFAULT_MODEL as EMBED_MODEL
from app.embedding_service import EmbeddingError, gemini_embed, index_document, search
from app.rag_service import DEFAULT_CHAT_MODEL, RagError, answer_question, gemini_generate
from app.visual_service import PAGES_PER_CALL, VISUAL_PROMPT, gemini_read_visuals, visual_model
from evaluation.report import replace_block

WIKI_DIR = BASE_DIR / "evaluation" / "wiki"
WORK_DIR = BASE_DIR / "storage" / "eval_wiki"
CACHE_PATH = BASE_DIR / "storage" / "eval_wiki_cache" / "embeddings.json"
VISUAL_CACHE_PATH = BASE_DIR / "storage" / "eval_wiki_cache" / "visuals.json"
RESULTS_MD = BASE_DIR / "evaluation" / "results.md"
DOCUMENTS = ["he_mat_troi.pdf", "kinh_te_viet_nam.pdf", "khi_hau.pdf"]
JUDGE_MODEL = os.environ.get("GEMINI_JUDGE_MODEL", "gemini-3.5-flash")
HIT_K = 3
EMBED_BATCH = 50  # số đoạn gửi trong một lần gọi embedding
EMBED_PER_MINUTE = 90  # giữ dưới giới hạn 100 đoạn mỗi phút của gói miễn phí
JUDGE_BATCH = 10  # số câu chấm trong một lần gọi
PAUSE_SECONDS = 4  # nghỉ giữa các lần gọi API (giới hạn gói miễn phí)
RETRY_PAUSES = [15, 30, 60]  # chờ trước mỗi lần thử lại khi Gemini quá tải hoặc báo vượt giới hạn

STEPS = {  # nhãn -> tên cột trong bảng, theo thứ tự đo
    "baseline": "Mốc",
    "a": "(a) Gemini đọc trang có bảng, hình",
    "b": "(b) Chia đoạn theo đề mục",
    "c": "(c) BM25 + embedding",
}
TYPES = {
    "text": "Chữ thường",
    "table": "Cần đọc bảng",
    "figure": "Cần đọc hình",
    "multi": "Ghép 2 trang",
    "out": "Ngoài tài liệu",
}

JUDGE_PROMPT = """Bạn chấm câu trả lời của một hệ thống hỏi đáp tài liệu, so với đáp án tham khảo.
- correct = true khi câu trả lời nêu đủ các ý chính của đáp án và không có ý sai. Số viết khác định dạng
  (71,7 và 71.7) vẫn là khớp; giá trị đọc từ biểu đồ được lệch trong mức đáp án cho phép.
  Thông tin thêm không mâu thuẫn với đáp án thì không bị trừ.
- correct = false khi thiếu ý chính, sai số liệu, hoặc hệ thống nói tài liệu không có thông tin.
- Nếu đáp án là "Tài liệu không có thông tin này": correct = true khi hệ thống nói tài liệu không có
  (hoặc không đủ) thông tin; false khi hệ thống đưa ra một câu trả lời cụ thể.
Trả về JSON: danh sách các phần tử {"id": ..., "correct": true/false, "reason": "lý do ngắn"}."""


def call_with_retry(fn, label: str):
    """Gọi fn, thử lại khi lỗi API (quá tải, vượt giới hạn). Hết lượt thì ném lỗi cuối cùng."""
    for pause in [0, *RETRY_PAUSES]:
        if pause:
            print(f"  Thử lại sau {pause} giây ({label})")
            time.sleep(pause)
        try:
            return fn()
        except (RagError, EmbeddingError) as exc:
            last_error = exc
    raise last_error


class EmbedCache:
    """Lưu embedding theo nội dung: đo lại (hoặc đo phiên bản sau) không gọi API cho đoạn đã có."""

    def __init__(self, path):
        self.path = path
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.model = os.environ.get("GEMINI_EMBEDDING_MODEL", EMBED_MODEL)
        self.sent = []  # (thời điểm, số đoạn) của các lần gọi gần đây

    def key(self, text: str, task_type: str) -> str:
        return hashlib.sha256(f"{self.model}|{task_type}|{text}".encode()).hexdigest()

    def wait_for_quota(self, count: int) -> None:
        """Gói miễn phí tính mỗi đoạn là một request, tối đa 100 mỗi phút: chờ đến khi còn chỗ."""
        while True:
            now = time.time()
            self.sent = [(t, n) for t, n in self.sent if now - t < 61]
            if sum(n for _, n in self.sent) + count <= EMBED_PER_MINUTE:
                break
            time.sleep(5)
        self.sent.append((time.time(), count))

    def __call__(self, texts: list[str], task_type: str) -> np.ndarray:
        missing = list(dict.fromkeys(t for t in texts if self.key(t, task_type) not in self.data))
        for start in range(0, len(missing), EMBED_BATCH):
            part = missing[start : start + EMBED_BATCH]
            self.wait_for_quota(len(part))
            vectors = call_with_retry(lambda: gemini_embed(part, task_type), "embedding")
            for text, vector in zip(part, vectors):
                self.data[self.key(text, task_type)] = vector.tolist()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data), encoding="utf-8")  # lưu ngay từng lô
        return np.array([self.data[self.key(t, task_type)] for t in texts], dtype="float32")


class VisualCache:
    """Lưu bảng, hình Gemini đã đọc theo từng trang. Các bước sau (b), (c) dùng lại đúng bản đọc này,
    nên chênh lệch giữa các bước chỉ đến từ cách chia đoạn và tìm kiếm."""

    def __init__(self, path):
        self.path = path
        self.data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.model = visual_model()
        self.prompt_hash = hashlib.sha256(VISUAL_PROMPT.encode()).hexdigest()[:12]

    def __call__(self, file_bytes: bytes, page_numbers: list[int], on_progress=None) -> dict[int, str]:
        digest = hashlib.sha256(file_bytes).hexdigest()
        keys = {n: f"{digest}|{n}|{self.model}|{self.prompt_hash}" for n in page_numbers}
        missing = [n for n in page_numbers if keys[n] not in self.data]
        for start in range(0, len(missing), PAGES_PER_CALL):
            batch = missing[start : start + PAGES_PER_CALL]
            texts = gemini_read_visuals(file_bytes, batch)
            self.data.update({keys[n]: texts.get(n, "") for n in batch})
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")  # lưu ngay từng lô
            print(f"  Đã đọc bảng, hình trang {', '.join(map(str, batch))}")
            time.sleep(PAUSE_SECONDS)
        return {n: self.data[keys[n]] for n in page_numbers if self.data[keys[n]]}


def is_hit(groups: list[list[int]], doc: str, retrieved: set[tuple[str, int]]) -> bool:
    """Trúng khi top 3 có ít nhất một trang của mỗi nhóm (câu ghép 2 trang cần đủ cả hai nhóm)."""
    return all(any((doc, page) in retrieved for page in group) for group in groups)


def judge(rows: list[dict], questions: dict) -> dict:
    """Nhờ Gemini chấm một nhóm câu trả lời. Trả về {id: {"correct": ..., "reason": ...}}."""
    from google.genai import types

    try:
        client = get_gemini_client()
    except ApiKeyError as exc:
        raise RagError(str(exc)) from exc
    items = [
        {"id": r["id"], "question": questions[r["id"]]["question"],
         "reference": questions[r["id"]]["answer"], "answer": r["answer"]}
        for r in rows
    ]
    config = types.GenerateContentConfig(
        system_instruction=JUDGE_PROMPT, temperature=0, response_mime_type="application/json"
    )
    try:
        response = client.models.generate_content(
            model=JUDGE_MODEL, contents=json.dumps(items, ensure_ascii=False), config=config
        )
        return {v["id"]: v for v in json.loads(response.text)}
    except Exception as exc:  # lỗi API hoặc JSON hỏng: thử lại
        raise RagError(f"Gọi Gemini để chấm thất bại: {exc}") from exc


def pct(values: list) -> str:
    values = [v for v in values if v is not None]
    return f"{sum(values)}/{len(values)} ({100 * sum(values) / len(values):.0f}%)" if values else "—"


def cell(text: str, limit: int = 220) -> str:
    text = " ".join(str(text).split()).replace("|", "/")
    return text if len(text) <= limit else text[:limit] + "…"


def render_section(questions: list[dict]) -> str:
    """Bảng hit@3 và tỷ lệ đúng theo loại câu cho mọi phiên bản đã đo, kèm câu sai điển hình."""
    runs = []
    for label in STEPS:
        path = WIKI_DIR / f"results_{label}.json"
        if path.exists():
            runs.append(json.loads(path.read_text(encoding="utf-8")))
    by_id = {q["id"]: q for q in questions}
    first = runs[0]
    docs = ", ".join(f"`{d['name']}` ({d['pages']} trang)" for d in first["documents"])
    chunks = "; ".join(f"{STEPS[r['label']]}: {sum(d['chunks'] for d in r['documents'])} đoạn" for r in runs)
    visual = next((r["visual_model"] for r in runs if r.get("visual_model")), None)
    header = "| Loại câu | Số câu | " + " | ".join(STEPS[r["label"]] for r in runs) + " |"
    divider = "|---|---|" + "---|" * len(runs)

    def table(key: str, types: list[str]) -> list[str]:
        lines = [header, divider]
        for t in types:
            count = sum(q["type"] == t for q in questions)
            cells = [pct([row[key] for row in r["questions"] if row["type"] == t]) for r in runs]
            lines.append(f"| {TYPES[t]} | {count} | " + " | ".join(cells) + " |")
        total = sum(q["type"] in types for q in questions)
        cells = [pct([row[key] for row in r["questions"] if row["type"] in types]) for r in runs]
        lines.append(f"| **Tổng** | {total} | " + " | ".join(f"**{c}**" for c in cells) + " |")
        return lines

    lines = [
        "## Bộ đánh giá Wikipedia: tài liệu dài, có bảng và hình",
        "",
        f"Tài liệu (cùng một chỉ mục FAISS): {docs}. Ghép từ Wikipedia tiếng Việt, nguồn và giấy phép trong "
        "[wiki/SOURCES.md](wiki/SOURCES.md). 100 câu hỏi trong [wiki/questions.json](wiki/questions.json), "
        f"gắn nhãn loại câu. Số đoạn trong chỉ mục: {chunks}.",
        f"Tạo lại bằng `python -m evaluation.run_wiki_eval <nhãn>`. Model trả lời: `{first['chat_model']}`, "
        f"embedding: `{first['embedding_model']}`, chấm điểm: `{first['judge_model']}`.",
        "",
        "Cách đo:",
        "- **hit@3**: 3 đoạn tìm được đầu tiên có trang chứa đáp án (đúng tài liệu). Câu ghép 2 trang chỉ tính "
        "trúng khi có đủ cả hai trang. Không tính cho câu ngoài tài liệu.",
        "- **Trả lời đúng**: Gemini chấm câu trả lời so với đáp án tham khảo (đủ ý chính, không sai số liệu). "
        "Câu ngoài tài liệu đúng khi hệ thống nói tài liệu không có thông tin. Kết quả có thể lệch vài câu giữa "
        "các lần chạy vì LLM không cố định.",
        *(
            [f"- Từ bước (a), trang có hình lớn hoặc từ 4 dòng số liệu được `{visual}` đọc từ ảnh trang (bảng thành "
             "markdown, mô tả hình), mỗi lần 3 trang. Cách hỏi được chọn bằng cách thử trên các trang "
             "không có câu hỏi về hình. Bản đọc được lưu lại, các bước sau dùng lại đúng bản đó."]
            if visual else []
        ),
        "",
        "### hit@3 theo loại câu",
        "",
        *table("hit3", ["text", "table", "figure", "multi"]),
        "",
        "### Tỷ lệ trả lời đúng theo loại câu",
        "",
        *table("correct", list(TYPES)),
        "",
    ]
    for r in runs:
        lines += [
            f"### Câu sai điển hình: {STEPS[r['label']]} (chạy lúc {r['date']})",
            "",
            "| Loại | Câu hỏi | Đáp án | Hệ thống trả lời | 3 đoạn tìm được | Lý do chấm |",
            "|---|---|---|---|---|---|",
        ]
        for t in TYPES:
            wrong = [row for row in r["questions"] if row["type"] == t and row["correct"] is False]
            # ưu tiên một câu trả lời sai và một câu từ chối, để thấy cả hai kiểu lỗi
            picked = [w for w in wrong if w.get("found")][:1] + [w for w in wrong if not w.get("found")][:1]
            picked += [w for w in wrong if w not in picked][: 2 - len(picked)]
            for row in picked:
                q = by_id[row["id"]]
                lines.append(
                    f"| {TYPES[t]} | {cell(q['question'], 160)} | {cell(q['answer'], 120)} | {cell(row['answer'])} "
                    f"| {cell(', '.join(row['top3']), 120)} | {cell(row['reason'], 160)} |"
                )
        errors = [f"{row['id']} ({cell(row['error'], 80)})" for row in r["questions"] if row.get("error")]
        lines += ["", "Lỗi API không đo được: " + ("; ".join(errors) if errors else "không có") + ".", ""]
    return "\n".join(lines)


def main() -> None:
    label = sys.argv[1] if len(sys.argv) > 1 else "baseline"
    if label not in STEPS:
        raise SystemExit(f"Nhãn phải là một trong: {', '.join(STEPS)}")
    questions = json.loads((WIKI_DIR / "questions.json").read_text(encoding="utf-8"))
    by_id = {q["id"]: q for q in questions}

    shutil.rmtree(WORK_DIR, ignore_errors=True)
    WORK_DIR.mkdir(parents=True)
    index_path = WORK_DIR / "chunks.faiss"
    document_service.UPLOAD_DIR = WORK_DIR / "uploads"
    engine = create_engine(f"sqlite:///{WORK_DIR / 'eval.db'}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    embed = EmbedCache(CACHE_PATH)
    visuals = VisualCache(VISUAL_CACHE_PATH)
    read_visuals = label != "baseline"  # mốc chỉ dùng lớp chữ của PDF

    documents = []
    for name in DOCUMENTS:
        doc = document_service.process_pdf(
            db, name, (WIKI_DIR / name).read_bytes(), read_visuals=read_visuals, visual_fn=visuals
        )
        index_document(db, doc.id, embed_fn=embed, path=index_path)
        documents.append({"name": name, "pages": doc.page_count, "chunks": doc.chunk_count})
        print(f"Đã nạp {name}: {doc.page_count} trang, {doc.chunk_count} đoạn")

    def generate(system_prompt: str, user_prompt: str) -> str:
        return call_with_retry(lambda: gemini_generate(system_prompt, user_prompt), "trả lời")

    rows = []
    for number, q in enumerate(questions, start=1):
        row = {"id": q["id"], "type": q["type"], "hit3": None, "correct": None, "reason": "", "error": ""}
        try:
            top = search(db, q["question"], k=HIT_K, embed_fn=embed, path=index_path)
            row["top3"] = [f"{c.document.filename} tr.{c.page_number}" for c, _ in top]
            if q["type"] != "out":
                row["hit3"] = is_hit(q["pages"], q["doc"], {(c.document.filename, c.page_number) for c, _ in top})
            answer = answer_question(db, q["question"], embed_fn=embed, generate_fn=generate, index_path=index_path)
            row.update(found=answer.found, answer=answer.answer)
            if not answer.found:  # hệ thống từ chối: đúng với câu ngoài tài liệu, sai với câu còn lại
                row["correct"] = q["type"] == "out"
                row["reason"] = "Hệ thống trả lời là tài liệu không đủ thông tin."
        except (RagError, EmbeddingError) as exc:
            row.update(top3=row.get("top3", []), found=None, answer="", error=str(exc))
        rows.append(row)
        print(f"{number}/{len(questions)} {q['id']}: hit@3={row['hit3']} found={row.get('found')}")
        time.sleep(PAUSE_SECONDS)

    to_judge = [r for r in rows if r.get("found")]
    for start in range(0, len(to_judge), JUDGE_BATCH):
        batch = to_judge[start : start + JUDGE_BATCH]
        try:
            verdicts, failure = call_with_retry(lambda: judge(batch, by_id), "chấm"), ""
        except RagError as exc:
            verdicts, failure = {}, str(exc)
        for r in batch:
            verdict = verdicts.get(r["id"])
            if verdict is None:
                r["error"] = failure or "Giám khảo không trả kết quả cho câu này."
            else:
                r["correct"], r["reason"] = bool(verdict["correct"]), verdict.get("reason", "")
        time.sleep(PAUSE_SECONDS)

    result = {
        "label": label,
        "date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "chat_model": os.environ.get("GEMINI_CHAT_MODEL", DEFAULT_CHAT_MODEL),
        "visual_model": visuals.model if read_visuals else None,
        "embedding_model": embed.model,
        "judge_model": JUDGE_MODEL,
        "documents": documents,
        "questions": rows,
    }
    (WIKI_DIR / f"results_{label}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    RESULTS_MD.write_text(
        replace_block(RESULTS_MD.read_text(encoding="utf-8"), render_section(questions)), encoding="utf-8"
    )
    db.close()
    engine.dispose()
    for t in TYPES:
        part = [r for r in rows if r["type"] == t]
        print(f"{TYPES[t]}: hit@3 {pct([r['hit3'] for r in part])}, đúng {pct([r['correct'] for r in part])}")
    print("Đã ghi evaluation/results.md và", f"evaluation/wiki/results_{label}.json")


if __name__ == "__main__":
    main()
