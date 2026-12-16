"""Knowledge base: extraction, chunking, import routes, quotas and retrieval."""

import io

import pytest
from docx import Document
from sqlalchemy import text

from app.config import Settings
from app.db import SessionLocal
from app.routers import knowledge as knowledge_router
from app.services import knowledge
from app.services.knowledge import (
    CHUNK_MAX,
    CHUNK_OVERLAP,
    FTS_TABLE,
    KnowledgeError,
    chunk_text,
    extract_text,
    sanitize_title,
)
from tests.utils import register


def minimal_pdf(text: str) -> bytes:
    """A one-page PDF with a single text run; enough for pypdf to extract."""
    content = f"BT /F1 24 Tf 72 700 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode() + b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def docx_bytes(paragraph: str, table_row: tuple[str, str]) -> bytes:
    document = Document()
    document.add_paragraph(paragraph)
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = table_row[0]
    table.rows[0].cells[1].text = table_row[1]
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def upload(client, name: str, data: bytes):
    return client.post(
        "/api/knowledge/documents", files={"file": (name, data, "application/octet-stream")}
    )


def paste(client, title: str, content: str):
    return client.post(
        "/api/knowledge/documents/text", json={"title": title, "content": content}
    )


def search(client, query: str, **extra):
    return client.post("/api/knowledge/search", json={"query": query, **extra})


# --------------------------------------------------------------------------- extraction


def test_extract_text_reads_utf8_and_gb18030():
    assert "现金流量表" in extract_text("a.md", "现金流量表".encode("utf-8"))
    assert "现金流量表" in extract_text("a.txt", "现金流量表".encode("gb18030"))


def test_extract_text_rejects_unsupported_extension():
    with pytest.raises(KnowledgeError) as excinfo:
        extract_text("a.exe", b"binary")
    assert excinfo.value.status_code == 415


def test_extract_text_rejects_blank_body():
    with pytest.raises(KnowledgeError) as excinfo:
        extract_text("a.txt", b"   \n\n  ")
    assert excinfo.value.status_code == 422


def test_extract_text_reads_pdf_and_docx():
    assert "Cash flow" in extract_text("a.pdf", minimal_pdf("Cash flow statement"))
    text_value = extract_text("a.docx", docx_bytes("第一段讲义", ("科目", "会计")))
    assert "第一段讲义" in text_value
    assert "科目 | 会计" in text_value


def test_sanitize_title_strips_path_and_control_characters():
    assert sanitize_title("../../etc/pa\x07sswd.md") == "passwd.md"
    assert len(sanitize_title("x" * 500)) == 200


# --------------------------------------------------------------------------- chunking


def test_chunk_text_prefixes_heading_path():
    chunks = chunk_text("会计讲义", "# 第一章 资产负债表\n\n资产负债表反映财务状况。")
    assert chunks[0].startswith("【会计讲义 › 第一章 资产负债表】")


def test_chunk_text_splits_long_paragraph_with_overlap():
    chunks = chunk_text("讲义", "字" * 1500)
    assert len(chunks) >= 3
    assert chunks[1].startswith(chunks[0][: len("【讲义】\n")])
    assert chunks[0][-CHUNK_OVERLAP:] in chunks[1]


def test_chunk_text_keeps_chunks_within_limit():
    body = "\n\n".join("段落" * 60 for _ in range(10))
    for chunk in chunk_text("讲义", body):
        assert len(chunk) <= CHUNK_MAX + len("【讲义】\n")


def test_chunk_text_returns_nothing_for_blank_input():
    assert chunk_text("讲义", "   \n\n ") == []


# --------------------------------------------------------------------------- import routes


def test_upload_markdown_creates_document(client):
    register(client)
    response = upload(client, "会计讲义.md", "现金流量表的编制方法包括直接法和间接法。".encode())
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["title"] == "会计讲义.md"
    assert body["source_type"] == "upload"
    assert body["chunk_count"] >= 1
    assert body["char_count"] > 0


def test_upload_pdf_and_docx(client):
    register(client)
    assert upload(client, "notes.pdf", minimal_pdf("Cash flow statement")).status_code == 201
    assert upload(client, "notes.docx", docx_bytes("讲义正文", ("科目", "会计"))).status_code == 201
    assert len(client.get("/api/knowledge/documents").json()) == 2


def test_upload_rejects_unsupported_type_without_saving(client):
    register(client)
    assert upload(client, "malware.exe", b"binary").status_code == 415
    assert client.get("/api/knowledge/documents").json() == []


def test_upload_rejects_file_without_text(client):
    register(client)
    assert upload(client, "empty.txt", b"   \n ").status_code == 422
    assert client.get("/api/knowledge/documents").json() == []


