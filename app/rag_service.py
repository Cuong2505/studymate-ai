"""Giai đoạn 3: hỏi đáp dựa trên tài liệu (RAG) và ghi rõ nguồn.

Các bước: câu hỏi -> tìm chunk liên quan (FAISS) -> đưa chunk cho LLM -> câu trả lời kèm nguồn.
"""

import os
import re
from dataclasses import dataclass, field
from typing import Callable

from sqlalchemy.orm import Session

from app.config import ApiKeyError, get_gemini_client
from app.embedding_service import EmbedFn, gemini_embed, search
from app.models import DocumentChunk

DEFAULT_CHAT_MODEL = "gemini-3.5-flash-lite"
TOP_K = 5  # số chunk đưa cho LLM
NOT_FOUND_MARKER = "KHONG_DU_THONG_TIN"
NOT_FOUND_MESSAGE = "Tài liệu đã tải không có đủ thông tin để trả lời câu hỏi này."

SYSTEM_PROMPT = f"""Bạn là trợ lý học tập. Chỉ trả lời dựa trên các đoạn tài liệu được cung cấp.
Quy tắc:
- Không dùng kiến thức bên ngoài tài liệu, không đoán.
- Sau mỗi ý, ghi số đoạn làm nguồn trong ngoặc vuông, ví dụ [1] hoặc [2][3].
- Nếu các đoạn không đủ thông tin để trả lời, chỉ viết đúng một dòng: {NOT_FOUND_MARKER}
- Trả lời ngắn gọn, rõ ràng, bằng ngôn ngữ của câu hỏi."""

# Hàm sinh câu trả lời nhận (system prompt, nội dung) và trả về chữ.
GenerateFn = Callable[[str, str], str]


class RagError(Exception):
    """Lỗi có thể hiển thị thẳng cho người dùng."""


@dataclass
class Source:
    number: int  # số thứ tự đoạn trong ngữ cảnh, khớp với [n] trong câu trả lời
    filename: str
    page_number: int
    content: str
    score: float


@dataclass
class RagAnswer:
    answer: str
    found: bool  # False khi tài liệu không đủ thông tin
    sources: list[Source] = field(default_factory=list)


def gemini_generate(system_prompt: str, user_prompt: str, json_output: bool = False) -> str:
    """Gọi Gemini. json_output=True bắt Gemini trả về JSON (dùng khi sinh quiz)."""
    from google.genai import types

    try:
        client = get_gemini_client()
    except ApiKeyError as exc:
        raise RagError(str(exc)) from exc
    model = os.environ.get("GEMINI_CHAT_MODEL", DEFAULT_CHAT_MODEL)
    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=0.2,
        response_mime_type="application/json" if json_output else None,
    )
    try:
        response = client.models.generate_content(model=model, contents=user_prompt, config=config)
    except Exception as exc:
        raise RagError(f"Gọi Gemini để trả lời thất bại: {exc}") from exc
    return response.text or ""


def build_prompt(question: str, chunks: list[DocumentChunk]) -> str:
    parts = []
    for number, chunk in enumerate(chunks, start=1):
        parts.append(f"[{number}] ({chunk.document.filename}, trang {chunk.page_number})\n{chunk.content}")
    context = "\n\n".join(parts)
    return f"Các đoạn tài liệu:\n\n{context}\n\nCâu hỏi: {question}"


def cited_numbers(answer: str, max_number: int) -> list[int]:
    """Lấy các số [n] mà LLM đã trích, bỏ số không tồn tại, giữ thứ tự xuất hiện."""
    numbers = []
    for match in re.findall(r"\[(\d+)\]", answer):
        n = int(match)
        if 1 <= n <= max_number and n not in numbers:
            numbers.append(n)
    return numbers


def answer_question(
    db: Session,
    question: str,
    k: int = TOP_K,
    embed_fn: EmbedFn = gemini_embed,
    generate_fn: GenerateFn = gemini_generate,
    index_path=None,
) -> RagAnswer:
    question = question.strip()
    if not question:
        raise RagError("Hãy nhập câu hỏi.")

    results = search(db, question, k=k, embed_fn=embed_fn, path=index_path)
    if not results:
        return RagAnswer(answer=NOT_FOUND_MESSAGE, found=False)

    chunks = [chunk for chunk, _ in results]
    answer = generate_fn(SYSTEM_PROMPT, build_prompt(question, chunks)).strip()
    if not answer or NOT_FOUND_MARKER in answer:
        return RagAnswer(answer=NOT_FOUND_MESSAGE, found=False)

    numbers = cited_numbers(answer, len(chunks))
    sources = [
        Source(
            number=n,
            filename=chunks[n - 1].document.filename,
            page_number=chunks[n - 1].page_number,
            content=chunks[n - 1].content,
            score=results[n - 1][1],
        )
        for n in numbers
    ]
    return RagAnswer(answer=answer, found=True, sources=sources)
