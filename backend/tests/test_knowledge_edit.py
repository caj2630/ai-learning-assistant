"""Chunk-level editing: edit, split, merge, revision guard and quota guard."""

from app.config import Settings
from app.db import engine
from app.services import knowledge
from app.services.knowledge import CHUNK_BODY_MAX, FTS_TABLE
from tests.utils import register

SECTIONS = """## 一、现金流量表

现金流量表的编制方法包括直接法和间接法。

## 二、资产负债表

资产负债表反映企业某一特定日期的财务状况。
"""


def paste_mode(client, title: str, content: str, **extra):
    response = client.post(
        "/api/knowledge/documents/text",
        json={"title": title, "content": content, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


def detail(client, document_id: int) -> dict:
    return client.get(f"/api/knowledge/documents/{document_id}").json()


def index_rows() -> int:
    with engine.begin() as connection:
        return connection.exec_driver_sql(
            f"SELECT count(*) FROM {FTS_TABLE}"
        ).scalar()


def edit(client, document_id: int, chunk_index: int, content: str, revision: int):
    return client.patch(
        f"/api/knowledge/documents/{document_id}/chunks/{chunk_index}",
        json={"content": content, "revision": revision},
    )


def split(client, document_id: int, chunk_index: int, position: int, revision: int):
    return client.post(
        f"/api/knowledge/documents/{document_id}/chunks/{chunk_index}/split",
        json={"position": position, "revision": revision},
    )


def merge(client, document_id: int, left: int, right: int, revision: int):
    return client.post(
        f"/api/knowledge/documents/{document_id}/chunks/merge",
        json={"left_index": left, "right_index": right, "revision": revision},
    )


def search(client, query: str):
    return client.post("/api/knowledge/search", json={"query": query}).json()["hits"]


# --------------------------------------------------------------------------- edit


def test_edit_makes_a_new_word_retrievable(client):
    register(client)
    document = paste_mode(client, "讲义", "现金流量表的编制方法。")

    response = edit(client, document["id"], 0, "这里新出现了一个词：资产负债率。", 1)

    assert response.status_code == 200, response.text
    assert search(client, "资产负债率")
    assert search(client, "现金流量表") == []


def test_edit_keeps_the_server_generated_prefix(client):
    register(client)
    document = paste_mode(client, "讲义", SECTIONS, chunk_mode="parent-child")

    edit(client, document["id"], 0, "改过的正文。", 1)

    chunk = detail(client, document["id"])["chunks"][0]
    assert chunk["content"] == "【讲义 › 一、现金流量表】\n改过的正文。"
    assert chunk["char_count"] == len(chunk["content"])


def test_edit_bumps_revision_and_flags_manual_edits(client):
    register(client)
    document = paste_mode(client, "讲义", "现金流量表的编制方法。")

    body = edit(client, document["id"], 0, "改过的正文。", 1).json()

    assert body["revision"] == 2
    assert body["has_manual_edits"] is True


def test_edit_rejects_blank_body_without_changing_anything(client):
    register(client)
    document = paste_mode(client, "讲义", "现金流量表的编制方法。")
    before = detail(client, document["id"])["chunks"][0]["content"]

    assert edit(client, document["id"], 0, "   ", 1).status_code == 422

    assert detail(client, document["id"])["chunks"][0]["content"] == before
    assert detail(client, document["id"])["revision"] == 1


def test_edit_rejects_an_overlong_body(client):
    register(client)
    document = paste_mode(client, "讲义", "现金流量表的编制方法。")

    response = edit(client, document["id"], 0, "字" * (CHUNK_BODY_MAX + 1), 1)

    assert response.status_code == 422
    assert detail(client, document["id"])["revision"] == 1


def test_edit_of_another_users_document_is_not_found(client):
    register(client, email="a@example.com")
    document = paste_mode(client, "A 的讲义", "A 的内容")
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    assert edit(client, document["id"], 0, "篡改", 1).status_code == 404


def test_edit_of_a_missing_chunk_is_not_found(client):
    register(client)
    document = paste_mode(client, "讲义", "现金流量表的编制方法。")

    assert edit(client, document["id"], 99, "正文", 1).status_code == 404


def test_edit_requires_auth(client):
    assert edit(client, 1, 0, "正文", 1).status_code == 401


# --------------------------------------------------------------------------- revision


def test_stale_revision_is_rejected_and_changes_nothing(client):
    register(client)
    document = paste_mode(client, "讲义", "现金流量表的编制方法。")
    edit(client, document["id"], 0, "第一次修改。", 1)

    response = edit(client, document["id"], 0, "第二次修改。", 1)

    assert response.status_code == 409
    assert "修订号" in response.json()["detail"]
    assert detail(client, document["id"])["chunks"][0]["content"].endswith("第一次修改。")


# --------------------------------------------------------------------------- split


def test_split_produces_two_chunks_and_reindexes(client):
    register(client)
    document = paste_mode(client, "讲义", "前半段内容在这里。后半段内容在这里。")
    before = index_rows()

    response = split(client, document["id"], 0, 9, 1)

    assert response.status_code == 200, response.text
    chunks = detail(client, document["id"])["chunks"]
    assert len(chunks) == 2
    assert [chunk["chunk_index"] for chunk in chunks] == [0, 1]
    assert "前半段" in chunks[0]["content"]
    assert "后半段" in chunks[1]["content"]
    assert index_rows() == before + 1
    assert search(client, "后半段")


def test_split_keeps_the_parent_section(client):
    register(client)
    document = paste_mode(client, "讲义", SECTIONS, chunk_mode="parent-child")

    split(client, document["id"], 0, 8, 1)

    chunks = detail(client, document["id"])["chunks"]
    assert chunks[0]["section_index"] == 0
    assert chunks[1]["section_index"] == 0
    assert chunks[1]["section_heading"] == "一、现金流量表"


def test_split_renumbers_following_chunks(client):
    register(client)
    document = paste_mode(client, "讲义", SECTIONS, chunk_mode="parent-child")

    split(client, document["id"], 0, 8, 1)

    chunks = detail(client, document["id"])["chunks"]
    assert [chunk["chunk_index"] for chunk in chunks] == list(range(len(chunks)))
    assert chunks[-1]["section_index"] == 1


def test_split_position_out_of_range_is_rejected(client):
    register(client)
    document = paste_mode(client, "讲义", "现金流量表的编制方法。")
    before = detail(client, document["id"])

    assert split(client, document["id"], 0, 9999, 1).status_code == 422
    assert split(client, document["id"], 0, 0, 1).status_code == 422

    assert detail(client, document["id"])["chunks"] == before["chunks"]
    assert detail(client, document["id"])["revision"] == 1


def test_split_beyond_the_chunk_quota_is_rejected(client, monkeypatch):
    register(client)
    document = paste_mode(client, "讲义", "前半段内容在这里。后半段内容在这里。")
    before = detail(client, document["id"])
    monkeypatch.setattr(
        knowledge,
        "get_settings",
        lambda: Settings(kb_max_chunks_per_user=before["chunk_count"]),
    )

    response = split(client, document["id"], 0, 9, 1)

    assert response.status_code == 409
    assert "上限" in response.json()["detail"]
    assert detail(client, document["id"])["chunks"] == before["chunks"]
    assert detail(client, document["id"])["revision"] == 1


# --------------------------------------------------------------------------- merge


def test_merge_joins_two_adjacent_chunks(client):
    register(client)
    document = paste_mode(client, "讲义", "前半段内容在这里。后半段内容在这里。")
    split(client, document["id"], 0, 9, 1)
    before = index_rows()

    response = merge(client, document["id"], 0, 1, 2)

    assert response.status_code == 200, response.text
    chunks = detail(client, document["id"])["chunks"]
    assert len(chunks) == 1
    assert "前半段" in chunks[0]["content"] and "后半段" in chunks[0]["content"]
    assert index_rows() == before - 1


def test_merge_leaves_no_stale_chunk_in_the_index(client):
    register(client)
    document = paste_mode(client, "讲义", "前半段内容在这里。后半段内容在这里。")
    split(client, document["id"], 0, 9, 1)
    merge(client, document["id"], 0, 1, 2)

    with engine.begin() as connection:
        orphans = connection.exec_driver_sql(
            f"SELECT count(*) FROM {FTS_TABLE} WHERE rowid NOT IN "
            "(SELECT id FROM knowledge_chunks)"
        ).scalar()
    assert orphans == 0


def test_merge_across_sections_is_rejected(client):
    register(client)
    document = paste_mode(client, "讲义", SECTIONS, chunk_mode="parent-child")
    before = detail(client, document["id"])

    response = merge(client, document["id"], 0, 1, 1)

    assert response.status_code == 409
    assert detail(client, document["id"])["chunks"] == before["chunks"]


def test_merge_of_non_adjacent_chunks_is_rejected(client):
    register(client)
    document = paste_mode(client, "讲义", SECTIONS, chunk_mode="parent-child")

    assert merge(client, document["id"], 0, 2, 1).status_code == 422
    assert detail(client, document["id"])["revision"] == 1


def test_merge_of_a_missing_chunk_is_not_found(client):
    register(client)
    document = paste_mode(client, "讲义", "现金流量表的编制方法。")

    assert merge(client, document["id"], 0, 1, 1).status_code == 404


# --------------------------------------------------------------------------- rechunk after edits


def test_rechunk_after_edits_needs_confirmation(client):
    register(client)
    document = paste_mode(client, "讲义", SECTIONS)
    edit(client, document["id"], 0, "手动改过的内容。", 1)

    response = client.post(
        f"/api/knowledge/documents/{document['id']}/rechunk",
        json={"chunk_mode": "parent-child", "revision": 2},
    )

    assert response.status_code == 409
    assert "手动编辑" in response.json()["detail"]
    assert detail(client, document["id"])["revision"] == 2


def test_rechunk_after_confirmation_clears_the_flag(client):
    register(client)
    document = paste_mode(client, "讲义", SECTIONS)
    edit(client, document["id"], 0, "手动改过的内容。", 1)

    response = client.post(
        f"/api/knowledge/documents/{document['id']}/rechunk",
        json={
            "chunk_mode": "parent-child",
            "revision": 2,
            "confirm_discard_edits": True,
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["has_manual_edits"] is False
    assert body["revision"] == 3
    assert body["chunk_mode"] == "parent-child"


def test_rechunk_carries_manual_edits_into_the_new_chunks(client):
    register(client)
    document = paste_mode(client, "讲义", SECTIONS)
    edit(client, document["id"], 0, "手动改过的内容。", 1)

    client.post(
        f"/api/knowledge/documents/{document['id']}/rechunk",
        json={"chunk_mode": "auto", "revision": 2, "confirm_discard_edits": True},
    )

    assert search(client, "手动改过")


def test_index_and_chunks_stay_in_step_after_a_chain_of_edits(client):
    register(client)
    document = paste_mode(client, "讲义", SECTIONS, chunk_mode="parent-child")
    split(client, document["id"], 0, 8, 1)
    merge(client, document["id"], 0, 1, 2)
    edit(client, document["id"], 0, "最终内容。", 3)

    body = detail(client, document["id"])
    assert body["chunk_count"] == len(body["chunks"])
    assert index_rows() == len(body["chunks"])
    assert body["revision"] == 4


def test_edits_do_not_leak_between_users(client):
    register(client, email="a@example.com")
    document = paste_mode(client, "A 的讲义", "A 的现金流量表笔记")
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    assert edit(client, document["id"], 0, "篡改", 1).status_code == 404
    assert split(client, document["id"], 0, 3, 1).status_code == 404
    assert merge(client, document["id"], 0, 1, 1).status_code == 404


def test_chunk_rows_are_removed_with_the_document(client):
    register(client)
    document = paste_mode(client, "讲义", SECTIONS, chunk_mode="parent-child")

    client.delete(f"/api/knowledge/documents/{document['id']}")

    with engine.begin() as connection:
        remaining = connection.exec_driver_sql(
            "SELECT count(*) FROM knowledge_chunks WHERE document_id = :id",
            {"id": document["id"]},
        ).scalar()
    assert remaining == 0
    assert index_rows() == 0
