"""Đánh giá RAG và sinh quiz trên bộ dữ liệu nhỏ, gọi Gemini thật.

Chạy: python -m evaluation.run_eval
Dùng database và FAISS riêng trong storage/eval_tmp, không đụng dữ liệu thật.
Kết quả ghi vào evaluation/results.md.
"""

import json
import os
import shutil
import time
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import document_service
from app.database import BASE_DIR, Base
from app.embedding_service import DEFAULT_MODEL as EMBED_MODEL
from app.embedding_service import index_document, search
from app.models import Topic
from app.quiz_service import QuizError, generate_quiz
from app.rag_service import DEFAULT_CHAT_MODEL, RagError, answer_question
from evaluation.report import keep_block

EVAL_DIR = BASE_DIR / "evaluation"
WORK_DIR = BASE_DIR / "storage" / "eval_tmp"
PAUSE_SECONDS = 4  # nghỉ giữa các lần gọi API để tránh vượt giới hạn gói miễn phí
TOP_K = 3
API_RETRIES = 3  # thử lại khi Gemini quá tải (lỗi 503)
RETRY_PAUSE_SECONDS = 20


def pct(part: int, whole: int) -> str:
    return f"{part}/{whole} ({100 * part / whole:.0f}%)" if whole else "0/0"


def with_retry(fn, error_types, label: str):
    """Gọi fn; nếu lỗi do API (không phải lỗi logic) thì chờ rồi thử lại. Trả về (kết quả, lỗi API)."""
    for attempt in range(1, API_RETRIES + 1):
        try:
            return fn(), None
        except error_types as exc:
            if "Gọi Gemini" not in str(exc):
                raise
            print(f"  Lỗi API ({label}) lần {attempt}: {str(exc)[:80]}")
            if attempt == API_RETRIES:
                return None, f"{label}: {str(exc)[:120]}"
            time.sleep(RETRY_PAUSE_SECONDS)


def cell(text: str) -> str:
    return text.replace("|", "/").replace("\n", " ")


