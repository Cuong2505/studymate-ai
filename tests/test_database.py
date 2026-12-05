import threading

from sqlalchemy import create_engine, inspect

from app import database


def test_init_db_when_many_sessions_start_at_once(tmp_path, monkeypatch):
    """Ngay sau khi deploy, nhiều phiên Streamlit cùng gọi init_db trên một database mới."""
    engine = create_engine(f"sqlite:///{tmp_path / 'new.db'}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "UPLOAD_DIR", tmp_path / "uploads")

    start, errors = threading.Barrier(8), []

    def open_session():
        start.wait()  # cho 8 luồng chạy cùng lúc
        try:
            database.init_db()
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=open_session) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert "documents" in inspect(engine).get_table_names()