def test_upload_rejects_oversized_file(client, monkeypatch):
    register(client)
    monkeypatch.setattr(
        knowledge_router, "settings", Settings(kb_max_file_bytes=16)
    )
    assert upload(client, "big.txt", ("字" * 100).encode()).status_code == 413
    assert client.get("/api/knowledge/documents").json() == []


def test_upload_requires_auth(client):
    assert upload(client, "a.md", b"content").status_code == 401


def test_paste_creates_document(client):
    register(client)
    response = paste(client, "错题整理", "第 1 题：借贷记账法的记账规则。")
    assert response.status_code == 201, response.text
    assert response.json()["source_type"] == "paste"


def test_paste_rejects_blank_title_or_content(client):
    register(client)
    assert paste(client, "  ", "正文").status_code == 422
    assert paste(client, "标题", "   ").status_code == 422
    assert client.get("/api/knowledge/documents").json() == []


def test_document_count_quota(client, monkeypatch):
    register(client)
    monkeypatch.setattr(
        knowledge, "get_settings", lambda: Settings(kb_max_documents_per_user=1)
    )
    assert paste(client, "第一篇", "内容一").status_code == 201
    response = paste(client, "第二篇", "内容二")
    assert response.status_code == 409
    assert "上限" in response.json()["detail"]
    assert len(client.get("/api/knowledge/documents").json()) == 1


def test_chunk_quota(client, monkeypatch):
    register(client)
    monkeypatch.setattr(
        knowledge, "get_settings", lambda: Settings(kb_max_chunks_per_user=1)
    )
    assert paste(client, "第一篇", "内容一").status_code == 201
    assert paste(client, "第二篇", "内容二\n\n" + "字" * 800).status_code == 409


def test_document_char_limit(client, monkeypatch):
    register(client)
    monkeypatch.setattr(knowledge, "get_settings", lambda: Settings(kb_max_doc_chars=10))
    assert paste(client, "标题", "字" * 50).status_code == 413


# --------------------------------------------------------------------------- listing / detail / delete


def test_documents_are_listed_newest_first(client):
    register(client)
    paste(client, "旧文档", "旧内容")
    paste(client, "新文档", "新内容")
    titles = [item["title"] for item in client.get("/api/knowledge/documents").json()]
    assert titles == ["新文档", "旧文档"]


def test_empty_library_returns_empty_list(client):
    register(client)
    assert client.get("/api/knowledge/documents").json() == []


def test_detail_returns_chunks_in_order(client):
    register(client)
    document = paste(client, "讲义", "\n\n".join(f"第 {i} 段内容" for i in range(5))).json()
    detail = client.get(f"/api/knowledge/documents/{document['id']}").json()
    indexes = [chunk["chunk_index"] for chunk in detail["chunks"]]
    assert indexes == sorted(indexes)
    assert detail["chunk_count"] == len(detail["chunks"])


def test_detail_of_other_user_is_not_found(client):
    register(client, email="a@example.com")
    document = paste(client, "A 的讲义", "A 的内容").json()
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    assert client.get(f"/api/knowledge/documents/{document['id']}").status_code == 404


def test_delete_removes_document_chunks_and_index(client):
    register(client)
    document = paste(client, "讲义", "现金流量表的编制方法").json()
    assert search(client, "现金流量表").json()["hits"]

    assert client.delete(f"/api/knowledge/documents/{document['id']}").status_code == 204
    assert client.get("/api/knowledge/documents").json() == []
    assert search(client, "现金流量表").json()["hits"] == []
    assert client.get(f"/api/knowledge/documents/{document['id']}").status_code == 404


def test_delete_of_other_user_is_not_found(client):
    register(client, email="a@example.com")
    document = paste(client, "A 的讲义", "A 的内容").json()
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    assert client.delete(f"/api/knowledge/documents/{document['id']}").status_code == 404
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"email": "a@example.com", "password": "Password123"}).status_code == 200
    assert len(client.get("/api/knowledge/documents").json()) == 1


# --------------------------------------------------------------------------- retrieval


def test_search_returns_ranked_hits_with_provenance(client):
    register(client)
    paste(client, "会计讲义", "现金流量表的编制方法包括直接法和间接法。")
    paste(client, "英语讲义", "英语阅读理解的长难句拆分技巧。")

    body = search(client, "现金流量表").json()
    assert body["hits"], body
    hit = body["hits"][0]
    assert hit["title"] == "会计讲义"
    assert hit["chunk_index"] == 0
    assert hit["score"] > 0


def test_search_matches_a_question_that_is_not_verbatim(client):
    register(client)
    paste(client, "会计讲义", "现金流量表的编制方法包括直接法和间接法。")

    assert search(client, "现金流量表怎么编制？").json()["hits"]


def test_search_without_hits_returns_empty_list(client):
    register(client)
    paste(client, "会计讲义", "现金流量表的编制方法。")
    assert search(client, "量子力学").json()["hits"] == []


