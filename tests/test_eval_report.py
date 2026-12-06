from evaluation.report import END, START, keep_block, replace_block
from evaluation.run_wiki_eval import is_hit


def test_replace_block_adds_then_updates_the_wiki_section():
    text = replace_block("# Kết quả\n\nbộ nhỏ\n", "lần 1")
    assert text.startswith("# Kết quả\n\nbộ nhỏ\n") and "lần 1" in text
    text = replace_block(text, "lần 2")
    assert "lần 1" not in text and "lần 2" in text
    assert text.count(START) == 1 and text.count(END) == 1


def test_rewriting_the_small_eval_keeps_the_wiki_section():
    old = replace_block("bộ nhỏ cũ\n", "bảng wiki")
    new = keep_block(old, "bộ nhỏ mới\n")
    assert "bộ nhỏ mới" in new and "bảng wiki" in new and "bộ nhỏ cũ" not in new
    assert keep_block("chưa có phần wiki", "mới") == "mới"


def test_hit_needs_a_page_from_every_group():
    retrieved = {("a.pdf", 2), ("a.pdf", 9), ("b.pdf", 5)}
    assert is_hit([[1, 2]], "a.pdf", retrieved)
    assert not is_hit([[5]], "a.pdf", retrieved)  # đúng số trang nhưng sai tài liệu
    assert is_hit([[2], [9]], "a.pdf", retrieved)
    assert not is_hit([[2], [3]], "a.pdf", retrieved)  # câu ghép 2 trang mới có một trang
