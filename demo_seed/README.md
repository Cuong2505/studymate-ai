# Demo seed

The data the public demo (`STUDYMATE_DEMO = true`) starts from, so it opens with documents and a learning history without calling Gemini at startup:

- `seed.db`: SQLite database with 8 documents (the 3 PDFs in `evaluation/data/`, the 2 in `samples/` and the 3 Wikipedia PDFs in `evaluation/wiki/`), their chunks, quiz topics and questions, and 30 quiz attempts.
- `seed.faiss`: the FAISS index with the Gemini embeddings of those 495 chunks.

Everything was made by the app's own services with real Gemini calls: text extraction and chunking, tables and figures read by Gemini, embeddings, topic suggestions and quiz questions. The quiz answers were picked by a script, not by a learner, to create a sample learning history; the system scored them. The same data is shown in the README screenshots. The Wikipedia text is under CC BY-SA 4.0, see [evaluation/wiki/SOURCES.md](../evaluation/wiki/SOURCES.md).

When the demo starts and its database holds nothing but the sample PDFs of `evaluation/data/`, it copies these two files in. A database with any other document is never replaced (`restore_demo_seed` in `ui/common.py`).
