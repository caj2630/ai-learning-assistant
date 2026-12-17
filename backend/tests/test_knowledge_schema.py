"""Schema bootstrap: FTS index, the citations column and the conversation upgrade."""

import sqlalchemy as sa

from app.services import knowledge


def _schema_engine(
    with_citations: bool = False, with_conversation_id: bool = False
) -> sa.Engine:
    """A database created before this change.

    Without ``with_citations`` the table predates the column entirely; with it
    the column exists but rows may still hold NULL (written before backfill).
    ``with_conversation_id`` marks a database that already has the column, so
    rows can be attributed to a conversation.
    """
    engine = sa.create_engine("sqlite://")
    tail = ""
    if with_citations:
        tail += ", citations TEXT"
    if with_conversation_id:
        tail += ", conversation_id INTEGER"
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE chat_messages ("
            "id INTEGER PRIMARY KEY, user_id INTEGER, role VARCHAR(20), "
            f"content TEXT, generated_by VARCHAR(20), created_at DATETIME{tail})"
        )
    return engine


def _legacy_engine() -> sa.Engine:
    return _schema_engine(with_citations=False)


def _columns(engine: sa.Engine, table: str) -> set[str]:
    with engine.begin() as connection:
        return {row[1] for row in connection.exec_driver_sql(f"PRAGMA table_info({table})")}


def test_ensure_schema_adds_citations_to_legacy_db():
    engine = _legacy_engine()

    assert knowledge.ensure_schema(engine) is True
    assert "citations" in _columns(engine, "chat_messages")


def test_ensure_schema_is_idempotent():
    engine = _legacy_engine()

    knowledge.ensure_schema(engine)
    assert knowledge.ensure_schema(engine) is True
    assert "citations" in _columns(engine, "chat_messages")


def test_ensure_schema_backfills_null_citations():
    """Rows written before the column existed must not 500 the history endpoint.

    Rows must already belong to a conversation: messages without one are dropped
    by the conversation upgrade (see the tests below).
    """
    engine = _schema_engine(with_citations=True, with_conversation_id=True)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO chat_messages "
            "(id, user_id, conversation_id, role, content, generated_by, created_at, citations) "
            "VALUES (1, 1, 7, 'user', '旧消息', 'llm', '2026-01-01 00:00:00', NULL), "
            "(2, 1, 7, 'assistant', '旧回复', 'llm', '2026-01-01 00:00:01', '[]')"
        )

    knowledge.ensure_schema(engine)

    with engine.begin() as connection:
        rows = connection.exec_driver_sql(
            "SELECT id, citations FROM chat_messages ORDER BY id"
        ).all()
    assert rows == [(1, "[]"), (2, "[]")]


def test_ensure_schema_adds_conversation_id_and_drops_legacy_rows():
    """Pre-conversation rows cannot be attributed to a conversation: they go."""
    engine = _legacy_engine()
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO chat_messages "
            "(id, user_id, role, content, generated_by, created_at) "
            "VALUES (1, 1, 'user', '旧消息', 'llm', '2026-01-01 00:00:00')"
        )

    knowledge.ensure_schema(engine)

    assert "conversation_id" in _columns(engine, "chat_messages")
    with engine.begin() as connection:
        remaining = connection.exec_driver_sql(
            "SELECT count(*) FROM chat_messages"
        ).scalar()
    assert remaining == 0


def test_ensure_schema_keeps_rows_that_belong_to_a_conversation():
    engine = _schema_engine(with_citations=True, with_conversation_id=True)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO chat_messages "
            "(id, user_id, conversation_id, role, content, generated_by, created_at, citations) "
            "VALUES (1, 1, 7, 'user', '消息', 'llm', '2026-01-01 00:00:00', '[]')"
        )

    knowledge.ensure_schema(engine)

    with engine.begin() as connection:
        rows = connection.exec_driver_sql(
            "SELECT id, conversation_id FROM chat_messages"
        ).all()
    assert rows == [(1, 7)]


def test_ensure_schema_survives_a_missing_chat_messages_table():
    """A half-initialised database must not break startup."""
    engine = sa.create_engine("sqlite://")

    assert knowledge.ensure_schema(engine) is True


def test_ensure_schema_creates_the_fts_index():
    engine = _legacy_engine()

    knowledge.ensure_schema(engine)
    with engine.begin() as connection:
        rows = connection.exec_driver_sql(
            "SELECT name FROM sqlite_master WHERE name = ?",
            (knowledge.FTS_TABLE,),
        ).all()
    assert rows


def test_ensure_schema_survives_missing_fts5(monkeypatch):
    engine = _legacy_engine()
    monkeypatch.setattr(
        knowledge, "FTS_DDL", "CREATE VIRTUAL TABLE broken USING no_such_module(body)"
    )

    assert knowledge.ensure_schema(engine) is False
    assert knowledge.fts_enabled() is False
    # The citations upgrade must still have happened.
    assert "citations" in _columns(engine, "chat_messages")