def test_search_rejects_blank_query(client):
    register(client)
    assert search(client, "   ").status_code == 422


def test_search_top_k_bounds(client):
    register(client)
    paste(client, "讲义", "\n\n".join(f"第 {i} 段关于现金流量表的内容" for i in range(6)))
    assert search(client, "现金流量表", top_k=0).status_code == 422
    assert search(client, "现金流量表", top_k=99).status_code == 422
    assert len(search(client, "现金流量表", top_k=1).json()["hits"]) == 1


def test_search_can_be_scoped_to_documents(client):
    register(client)
    first = paste(client, "会计讲义", "现金流量表的编制方法。").json()
    second = paste(client, "财管讲义", "现金流量表的分析方法。").json()

    hits = search(client, "现金流量表", document_ids=[second["id"]]).json()["hits"]
    assert hits and all(hit["document_id"] == second["id"] for hit in hits)
    assert first["id"] != second["id"]


def test_search_is_isolated_between_users(client):
    register(client, email="a@example.com")
    paste(client, "A 的讲义", "A 的现金流量表笔记")
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    assert search(client, "现金流量表").json()["hits"] == []


def test_short_query_falls_back_to_fuzzy_match(client):
    register(client)
    paste(client, "英语讲义", "英语阅读理解的长难句拆分技巧。")

    hits = search(client, "英语").json()["hits"]
    assert hits and hits[0]["title"] == "英语讲义"


def test_search_works_when_the_index_is_unavailable(client, monkeypatch):
    register(client)
    paste(client, "会计讲义", "现金流量表的编制方法。")
    monkeypatch.setattr(knowledge, "_fts_enabled", False)

    response = search(client, "现金流量表")
    assert response.status_code == 200
    assert response.json()["hits"]


def test_search_requires_auth(client):
    assert client.post("/api/knowledge/search", json={"query": "x"}).status_code == 401


# --------------------------------------------------------------------------- chunking modes


SECTIONS = """## 一、现金流量表

现金流量表的编制方法包括直接法和间接法。

## 二、资产负债表

资产负债表反映企业某一特定日期的财务状况。
"""


def paste_mode(client, title: str, content: str, **extra):
    return client.post(
        "/api/knowledge/documents/text",
        json={"title": title, "content": content, **extra},
    )


def upload_mode(client, name: str, data: bytes, **extra):
    return client.post(
        "/api/knowledge/documents",
        files={"file": (name, data, "application/octet-stream")},
        data=extra,
    )


def test_import_without_mode_defaults_to_auto(client):
    register(client)
    body = paste(client, "讲义", "现金流量表的编制方法。").json()

    assert body["chunk_mode"] == "auto"
    assert body["chunk_preset"] is None
    assert body["revision"] == 1
    assert body["has_manual_edits"] is False


def test_import_records_parent_child_mode(client):
    register(client)
    body = paste_mode(client, "讲义", SECTIONS, chunk_mode="parent-child").json()

    assert body["chunk_mode"] == "parent-child"
    assert body["chunk_preset"] == "standard"


def test_import_records_a_custom_preset(client):
    register(client)
    body = paste_mode(
        client, "讲义", "现金流量表的编制方法。", chunk_mode="custom", chunk_preset="fine"
    ).json()

    assert body["chunk_mode"] == "custom"
    assert body["chunk_preset"] == "fine"


def test_upload_accepts_mode_and_preset(client):
    register(client)
    response = upload_mode(
        client,
        "讲义.md",
        SECTIONS.encode(),
        chunk_mode="parent-child",
        chunk_preset="coarse",
    )

    assert response.status_code == 201, response.text
    assert response.json()["chunk_preset"] == "coarse"


def test_import_rejects_unknown_mode_without_creating_anything(client):
    register(client)
    assert paste_mode(client, "讲义", "正文", chunk_mode="semantic").status_code == 422
    assert client.get("/api/knowledge/documents").json() == []


def test_import_rejects_unknown_preset_without_creating_anything(client):
    register(client)
    response = paste_mode(client, "讲义", "正文", chunk_mode="custom", chunk_preset="huge")
    assert response.status_code == 422
    assert client.get("/api/knowledge/documents").json() == []


def test_custom_mode_without_preset_is_rejected(client):
    register(client)
    assert paste_mode(client, "讲义", "正文", chunk_mode="custom").status_code == 422
    assert client.get("/api/knowledge/documents").json() == []


def test_detail_groups_chunks_by_section_in_parent_child_mode(client):
    register(client)
    document = paste_mode(client, "讲义", SECTIONS, chunk_mode="parent-child").json()

    detail = client.get(f"/api/knowledge/documents/{document['id']}").json()

    assert [section["section_heading"] for section in detail["sections"]] == [
        "一、现金流量表",
        "二、资产负债表",
    ]
    assert [section["section_index"] for section in detail["sections"]] == [0, 1]
    for section in detail["sections"]:
        assert section["chunks"]
        assert all(
            chunk["section_index"] == section["section_index"]
            for chunk in section["chunks"]
        )


