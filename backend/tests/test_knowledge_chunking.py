"""Chunking strategies: automatic, parent-child sections and named presets."""

import re

import pytest

from app.services.knowledge import (
    CHUNK_MAX,
    CHUNK_OVERLAP,
    CHUNK_PRESETS,
    KnowledgeError,
    build_chunks,
    chunk_text,
    parse_sections,
    resolve_mode,
    restore_body,
    split_prefix,
)

HEADING_MAX = 60
_HEADING = re.compile(r"^#{1,6}\s+(.*)$")

SAMPLE = """# Python 二级备考讲义

## 一、考试结构

全国计算机等级考试二级 Python 语言程序设计科目，上机考试，时长 120 分钟。

### 1.1 公共基础知识

公共基础知识占 10 分，考点固定，性价比高。

## 二、字符串操作

字符串是不可变类型，用单引号、双引号或三引号表示。

s.upper() 把字符串转成大写，s.lower() 转成小写。
"""


def legacy_chunk_text(title: str, text_value: str) -> list[str]:
    """The automatic chunker as it was before chunking control existed.

    Kept verbatim so the "auto mode is unchanged" guarantee is checked against
    real output rather than against itself.
    """

    def split_long(piece: str) -> list[str]:
        slices = []
        start = 0
        while start < len(piece):
            slices.append(piece[start : start + CHUNK_MAX])
            if start + CHUNK_MAX >= len(piece):
                break
            start += CHUNK_MAX - CHUNK_OVERLAP
        return slices

    blocks: list[tuple[str, str]] = []
    heading = ""
    for paragraph in re.split(r"\n\s*\n", text_value):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        match = _HEADING.match(paragraph.split("\n", 1)[0].strip())
        if match:
            heading = match.group(1).strip()[:HEADING_MAX]
        pieces = split_long(paragraph) if len(paragraph) > CHUNK_MAX else [paragraph]
        blocks.extend((heading, piece) for piece in pieces)

    chunks: list[str] = []
    buffer: list[tuple[str, str]] = []
    buffered = 0

    def flush() -> None:
        nonlocal buffer, buffered
        if not buffer:
            return
        body = "\n\n".join(piece for _, piece in buffer)
        label = f"{title} › {buffer[0][0]}" if buffer[0][0] else title
        chunks.append(f"【{label}】\n{body}")
        tail = body[-CHUNK_OVERLAP:].lstrip() if CHUNK_OVERLAP else ""
        last_heading = buffer[-1][0]
        buffer = [(last_heading, tail)] if tail else []
        buffered = len(tail)

    for block_heading, piece in blocks:
        addition = len(piece) + (2 if buffer else 0)
        if buffer and buffered + addition > CHUNK_MAX:
            flush()
            addition = len(piece) + (2 if buffer else 0)
        buffer.append((block_heading, piece))
        buffered += addition
        if buffered >= 400:
            flush()

    flush()
    return chunks


# --------------------------------------------------------------------------- modes


def test_auto_mode_output_is_unchanged():
    body = "\n\n".join(f"第 {i} 段关于现金流量表的内容" for i in range(40))

    assert chunk_text("讲义", body) == legacy_chunk_text("讲义", body)


def test_auto_mode_ignores_a_preset_argument():
    body = "\n\n".join(f"第 {i} 段内容" for i in range(40))

    assert build_chunks("讲义", body, "auto", "fine") == [
        {"content": content, "section_index": None, "section_heading": None}
        for content in legacy_chunk_text("讲义", body)
    ]


def test_resolve_mode_defaults_to_auto():
    assert resolve_mode(None, None) == ("auto", None)
    assert resolve_mode("custom", "fine") == ("custom", "fine")
    assert resolve_mode("parent-child", None) == ("parent-child", "standard")


def test_resolve_mode_rejects_unknown_mode():
    with pytest.raises(KnowledgeError) as excinfo:
        resolve_mode("semantic", None)
    assert excinfo.value.status_code == 422


def test_resolve_mode_rejects_unknown_preset():
    with pytest.raises(KnowledgeError) as excinfo:
        resolve_mode("custom", "huge")
    assert excinfo.value.status_code == 422


def test_custom_mode_requires_a_preset():
    with pytest.raises(KnowledgeError) as excinfo:
        resolve_mode("custom", None)
    assert excinfo.value.status_code == 422


# --------------------------------------------------------------------------- sections