def main() -> None:
    data = json.loads((EVAL_DIR / "dataset.json").read_text(encoding="utf-8"))
    shutil.rmtree(WORK_DIR, ignore_errors=True)
    WORK_DIR.mkdir(parents=True)
    index_path = WORK_DIR / "chunks.faiss"
    document_service.UPLOAD_DIR = WORK_DIR / "uploads"
    engine = create_engine(f"sqlite:///{WORK_DIR / 'eval.db'}")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    docs = {}
    for rel in data["documents"]:
        pdf = BASE_DIR / rel
        doc = document_service.process_pdf(db, pdf.name, pdf.read_bytes())
        index_document(db, doc.id, path=index_path)
        docs[pdf.name] = doc
        print(f"Đã nạp {pdf.name}: {doc.page_count} trang, {doc.chunk_count} đoạn")
    total_chunks = sum(d.chunk_count for d in docs.values())

    api_errors = []
    # ---------- 1. Tìm kiếm + 2. Trả lời ----------
    stats = defaultdict(lambda: defaultdict(int))  # stats[tên tài liệu][chỉ số]
    qa_rows = []
    for item in data["answerable"]:
        target = (item["doc"], item["page"])
        s = stats[item["doc"]]
        results = search(db, item["question"], k=TOP_K, path=index_path)
        found_at = [(c.document.filename, c.page_number) for c, _ in results]
        time.sleep(PAUSE_SECONDS)
        ans, err = with_retry(lambda: answer_question(db, item["question"], index_path=index_path), RagError,
                              item["question"])
        if err:
            api_errors.append(err)
            continue
        s["total"] += 1
        s["hit1"] += found_at[:1] == [target]
        s["hit3"] += target in found_at
        text = ans.answer.lower()
        kw = ans.found and all(k in text for k in item["keywords"])
        cited = ans.found and target in [(src.filename, src.page_number) for src in ans.sources]
        s["found"] += ans.found
        s["keyword"] += kw
        s["cited"] += cited
        qa_rows.append(
            f"| {item['doc']} | {item['question']} | {item['page']} | "
            f"{', '.join(f'{d.split('.')[0]} tr.{p}' for d, p in found_at)} | {'✅' if kw else '❌'} | "
            f"{'✅' if cited else '❌'} | {cell(ans.answer)} |"
        )
        print(f"[QA] {item['question']} -> {'OK' if kw and cited else 'XEM LẠI'}")
        time.sleep(PAUSE_SECONDS)

    refused = refused_total = 0
    refuse_rows = []
    for question in data["unanswerable"]:
        ans, err = with_retry(lambda: answer_question(db, question, index_path=index_path), RagError, question)
        if err:
            api_errors.append(err)
            continue
        refused_total += 1
        refused += not ans.found
        refuse_rows.append(f"| {question} | {'✅ từ chối' if not ans.found else '❌ ' + cell(ans.answer[:200])} |")
        print(f"[Ngoài tài liệu] {question} -> {'từ chối' if not ans.found else 'CÓ TRẢ LỜI'}")
        time.sleep(PAUSE_SECONDS)

    # ---------- 3. Sinh quiz ----------
    n = data["quiz_questions_per_topic"]
    requested = saved_total = on_page = 0
    quiz_rows, rejected_all = [], []
    for spec in data["quiz_topics"]:
        topic = Topic(document_id=docs[spec["doc"]].id, name=spec["topic"])
        db.add(topic)
        db.commit()
        result, err = with_retry(
            lambda: generate_quiz(db, topic.id, n, data["quiz_difficulty"], index_path=index_path),
            QuizError,
            f"quiz {spec['topic']}",
        )
        time.sleep(PAUSE_SECONDS)
        if err:
            api_errors.append(err)
            continue
        saved, rejected = result
        requested += n
        rejected_all += [f"{spec['topic']}: {r}" for r in rejected]
        saved_total += len(saved)
        for q in saved:
            page = q.chunk.page_number if q.chunk else None
            ok = q.chunk is not None and q.chunk.document.filename == spec["doc"] and page in spec["pages"]
            on_page += ok
            quiz_rows.append(
                f"| {spec['topic']} | {cell(q.question_text)} | {cell(q.options[q.correct_index])} | {page} | "
                f"{'✅' if ok else '❌'} |"
            )
        print(f"[Quiz] {spec['topic']}: {len(saved)} câu hợp lệ, {len(rejected)} bị loại")

    # ---------- Ghi kết quả ----------
    total = {k: sum(s[k] for s in stats.values()) for k in ("total", "hit1", "hit3", "found", "keyword", "cited")}
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    chat_model = os.environ.get("GEMINI_CHAT_MODEL", DEFAULT_CHAT_MODEL)
    embed_model = os.environ.get("GEMINI_EMBEDDING_MODEL", EMBED_MODEL)
    doc_list = ", ".join(f"`{name}` ({d.page_count} trang, {d.chunk_count} đoạn)" for name, d in docs.items())
    per_doc = [
        f"| {name} | {pct(s['hit1'], s['total'])} | {pct(s['hit3'], s['total'])} | "
        f"{pct(s['keyword'], s['total'])} | {pct(s['cited'], s['total'])} |"
        for name, s in stats.items()
    ]
    lines = [
        "# Kết quả đánh giá",
        "",
        f"Chạy lúc {now}. Model trả lời: `{chat_model}`, model embedding: `{embed_model}`.",
        f"Tài liệu ({len(docs)} file, tổng {total_chunks} đoạn, cùng nằm trong một chỉ mục FAISS): {doc_list}.",
        "`python_co_ban.pdf` là tài liệu mẫu ban đầu; `sql_co_ban.pdf` và `mang_may_tinh.pdf` soạn với trợ giúp của AI"
        " cho bộ đánh giá, tác giả kiểm tra lại (nguồn HTML trong `evaluation/sources/`).",
        "Tạo lại file này bằng `python -m evaluation.run_eval`. Kết quả có thể khác nhau giữa các lần chạy vì LLM không cố định.",
        "",
        "## Tóm tắt",
        "",
        "| Chỉ số | Kết quả |",
        "|---|---|",
        f"| Tìm kiếm: đoạn đúng tài liệu và trang đứng đầu (hit@1) | {pct(total['hit1'], total['total'])} |",
        f"| Tìm kiếm: đoạn đúng tài liệu và trang trong top {TOP_K} (hit@{TOP_K}) | {pct(total['hit3'], total['total'])} |",
        f"| Câu hỏi có trong tài liệu: hệ thống có trả lời | {pct(total['found'], total['total'])} |",
        f"| Câu trả lời chứa đủ từ khóa mong đợi | {pct(total['keyword'], total['total'])} |",
        f"| Câu trả lời trích đúng tài liệu và trang | {pct(total['cited'], total['total'])} |",
        f"| Câu hỏi ngoài tài liệu: hệ thống từ chối | {pct(refused, refused_total)} |",
        f"| Quiz: câu hợp lệ / câu yêu cầu | {pct(saved_total, requested)} |",
        f"| Quiz: câu có nguồn đúng tài liệu và trang của chủ đề | {pct(on_page, saved_total)} |",
        "",
        "### Theo từng tài liệu",
        "",
        f"| Tài liệu | hit@1 | hit@{TOP_K} | Đủ từ khóa | Trích đúng trang |",
        "|---|---|---|---|---|",
        *per_doc,
        "",
        "## Cách đo",
        "",
        f"- **Tìm kiếm**: mỗi câu hỏi có một tài liệu và trang chứa đáp án. Cả 3 tài liệu nằm chung một chỉ mục, nên hệ thống phải chọn đúng tài liệu (một số từ trùng giữa các tài liệu, ví dụ \"khóa\" trong SQL và trong dictionary Python).",
        "- **Từ khóa**: câu trả lời (chữ thường) phải chứa mọi từ khóa trong `dataset.json`. Đây là phép đo thô, không chứng minh câu trả lời đúng hoàn toàn.",
        "- **Trích nguồn**: tài liệu và trang mong đợi phải nằm trong các nguồn câu trả lời trích dẫn.",
        "- **Ngoài tài liệu**: câu hỏi không có trong tài liệu, gồm cả câu gần chủ đề (ví dụ FULL OUTER JOIN, 3NF, cổng FTP khi tài liệu không nói tới). Hệ thống phải trả lời là không đủ thông tin.",
        "- **Quiz**: mỗi chủ đề ứng với một trang. Đếm câu qua được bước kiểm tra và câu có đoạn nguồn thuộc đúng tài liệu, đúng trang. Tính đúng đắn của đáp án quiz chưa được đo tự động, cần đọc bảng bên dưới.",
        f"- Câu bị lỗi API (Google quá tải) sau {API_RETRIES} lần thử không được tính vào tỷ lệ và được liệt kê ở cuối.",
        "",
        "Giới hạn: tài liệu vẫn ngắn (mỗi trang khoảng 1.000 ký tự) và câu hỏi soạn với trợ giúp của AI (tác giả kiểm tra lại), nên số liệu này chưa đại diện cho giáo trình dài hay câu hỏi tự do của người học.",
        "",
        "## Chi tiết hỏi đáp",
        "",
        "| Tài liệu | Câu hỏi | Trang đúng | Đoạn tìm được (top 3) | Từ khóa | Trích nguồn | Câu trả lời |",
        "|---|---|---|---|---|---|---|",
        *qa_rows,
        "",
        "## Câu hỏi ngoài tài liệu",
        "",
        "| Câu hỏi | Kết quả |",
        "|---|---|",
        *refuse_rows,
        "",
        "## Quiz đã sinh",
        "",
        "| Chủ đề | Câu hỏi | Đáp án đúng | Trang nguồn | Đúng tài liệu và trang |",
        "|---|---|---|---|---|",
        *quiz_rows,
        "",
        "Câu bị loại: " + ("; ".join(rejected_all) if rejected_all else "không có") + ".",
        "",
        "Lỗi API không đo được: " + ("; ".join(api_errors) if api_errors else "không có") + ".",
        "",
    ]
    results_md = EVAL_DIR / "results.md"
    old = results_md.read_text(encoding="utf-8") if results_md.exists() else ""
    results_md.write_text(keep_block(old, "\n".join(lines)), encoding="utf-8")  # giữ phần bộ Wikipedia
    db.close()
    engine.dispose()
    print("Đã ghi evaluation/results.md")


if __name__ == "__main__":
    main()
