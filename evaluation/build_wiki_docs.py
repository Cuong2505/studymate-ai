"""Tạo 3 tài liệu PDF cho bộ đánh giá Wikipedia (evaluation/wiki/).

Mỗi bài Wikipedia tiếng Việt được tải dưới dạng PDF qua API của Wikipedia, chỉ giữ phần nội dung
(bỏ chú thích và tài liệu tham khảo ở cuối), rồi các bài cùng chủ đề được ghép thành một file.
Chạy: python -m evaluation.build_wiki_docs

Bài viết trên Wikipedia thay đổi theo thời gian nên chạy lại có thể ra PDF khác; bộ câu hỏi
(evaluation/wiki/questions.json) được viết cho các file đã lưu trong repo.
"""

import time
import urllib.parse
import urllib.request
from io import BytesIO

from pypdf import PdfReader, PdfWriter

from app.database import BASE_DIR

OUT_DIR = BASE_DIR / "evaluation" / "wiki"
CACHE_DIR = BASE_DIR / "storage" / "wiki_cache"  # PDF gốc tải về, không đưa lên git
PDF_API = "https://vi.wikipedia.org/api/rest_v1/page/pdf/"
USER_AGENT = "wiki-pdf-fetch/0.1 (education research script; low request rate)"

# Tên file -> các bài ghép lại: (tiêu đề bài, trang đầu, trang cuối của phần nội dung, đếm từ 1).
DOCUMENTS = {
    "he_mat_troi.pdf": ("Hệ Mặt Trời và Sao Mộc", [("Hệ Mặt Trời", 1, 13), ("Sao Mộc", 1, 18)]),
    "kinh_te_viet_nam.pdf": ("Kinh tế Việt Nam", [("Kinh tế Việt Nam", 1, 20)]),
    "khi_hau.pdf": ("Biến đổi khí hậu và khí hậu Việt Nam", [("Biến đổi khí hậu", 1, 20), ("Khí hậu Việt Nam", 1, 5)]),
}


def fetch_pdf(title: str) -> bytes:
    """Tải PDF của bài (dùng bản đã tải trong CACHE_DIR nếu có)."""
    cached = CACHE_DIR / f"{title.replace(' ', '_')}.pdf"
    if cached.exists():
        return cached.read_bytes()
    request = urllib.request.Request(PDF_API + urllib.parse.quote(title.replace(" ", "_")),
                                     headers={"User-Agent": USER_AGENT})
    data = urllib.request.urlopen(request, timeout=120).read()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(data)
    time.sleep(3)  # Wikipedia giới hạn số lần gọi
    return data


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for filename, (doc_title, articles) in DOCUMENTS.items():
        writer = PdfWriter()
        for title, first, last in articles:
            reader = PdfReader(BytesIO(fetch_pdf(title)))
            for page in reader.pages[first - 1 : last]:
                writer.add_page(page)
        writer.add_metadata({"/Title": doc_title, "/Subject": "Ghép từ Wikipedia tiếng Việt, CC BY-SA 4.0"})
        writer.compress_identical_objects(remove_duplicates=True, remove_unreferenced=True)
        with open(OUT_DIR / filename, "wb") as f:
            writer.write(f)
        size = (OUT_DIR / filename).stat().st_size // 1024
        print(f"{filename}: {len(writer.pages)} trang, {size} KB")


if __name__ == "__main__":
    main()