def test_every_heading_opens_a_section():
    sections = parse_sections(SAMPLE)

    assert [heading for heading, _ in sections] == [
        "一、考试结构",
        "1.1 公共基础知识",
        "二、字符串操作",
    ]


def test_a_heading_without_body_makes_no_section():
    sections = parse_sections("# 标题\n\n## 有正文\n\n正文内容。\n")

    assert [heading for heading, _ in sections] == ["有正文"]


def test_text_before_the_first_heading_is_kept():
    sections = parse_sections("前言内容。\n\n## 第一章\n\n正文。\n")

    assert sections[0] == ("", "前言内容。")
    assert sections[1][0] == "第一章"


def test_deeper_headings_stay_inside_the_section_body():
    sections = parse_sections("## 章\n\n正文。\n\n#### 段内小标题\n\n更多正文。\n")

    assert len(sections) == 1
    assert "#### 段内小标题" in sections[0][1]


def test_a_document_without_headings_falls_back_to_fixed_windows():
    body = "字" * 2600

    sections = parse_sections(body)

    assert [heading for heading, _ in sections] == ["", "", ""]
    assert [len(body_part) for _, body_part in sections] == [1200, 1200, 200]


def test_headings_without_any_body_fall_back_to_fixed_windows():
    sections = parse_sections("# 一\n\n# 二\n\n# 三\n")

    assert len(sections) == 1
    assert sections[0][0] == ""


def test_parent_child_chunks_carry_their_section():
    rows = build_chunks("讲义", SAMPLE, "parent-child")

    assert {row["section_index"] for row in rows} == {0, 1, 2}
    assert rows[0]["section_heading"] == "一、考试结构"
    assert rows[0]["content"].startswith("【讲义 › 一、考试结构】")


def test_parent_child_never_emits_the_heading_line_as_body():
    rows = build_chunks("讲义", SAMPLE, "parent-child")

    for row in rows:
        _, body = split_prefix(row["content"])
        assert not body.lstrip().startswith("#")


# --------------------------------------------------------------------------- presets


@pytest.mark.parametrize("preset", sorted(CHUNK_PRESETS))
def test_preset_chunks_respect_their_limit_and_overlap(preset):
    params = CHUNK_PRESETS[preset]
    body = "\n\n".join("段落内容" * 40 for _ in range(12))

    contents = [row["content"] for row in build_chunks("讲义", body, "custom", preset)]

    prefix = "【讲义】\n"
    for content in contents:
        _, chunk_body = split_prefix(content)
        assert len(chunk_body) <= params["max"]
        assert content.startswith(prefix)


def test_fine_preset_keeps_60_characters_of_overlap():
    body = "字" * 1000

    contents = [row["content"] for row in build_chunks("讲义", body, "custom", "fine")]

    assert len(contents) >= 3
    first_body = split_prefix(contents[0])[1]
    assert first_body[-60:].lstrip() in split_prefix(contents[1])[1]


def test_coarse_preset_produces_fewer_chunks_than_fine():
    body = "\n\n".join("段落内容" * 40 for _ in range(12))

    fine = build_chunks("讲义", body, "custom", "fine")
    coarse = build_chunks("讲义", body, "custom", "coarse")

    assert len(coarse) < len(fine)


def test_parent_child_preset_applies_inside_each_section():
    body = "## 章\n\n" + ("字" * 900) + "\n\n## 章二\n\n" + ("字" * 900)

    rows = build_chunks("讲义", body, "parent-child", "coarse")

    assert {row["section_index"] for row in rows} == {0, 1}
    for row in rows:
        assert len(split_prefix(row["content"])[1]) <= CHUNK_PRESETS["coarse"]["max"]


# --------------------------------------------------------------------------- body restore


def test_restore_body_strips_prefixes_and_keeps_order():
    chunks = ["【讲义 › 第一章】\n第一段。", "【讲义 › 第二章】\n第二段。"]

    assert restore_body(chunks) == "第一段。\n\n第二段。"


def test_restore_body_keeps_a_chunk_whose_prefix_is_malformed():
    assert restore_body(["没有前缀的正文"]) == "没有前缀的正文"


def test_split_prefix_returns_label_and_body():
    assert split_prefix("【讲义 › 第一章】\n正文。") == ("讲义 › 第一章", "正文。")


def test_build_chunks_returns_nothing_for_blank_input():
    assert build_chunks("讲义", "   \n\n ", "auto") == []
