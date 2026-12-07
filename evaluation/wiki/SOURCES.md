# Wikipedia evaluation set: sources and license

The three PDFs in this folder were built with `python -m evaluation.build_wiki_docs` from Vietnamese Wikipedia articles, exported through Wikipedia's PDF service on 05/12/2026.

| File | Pages in the file | Article | Revision | Article pages kept |
|---|---|---|---|---|
| `he_mat_troi.pdf` | 1–13 | Hệ Mặt Trời | [75860159](https://vi.wikipedia.org/w/index.php?oldid=75860159) (2026-12-03) | 1–13 |
| | 14–31 | Sao Mộc | [75760611](https://vi.wikipedia.org/w/index.php?oldid=75760611) (2026-11-20) | 1–18 |
| `kinh_te_viet_nam.pdf` | 1–20 | Kinh tế Việt Nam | [75625077](https://vi.wikipedia.org/w/index.php?oldid=75625077) (2026-10-08) | 1–20 |
| `khi_hau.pdf` | 1–20 | Biến đổi khí hậu | [75858594](https://vi.wikipedia.org/w/index.php?oldid=75858594) (2026-12-03) | 1–20 |
| | 21–25 | Khí hậu Việt Nam | [75852742](https://vi.wikipedia.org/w/index.php?oldid=75852742) (2026-12-01) | 1–5 |

**Changes:** trailing pages that hold notes and references were dropped, and articles on the same topic were merged into one file. The pages themselves were not edited.

**License:** the article text is licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The merged PDFs and `questions.json` (questions and reference answers written from these pages) are shared under the same license, unlike the rest of the repository (MIT). The images come from Wikimedia Commons under free licenses; the author and license of each image are on its file page, linked from the article revisions above.

**Questions:** `questions.json` has 100 questions drafted with an AI assistant from the PDFs, reviewed by the author. `type` is one of `text` (answer in the running text), `table` (answer only in a table), `figure` (answer only in a chart or picture), `multi` (needs facts from two pages) and `out` (not in the documents). `pages` lists the page groups (page numbers in the merged PDF) that hold the answer: one page from every group is needed.