def test_rebuild_index_restores_rows_after_manual_wipe():
    engine = _legacy_engine()
    knowledge.ensure_schema(engine)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE knowledge_documents (id INTEGER PRIMARY KEY, user_id INTEGER, "
            "title VARCHAR(200), source_type VARCHAR(20), filename VARCHAR(255), "
            "char_count INTEGER, chunk_count INTEGER, created_at DATETIME)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE knowledge_chunks (id INTEGER PRIMARY KEY, document_id INTEGER, "
            "user_id INTEGER, chunk_index INTEGER, content TEXT, char_count INTEGER)"
        )
        connection.exec_driver_sql(
            "INSERT INTO knowledge_documents (id, user_id, title) VALUES (1, 1, '讲义')"
        )
        connection.exec_driver_sql(
            "INSERT INTO knowledge_chunks (id, document_id, user_id, chunk_index, content) "
            "VALUES (1, 1, 1, 0, '现金流量表的编制方法')"
        )

    with sa.orm.Session(engine) as session:
        assert knowledge.rebuild_index(session) == 1
        with engine.begin() as connection:
            count = connection.exec_driver_sql(
                f"SELECT count(*) FROM {knowledge.FTS_TABLE}"
            ).scalar()
    assert count == 1


def _legacy_knowledge_engine() -> sa.Engine:
    """Knowledge tables as they were before chunking control existed."""
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE knowledge_documents (id INTEGER PRIMARY KEY, user_id INTEGER, "
            "title VARCHAR(200), source_type VARCHAR(20), filename VARCHAR(255), "
            "char_count INTEGER, chunk_count INTEGER, created_at DATETIME)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE knowledge_chunks (id INTEGER PRIMARY KEY, document_id INTEGER, "
            "user_id INTEGER, chunk_index INTEGER, content TEXT, char_count INTEGER)"
        )
        connection.exec_driver_sql(
            "INSERT INTO knowledge_documents (id, user_id, title, chunk_count) "
            "VALUES (1, 1, '旧讲义', 1)"
        )
        connection.exec_driver_sql(
            "INSERT INTO knowledge_chunks (id, document_id, user_id, chunk_index, content) "
            "VALUES (1, 1, 1, 0, '【旧讲义】\n现金流量表的编制方法')"
        )
    return engine


def test_ensure_schema_adds_chunking_columns_to_legacy_tables():
    engine = _legacy_knowledge_engine()

    knowledge.ensure_schema(engine)

    documents = _columns(engine, "knowledge_documents")
    chunks = _columns(engine, "knowledge_chunks")
    assert {"chunk_mode", "chunk_preset", "revision", "has_manual_edits"} <= documents
    assert {"section_index", "section_heading"} <= chunks


def test_legacy_rows_keep_working_defaults():
    engine = _legacy_knowledge_engine()

    knowledge.ensure_schema(engine)

    with engine.begin() as connection:
        row = connection.exec_driver_sql(
            "SELECT chunk_mode, chunk_preset, revision, has_manual_edits "
            "FROM knowledge_documents WHERE id = 1"
        ).one()
        chunk = connection.exec_driver_sql(
            "SELECT section_index, section_heading FROM knowledge_chunks WHERE id = 1"
        ).one()
    assert row[0] == "auto"
    assert row[1] is None
    assert row[2] == 1
    assert row[3] in (0, False)
    assert chunk == (None, None)


def test_ensure_schema_does_not_duplicate_columns():
    engine = _legacy_knowledge_engine()

    knowledge.ensure_schema(engine)
    first = _columns(engine, "knowledge_chunks")
    knowledge.ensure_schema(engine)

    assert _columns(engine, "knowledge_chunks") == first
    assert len(first) == 8


def test_preset_table_matches_the_spec():
    assert knowledge.CHUNK_PRESETS == {
        "fine": {"target": 250, "max": 400, "overlap": 60},
        "standard": {"target": 400, "max": 600, "overlap": 80},
        "coarse": {"target": 800, "max": 1200, "overlap": 120},
    }
    assert knowledge.AUTO_PRESET == "standard"
    assert knowledge.SECTION_WINDOW == 1200
    assert knowledge.SECTION_MAX_CHARS == 1200
    assert knowledge.PARENT_INJECT_MAX == 3
    assert knowledge.REFERENCE_MAX_CHARS == 3000


def test_ensure_schema_adds_token_usage_columns_to_legacy_db():
    """Replies written before usage was recorded keep NULL instead of 0."""
    engine = _schema_engine(with_citations=True, with_conversation_id=True)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "INSERT INTO chat_messages "
            "(id, user_id, conversation_id, role, content, generated_by, created_at, citations) "
            "VALUES (1, 1, 7, 'assistant', '旧回复', 'llm', '2026-01-01 00:00:00', '[]')"
        )

    knowledge.ensure_schema(engine)

    assert {"prompt_tokens", "completion_tokens", "total_tokens"} <= _columns(
        engine, "chat_messages"
    )
    with engine.begin() as connection:
        row = connection.exec_driver_sql(
            "SELECT prompt_tokens, completion_tokens, total_tokens "
            "FROM chat_messages WHERE id = 1"
        ).one()
    assert row == (None, None, None)


def test_ensure_schema_adds_token_columns_once():
    engine = _schema_engine(with_citations=True, with_conversation_id=True)

    knowledge.ensure_schema(engine)
    first = _columns(engine, "chat_messages")
    knowledge.ensure_schema(engine)

    assert _columns(engine, "chat_messages") == first
