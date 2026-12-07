# StudyMate AI

[![Tests](https://github.com/Cuong2505/studymate-ai/actions/workflows/tests.yml/badge.svg)](https://github.com/Cuong2505/studymate-ai/actions/workflows/tests.yml)
[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://studymate-ai-demo.streamlit.app)

[English](README.md) | **Tiếng Việt**

Hệ thống học tập cá nhân hóa: tải tài liệu PDF, hỏi đáp có trích nguồn, sinh quiz trắc nghiệm, chấm điểm, theo dõi tiến độ theo chủ đề và gợi ý ôn tập.

**Dùng thử:** [studymate-ai-demo.streamlit.app](https://studymate-ai-demo.streamlit.app), chạy ở chế độ demo (8 tài liệu mẫu kèm lịch sử làm bài mẫu, mỗi phiên hỏi 10 câu và tạo quiz 2 lần). Nếu lâu không có người mở, app cần một lúc để khởi động lại.

**Kết quả:** trên 100 câu hỏi từ 3 tài liệu Wikipedia dài (76 trang), cho Gemini đọc bảng và hình nâng số câu trả lời đúng từ 79/100 lên 89/100, riêng câu chỉ có đáp án trong biểu đồ hoặc hình từ 0/15 lên 8/15 ([chi tiết](#kiểm-thử-và-đánh-giá)).

![Demo: hỏi về một bảng trong tài liệu, mở nguồn trích dẫn, làm quiz, xem phân tích học tập](screenshots/demo.gif)

*Quay trên một bản sao chạy trên máy ở chế độ đầy đủ, Gemini trả lời thật. Bản dùng thử online bắt đầu từ cùng dữ liệu này, ở chế độ demo.*

> *GIF và ảnh chụp dùng dữ liệu minh họa: tài liệu gồm các PDF mẫu của dự án và 3 tài liệu Wikipedia của bộ đánh giá; câu hỏi quiz do Gemini sinh và được hệ thống chấm thật, còn câu trả lời do script chọn để tạo lịch sử học mẫu.*

![Tổng quan](screenshots/tong-quan.png)

| Hỏi đáp có trích nguồn | Quiz: chấm điểm và giải thích |
|---|---|
| ![Hỏi đáp](screenshots/hoi-dap.png) | ![Quiz](screenshots/quiz.png) |

| Tài liệu | Phân tích học tập |
|---|---|
| ![Tài liệu](screenshots/tai-lieu.png) | ![Phân tích học tập](screenshots/phan-tich-hoc-tap.png) |

## Vấn đề

Người học thường có nhiều tài liệu nhưng khó biết mình đã hiểu phần nào. Chatbot thông thường trả lời bằng kiến thức chung, có thể bịa và không chỉ ra nguồn. StudyMate AI chỉ dùng chính tài liệu của người học: trả lời kèm trang nguồn, tạo câu hỏi kiểm tra từ tài liệu, rồi dùng kết quả làm bài để chỉ ra chủ đề cần ôn.

## Chức năng

Ứng dụng Streamlit có 5 trang, mở từ thanh bên:

| Trang | Chức năng |
|---|---|
| Tổng quan | Chỉ số liệu thật: số tài liệu, chủ đề đã luyện, số lần làm quiz, tỷ lệ đúng chung, và biểu đồ điểm quiz theo thời gian. |
| Tài liệu | Tải PDF (kiểm tra đuôi file, dung lượng ≤ 50 MB, file PDF thật, chưa tải trùng). Trích chữ từng trang, chia đoạn có phần gối đầu, tạo embedding. Liệt kê tài liệu kèm số trang và số đoạn, xem lại từng đoạn, xóa tài liệu (kèm chủ đề, câu hỏi, lịch sử liên quan). Nút **Dùng 3 tài liệu mẫu** (Python, SQL, Mạng máy tính) để thử ngay. |
| Hỏi đáp | Trò chuyện về tài liệu; mỗi câu hỏi được trả lời độc lập, không dựa vào các câu trước. Câu trả lời ghi nguồn dạng `[n]` kèm tên file và số trang, bấm vào từng nguồn để xem đoạn gốc. Câu hỏi gợi ý lấy từ các bộ đánh giá (với tài liệu Wikipedia là câu hỏi về bảng số liệu). Nếu tài liệu không có thông tin, hệ thống nói rõ thay vì đoán. |
| Quiz | AI gợi ý chủ đề cho tài liệu. Chọn chủ đề, số câu (1–10), độ khó (Dễ / Trung bình / Khó). Câu hỏi được kiểm tra trước khi lưu. Làm bài, chấm điểm, xem đáp án, giải thích, trang nguồn và lịch sử. |
| Phân tích học tập | Tỷ lệ đúng và mức độ theo chủ đề (Cần cải thiện / Đang tiến bộ / Tốt / Thành thạo), gợi ý ôn tập kèm trang cần đọc lại. |

Thanh bên hiện chế độ đang chạy (Demo / Đầy đủ) và, ở chế độ demo, số câu hỏi và lượt tạo quiz còn lại trong phiên.

**PDF scan (thử nghiệm):** trang không có lớp chữ được gửi cho Gemini đọc (OCR), mỗi lần 10 trang, có thử lại và model dự phòng khi Google quá tải.

**Bảng và hình:** trang có hình lớn hoặc từ 4 dòng số liệu được gửi cho Gemini (mặc định dùng model trả lời, mỗi lần 3 trang, ảnh trang độ phân giải cao, suy nghĩ kỹ hơn). Bảng được chuyển thành markdown, hình được mô tả (nhãn, chú giải, giá trị đọc trên biểu đồ). Kết quả lưu thành các đoạn riêng cùng số trang nên câu trả lời vẫn trích đúng trang. Có thể tắt khi tải lên; trang scan không bị gửi lại. `gemini-3.5-flash` đọc được nhiều số liệu trên biểu đồ hơn nhưng gói miễn phí chỉ cho 20 lượt mỗi ngày.

## Công nghệ

| Thành phần | Công nghệ |
|---|---|
| Ngôn ngữ | Python 3.14 (CI chạy thêm 3.12) |
| Giao diện | Streamlit, gọi trực tiếp các service trong `app/` |
| Database | SQLite + SQLAlchemy |
| Đọc PDF | PyPDF |
| Tìm kiếm vector | FAISS (`IndexFlatIP`, độ giống cosine) |
| Embedding | Gemini `gemini-embedding-001`, 768 chiều |
| LLM | Gemini `gemini-3.5-flash-lite` |
| Kiểm thử | Pytest, GitHub Actions |

## Kiến trúc

```mermaid
flowchart LR
    UI[streamlit_app.py<br/>ui/] --> DOC[document_service]
    UI --> RAG[rag_service]
    UI --> QUIZ[quiz_service]
    UI --> ANA[analytics_service]
    DOC --> EMB[embedding_service]
    RAG --> EMB
    QUIZ --> EMB
    QUIZ --> RAG
    EMB --> FAISS[(FAISS<br/>storage/faiss_index)]
    EMB --> GEM[Gemini API]
    RAG --> GEM
    DOC --> DB[(SQLite<br/>studymate.db)]
    RAG --> DB
    QUIZ --> DB
    ANA --> DB
```

| File | Vai trò |
|---|---|
| `streamlit_app.py` | Cấu hình trang và điều hướng giữa 5 trang |
| `ui/` | 5 trang (`tong_quan.py`, `tai_lieu.py`, `hoi_dap.py`, `quiz.py`, `phan_tich.py`) và phần dùng chung trong `common.py`: giao diện, thanh bên, giới hạn lượt demo, tài liệu mẫu |
| `app/database.py` | Kết nối SQLite, tạo bảng, nâng cấp bảng cũ (thêm cột `file_hash`) |
| `app/models.py` | Các bảng SQLAlchemy |
| `app/config.py` | Đọc `.env`, tạo client Gemini |
| `app/document_service.py` | Kiểm tra, trích chữ, chia đoạn, lưu, chặn trùng, xóa tài liệu |
| `app/ocr_service.py` | Đọc chữ trang scan bằng Gemini |
| `app/visual_service.py` | Tìm trang có bảng hoặc hình, nhờ Gemini đọc |
| `app/embedding_service.py` | Tạo embedding, lưu/đọc FAISS, tìm kiếm |
| `app/rag_service.py` | Hỏi đáp có trích nguồn |
| `app/quiz_service.py` | Gợi ý chủ đề, sinh và kiểm tra câu hỏi, chấm điểm |
| `app/analytics_service.py` | Tiến độ theo chủ đề và gợi ý ôn tập |

## Database

```mermaid
erDiagram
    documents ||--o{ document_chunks : "gồm"
    documents ||--o{ topics : "có"
    topics ||--o{ questions : "có"
    document_chunks ||--o{ questions : "là nguồn của"
    topics ||--o{ quiz_attempts : "được làm"
    quiz_attempts ||--o{ user_answers : "gồm"
    questions ||--o{ user_answers : "được trả lời"
```

- `documents`: tên file, đường dẫn lưu, dấu vân tay SHA-256 (chặn tải trùng), số trang, số đoạn.
- `document_chunks`: nội dung đoạn, số trang, thứ tự. **ID của vector trong FAISS bằng `document_chunks.id`**, nên kết quả tìm kiếm luôn truy ngược được về tài liệu và trang.
- `topics`: chủ đề của từng tài liệu (không trùng tên trong cùng tài liệu).
- `questions`: câu hỏi, 4 lựa chọn, vị trí đáp án đúng, giải thích, độ khó, đoạn nguồn.
- `quiz_attempts`, `user_answers`: mỗi lần nộp bài và từng câu trả lời (câu bỏ trống tính là sai).

Tiến độ học được tính trực tiếp từ `user_answers` mỗi lần xem, không lưu bảng riêng, nên luôn khớp với lịch sử làm bài.

## Luồng RAG

```mermaid
flowchart LR
    A[PDF] --> B[Trích chữ từng trang] --> C[Chia đoạn 1000 ký tự,<br/>gối đầu 200] --> D[Embedding Gemini] --> E[(FAISS)]
    A --> V[Trang có bảng hoặc hình:<br/>Gemini đọc ảnh trang] --> D
    Q[Câu hỏi] --> F[Embedding câu hỏi] --> G[Tìm 5 đoạn gần nhất] --> H[LLM trả lời<br/>chỉ dựa trên các đoạn] --> I[Câu trả lời + nguồn]
    E --> G
```

LLM được yêu cầu ghi số đoạn `[n]` sau mỗi ý, và trả về một dấu hiệu cố định khi tài liệu không đủ thông tin. Code đọc các số `[n]`, bỏ số không tồn tại, rồi đổi thành tên file và trang.

## Sinh quiz và gợi ý ôn tập

- **Sinh quiz**: tìm các đoạn liên quan đến chủ đề trong đúng tài liệu đó, yêu cầu Gemini trả về JSON. Mỗi câu phải có nội dung, đúng 4 lựa chọn khác nhau, vị trí đáp án 0–3, giải thích và đoạn nguồn hợp lệ. Câu không đạt hoặc trùng với câu đã có bị loại kèm lý do.
- **Gợi ý ôn tập**: tính trên 10 câu trả lời gần nhất của mỗi chủ đề (cần ít nhất 3 câu):

| Tỷ lệ đúng | Mức độ | Gợi ý |
|---|---|---|
| ≥ 90% | Thành thạo | Chuyển sang chủ đề khác |
| 70–89% | Tốt | Thử độ khó cao hơn |
| 50–69% | Đang tiến bộ | Làm thêm quiz cùng độ khó, xem lại trang của câu sai |
| < 50% | Cần cải thiện | Đọc lại các trang của câu sai, làm quiz độ khó Dễ |

Vì chỉ tính các câu gần nhất, gợi ý thay đổi khi có kết quả mới. Các ngưỡng nằm ở đầu `app/analytics_service.py`.

## Cài đặt

Yêu cầu: Python 3, khóa API Gemini (lấy tại Google AI Studio). Đặt thư mục dự án ngoài `Documents` trên Windows.

```powershell
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Mở `.env` và điền `GEMINI_API_KEY`. Không commit file `.env`.

## Cấu hình

| Biến trong `.env` | Bắt buộc | Mặc định |
|---|---|---|
| `GEMINI_API_KEY` | Có | |
| `GEMINI_EMBEDDING_MODEL` | Không | `gemini-embedding-001` |
| `GEMINI_CHAT_MODEL` | Không | `gemini-3.5-flash-lite` |
| `GEMINI_OCR_MODEL` | Không | giống `GEMINI_CHAT_MODEL` (dự phòng: `gemini-3.5-flash`) |
| `GEMINI_VISUAL_MODEL` | Không | giống `GEMINI_CHAT_MODEL` (dự phòng: `gemini-3.5-flash`) |

## Chạy ứng dụng

```powershell
python -m streamlit run streamlit_app.py
```

Mở http://localhost:8501. Database `studymate.db` và các bảng được tạo tự động. Chưa có PDF thì bấm **Dùng 3 tài liệu mẫu** ở trang Tổng quan. Thư mục `samples/` có thêm 2 PDF (Cấu trúc dữ liệu, Học máy cơ bản) để thử tải lên.

**Chế độ demo** (dùng cho bản công khai): tạo file `.streamlit/secrets.toml` (đã có trong `.gitignore`), hoặc dán các dòng này vào ô Secrets trên Streamlit Community Cloud:

```toml
GEMINI_API_KEY = "khóa của bạn"
STUDYMATE_DEMO = true
```

Khi bật, ứng dụng bắt đầu từ dữ liệu làm sẵn trong [`demo_seed/`](demo_seed/README.md): 8 tài liệu và lịch sử làm bài mẫu như trong ảnh, kèm sẵn embedding nên không cần gọi Gemini lúc khởi động (nếu thiếu thư mục này, ứng dụng xử lý 3 PDF mẫu). Ứng dụng ẩn chức năng tải PDF lên và xóa tài liệu, mỗi phiên được hỏi 10 câu và tạo quiz 2 lần. Khóa Gemini lấy từ `st.secrets`, không cần `.env`.

## Kiểm thử và đánh giá

**Kiểm thử tự động** (98 test, không gọi API, Gemini được thay bằng hàm giả), GitHub Actions chạy lại mỗi lần push:

```powershell
python -m pytest
```

Bao gồm: kiểm tra và trích chữ PDF, OCR trang scan (chia lô, thử lại, đổi model), đọc bảng và hình (tìm trang, chia lô, lặp lại dòng tên cột khi bảng bị chia đoạn), chia đoạn, chặn tải trùng, tạo và nâng cấp database (kể cả khi nhiều phiên mở cùng lúc), ánh xạ ID FAISS ↔ chunk, tìm kiếm, hỏi đáp và trích nguồn, từ chối khi thiếu thông tin, kiểm tra câu hỏi quiz, chấm điểm, xóa tài liệu kèm dữ liệu liên quan, phân loại mức độ, gợi ý thay đổi theo kết quả mới, và giao diện (chạy bằng AppTest của Streamlit: mọi trang ở cả hai chế độ, thanh bên, bản demo bắt đầu từ dữ liệu làm sẵn và không bao giờ thay database có tài liệu khác, tự nạp tài liệu mẫu ở chế độ demo, ẩn tải lên và xóa, giới hạn lượt mỗi phiên, nguồn trích dẫn và câu hỏi gợi ý, kết quả quiz cập nhật Tổng quan và Phân tích học tập), và phần báo cáo đánh giá (cách tính hit@3 cho câu ghép 2 trang, giữ cả hai phần kết quả trong `results.md`).

**Đánh giá với Gemini thật** trong `evaluation/`: 3 tài liệu (Python, SQL, mạng máy tính; 16 trang, 25 đoạn) nằm chung một chỉ mục FAISS, 40 câu hỏi có đáp án, 10 câu hỏi ngoài tài liệu (gồm cả câu gần chủ đề như FULL OUTER JOIN, 3NF, cổng FTP), quiz cho 6 chủ đề:

```powershell
python -m evaluation.run_eval
```

Kết quả lần chạy ngày 04/12/2026 (chi tiết từng câu và cách đo trong [evaluation/results.md](evaluation/results.md)):

| Chỉ số | Kết quả |
|---|---|
| Tìm kiếm: đúng tài liệu và trang ở vị trí đầu (hit@1) | 39/40 |
| Tìm kiếm: đúng tài liệu và trang trong top 3 | 40/40 |
| Câu trả lời chứa đủ từ khóa mong đợi | 39/40 |
| Câu trả lời trích đúng tài liệu và trang | 40/40 |
| Câu hỏi ngoài tài liệu bị từ chối | 10/10 |
| Câu quiz hợp lệ / yêu cầu | 24/24 |
| Câu quiz có nguồn đúng tài liệu và trang của chủ đề | 24/24 |

Hai tài liệu SQL, mạng máy tính và bộ câu hỏi được soạn với trợ giúp của AI, tác giả kiểm tra lại.

**Bộ Wikipedia: tài liệu dài, có bảng và hình** trong `evaluation/wiki/`: 3 tài liệu ghép từ các bài Wikipedia tiếng Việt (Hệ Mặt Trời và Sao Mộc; Kinh tế Việt Nam; Biến đổi khí hậu và khí hậu Việt Nam), 76 trang trong một chỉ mục FAISS (394 đoạn chữ; bước (a) thêm 66 đoạn bảng và hình), 100 câu hỏi gắn nhãn loại câu. Câu trả lời được Gemini chấm so với đáp án tham khảo. Nguồn và giấy phép (CC BY-SA 4.0) trong [evaluation/wiki/SOURCES.md](evaluation/wiki/SOURCES.md).

```powershell
python -m evaluation.run_wiki_eval baseline
python -m evaluation.run_wiki_eval a
```

Mốc (chỉ đọc chữ, chạy ngày 06/12/2026) và bước (a), khi Gemini đọc thêm các trang có bảng hoặc hình (chạy ngày 07/12/2026). Chi tiết từng câu và câu sai điển hình trong [evaluation/results.md](evaluation/results.md):

| Loại câu | Số câu | hit@3, mốc | hit@3, (a) | Trả lời đúng, mốc | Trả lời đúng, (a) |
|---|---|---|---|---|---|
| Chữ thường | 30 | 29/30 | 29/30 | 30/30 | 30/30 |
| Cần đọc bảng | 20 | 20/20 | 20/20 | 19/20 | 20/20 |
| Cần đọc hình | 15 | 12/15 | 15/15 | 0/15 | 8/15 |
| Ghép 2 trang | 15 | 11/15 | 11/15 | 10/15 | 11/15 |
| Ngoài tài liệu | 20 | | | 20/20 | 20/20 |
| **Tổng** | 100 | **72/80** | **75/80** | **79/100** | **89/100** |

hit@3: trang chứa đáp án nằm trong 3 đoạn tìm được đầu tiên. Với (a), câu cần đọc hình từ 0/15 lên 8/15 câu đúng, các câu sai còn lại đều là từ chối trả lời chứ không đưa số sai. Đọc 64 trang được phát hiện mất khoảng 7 phút. Các bước tiếp theo (chia đoạn theo đề mục, tìm kiếm lai) nhắm vào câu ghép 2 trang, đo trên cùng 100 câu hỏi.

## Giới hạn và hướng phát triển

**Giới hạn hiện tại**
- Mỗi bước trên bộ Wikipedia chỉ chạy một lần và do Gemini chấm, nên kết quả có thể lệch vài câu.
- Câu chỉ có đáp án trong biểu đồ hoặc hình mới đúng 8/15, câu ghép 2 trang 11/15.

**Hướng phát triển**
- OCR tiếp tục từ trang bị lỗi thay vì làm lại từ đầu; đánh giá chất lượng OCR.
- Xử lý tốt hơn tài liệu dài (chia đoạn theo đề mục, tìm kiếm lai BM25 + embedding), đo từng bước trên bộ Wikipedia.
- Dùng LLM thứ hai để kiểm tra đáp án quiz có được tài liệu hỗ trợ không.

## Giấy phép

[MIT](LICENSE)
