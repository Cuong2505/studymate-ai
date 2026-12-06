"""Ghi phần kết quả bộ Wikipedia vào evaluation/results.md mà không xóa phần của bộ đánh giá nhỏ.

Phần Wikipedia nằm giữa hai dấu mốc START và END. run_wiki_eval chỉ thay phần này;
run_eval ghi lại phần của nó rồi giữ nguyên phần này.
"""

START = "<!-- wiki-eval:start -->"
END = "<!-- wiki-eval:end -->"


def replace_block(text: str, block: str) -> str:
    """Thay phần giữa hai dấu mốc bằng block; nếu chưa có thì thêm vào cuối."""
    new = f"{START}\n{block.strip()}\n{END}\n"
    if START in text and END in text:
        before, rest = text.split(START, 1)
        return before + new + rest.split(END, 1)[1].lstrip("\n")
    return text.rstrip("\n") + "\n\n" + new


def keep_block(old_text: str, new_text: str) -> str:
    """Trả về new_text kèm phần Wikipedia đã có trong old_text (nếu có)."""
    if START in old_text and END in old_text:
        return replace_block(new_text, old_text.split(START, 1)[1].split(END, 1)[0])
    return new_text