def test_detail_of_an_auto_document_has_no_sections(client):
    register(client)
    document = paste(client, "讲义", "现金流量表的编制方法。").json()

    detail = client.get(f"/api/knowledge/documents/{document['id']}").json()

    assert detail["sections"] == []
    assert all(chunk["section_index"] is None for chunk in detail["chunks"])
    assert all(chunk["section_heading"] is None for chunk in detail["chunks"])


def test_list_returns_chunking_metadata(client):
    register(client)
    paste_mode(client, "讲义", SECTIONS, chunk_mode="parent-child")

    item = client.get("/api/knowledge/documents").json()[0]

    assert item["chunk_mode"] == "parent-child"
    assert item["revision"] == 1
    assert item["has_manual_edits"] is False


def test_search_hits_carry_section_information(client):
    register(client)
    paste_mode(client, "讲义", SECTIONS, chunk_mode="parent-child")

    hit = search(client, "现金流量表").json()["hits"][0]

    assert hit["section_index"] == 0
    assert hit["section_heading"] == "一、现金流量表"


def test_search_hits_of_an_auto_document_have_no_section(client):
    register(client)
    paste(client, "讲义", "现金流量表的编制方法。")

    hit = search(client, "现金流量表").json()["hits"][0]

    assert hit["section_index"] is None
    assert hit["section_heading"] is None


# --------------------------------------------------------------------------- rechunk


def test_rechunk_without_manual_edits(client):
    register(client)
    document = paste(client, "讲义", SECTIONS).json()

    response = client.post(
        f"/api/knowledge/documents/{document['id']}/rechunk",
        json={"chunk_mode": "parent-child", "revision": document["revision"]},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["chunk_mode"] == "parent-child"
    assert body["revision"] == 2
    detail = client.get(f"/api/knowledge/documents/{document['id']}").json()
    assert [section["section_heading"] for section in detail["sections"]] == [
        "一、现金流量表",
        "二、资产负债表",
    ]


def test_rechunk_keeps_the_index_in_step_with_the_chunks(client):
    register(client)
    document = paste(client, "讲义", SECTIONS).json()
    client.post(
        f"/api/knowledge/documents/{document['id']}/rechunk",
        json={"chunk_mode": "parent-child", "revision": document["revision"]},
    )

    detail = client.get(f"/api/knowledge/documents/{document['id']}").json()
    assert search(client, "现金流量表").json()["hits"]
    assert search(client, "资产负债表").json()["hits"]
    assert len(detail["chunks"]) == detail["chunk_count"]


def test_rechunk_rejects_a_stale_revision(client):
    register(client)
    document = paste(client, "讲义", SECTIONS).json()

    response = client.post(
        f"/api/knowledge/documents/{document['id']}/rechunk",
        json={"chunk_mode": "parent-child", "revision": document["revision"] + 5},
    )

    assert response.status_code == 409
    assert client.get(f"/api/knowledge/documents/{document['id']}").json()["chunk_mode"] == "auto"


def test_rechunk_rejects_an_unknown_mode(client):
    register(client)
    document = paste(client, "讲义", SECTIONS).json()

    response = client.post(
        f"/api/knowledge/documents/{document['id']}/rechunk",
        json={"chunk_mode": "semantic", "revision": document["revision"]},
    )

    assert response.status_code == 422
    assert client.get(f"/api/knowledge/documents/{document['id']}").json()["revision"] == 1


def test_rechunk_of_another_users_document_is_not_found(client):
    register(client, email="a@example.com")
    document = paste(client, "A 的讲义", SECTIONS).json()
    client.post("/api/auth/logout")

    register(client, email="b@example.com")
    response = client.post(
        f"/api/knowledge/documents/{document['id']}/rechunk",
        json={"chunk_mode": "parent-child", "revision": 1},
    )

    assert response.status_code == 404


def test_rechunk_requires_auth(client):
    assert (
        client.post(
            "/api/knowledge/documents/1/rechunk",
            json={"chunk_mode": "auto", "revision": 1},
        ).status_code
        == 401
    )


def test_delete_account_removes_knowledge_fts_rows(client):
    register(client)
    assert paste(client, "讲义", "英语四级阅读主旨题解题技巧").status_code == 201
    with SessionLocal() as db:
        before = db.execute(text(f"SELECT count(*) FROM {FTS_TABLE}")).scalar()
    assert before and before > 0

    response = client.request(
        "DELETE", "/api/auth/me", json={"password": "Password123"}
    )
    assert response.status_code == 200
    with SessionLocal() as db:
        after = db.execute(text(f"SELECT count(*) FROM {FTS_TABLE}")).scalar()
    assert after == 0
