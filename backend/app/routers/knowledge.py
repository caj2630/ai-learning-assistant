"""Knowledge base routes: import (upload / paste), list, detail, delete, search."""

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.orm import Session as OrmSession

from ..config import get_settings
from ..db import get_db
from ..deps import get_current_user
from ..limiter import KB_SEARCH_LIMIT, KB_UPLOAD_LIMIT, limiter
from ..models import KnowledgeChunk, KnowledgeDocument, User
from ..schemas import (
    ChunkEditIn,
    ChunkMergeIn,
    ChunkSplitIn,
    KnowledgeChunkOut,
    KnowledgeDetailOut,
    KnowledgeDocumentOut,
    KnowledgeSearchIn,
    KnowledgeSearchOut,
    KnowledgeSectionOut,
    KnowledgeTextIn,
    RechunkIn,
)
from ..services.knowledge import (
    KnowledgeError,
    clean_text,
    create_document,
    delete_document,
    edit_chunk,
    ensure_supported,
    extract_text,
    merge_chunks,
    rechunk_document,
    sanitize_title,
    search,
    split_chunk,
)

router = APIRouter(tags=["knowledge"])
settings = get_settings()

READ_CHUNK = 64 * 1024


def _read_limited(file: UploadFile) -> bytes:
    """Read an upload, aborting with 413 as soon as it exceeds the size cap.

    Runs in the sync endpoint's threadpool, so the blocking read never stalls
    the event loop.
    """
    limit = settings.kb_max_file_bytes
    buffer = bytearray()
    while True:
        chunk = file.file.read(READ_CHUNK)
        if not chunk:
            break
        buffer.extend(chunk)
        if len(buffer) > limit:
            raise HTTPException(
                status_code=413,
                detail=f"文件大小超过上限 {limit} 字节",
            )
    return bytes(buffer)

def _http(exc: KnowledgeError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.post(
    "/knowledge/documents",
    response_model=KnowledgeDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(KB_UPLOAD_LIMIT)
def upload_document(
    request: Request,
    file: UploadFile = File(...),
    chunk_mode: str | None = Form(default=None),
    chunk_preset: str | None = Form(default=None),
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> KnowledgeDocument:
    filename = file.filename or "未命名文档"
    try:
        # Reject unsupported types before reading the body.
        ensure_supported(filename)
        data = _read_limited(file)
        body = extract_text(filename, data)
        return create_document(
            db,
            user,
            title=sanitize_title(filename),
            body=body,
            source_type="upload",
            filename=sanitize_title(filename),
            chunk_mode=chunk_mode,
            chunk_preset=chunk_preset,
        )
    except KnowledgeError as exc:
        raise _http(exc) from exc


@router.post(
    "/knowledge/documents/text",
    response_model=KnowledgeDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(KB_UPLOAD_LIMIT)
def create_text_document(
    request: Request,
    payload: KnowledgeTextIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> KnowledgeDocument:
    try:
        return create_document(
            db,
            user,
            title=clean_text(payload.title) or "未命名文档",
            body=payload.content,
            source_type="paste",
            chunk_mode=payload.chunk_mode,
            chunk_preset=payload.chunk_preset,
        )
    except KnowledgeError as exc:
        raise _http(exc) from exc


@router.get("/knowledge/documents", response_model=list[KnowledgeDocumentOut])
def list_documents(
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> list[KnowledgeDocument]:
    return list(
        db.scalars(
            select(KnowledgeDocument)
            .where(KnowledgeDocument.user_id == user.id)
            .order_by(KnowledgeDocument.created_at.desc(), KnowledgeDocument.id.desc())
        ).all()
    )


@router.get("/knowledge/documents/{document_id}", response_model=KnowledgeDetailOut)
def get_document(
    document_id: int,
    chunk_limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> KnowledgeDetailOut:
    document = db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.id == document_id,
            KnowledgeDocument.user_id == user.id,
        )
    )
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文档不存在")

    chunks = db.scalars(
        select(KnowledgeChunk)
        .where(
            KnowledgeChunk.document_id == document.id,
            KnowledgeChunk.user_id == user.id,
        )
        .order_by(KnowledgeChunk.chunk_index)
        .limit(chunk_limit)
    ).all()

    chunk_models = [KnowledgeChunkOut.model_validate(chunk) for chunk in chunks]
    sections: list[KnowledgeSectionOut] = []
    if document.chunk_mode == "parent-child":
        grouped: dict[int, KnowledgeSectionOut] = {}
        for chunk in chunk_models:
            if chunk.section_index is None:
                continue
            section = grouped.get(chunk.section_index)
            if section is None:
                section = KnowledgeSectionOut(
                    section_index=chunk.section_index,
                    section_heading=chunk.section_heading,
                )
                grouped[chunk.section_index] = section
                sections.append(section)
            section.chunks.append(chunk)

    return KnowledgeDetailOut(
        **KnowledgeDocumentOut.model_validate(document).model_dump(),
        chunks=chunk_models,
        sections=sections,
    )


@router.patch(
    "/knowledge/documents/{document_id}/chunks/{chunk_index}",
    response_model=KnowledgeDocumentOut,
)
def patch_chunk(
    document_id: int,
    chunk_index: int,
    payload: ChunkEditIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> KnowledgeDocument:
    try:
        return edit_chunk(
            db, user, document_id, chunk_index, payload.content, payload.revision
        )
    except KnowledgeError as exc:
        raise _http(exc) from exc


@router.post(
    "/knowledge/documents/{document_id}/chunks/{chunk_index}/split",
    response_model=KnowledgeDocumentOut,
)
def split_document_chunk(
    document_id: int,
    chunk_index: int,
    payload: ChunkSplitIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> KnowledgeDocument:
    try:
        return split_chunk(
            db, user, document_id, chunk_index, payload.position, payload.revision
        )
    except KnowledgeError as exc:
        raise _http(exc) from exc


@router.post(
    "/knowledge/documents/{document_id}/chunks/merge",
    response_model=KnowledgeDocumentOut,
)
def merge_document_chunks(
    document_id: int,
    payload: ChunkMergeIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> KnowledgeDocument:
    try:
        return merge_chunks(
            db,
            user,
            document_id,
            payload.left_index,
            payload.right_index,
            payload.revision,
        )
    except KnowledgeError as exc:
        raise _http(exc) from exc


@router.post(
    "/knowledge/documents/{document_id}/rechunk",
    response_model=KnowledgeDocumentOut,
)
def rechunk(
    document_id: int,
    payload: RechunkIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> KnowledgeDocument:
    try:
        return rechunk_document(
            db,
            user,
            document_id,
            payload.chunk_mode,
            payload.chunk_preset,
            payload.revision,
            payload.confirm_discard_edits,
        )
    except KnowledgeError as exc:
        raise _http(exc) from exc


@router.delete(
    "/knowledge/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT
)
def remove_document(
    document_id: int,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> Response:
    try:
        delete_document(db, user, document_id)
    except KnowledgeError as exc:
        raise _http(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/knowledge/search", response_model=KnowledgeSearchOut)
@limiter.limit(KB_SEARCH_LIMIT)
def search_knowledge(
    request: Request,
    payload: KnowledgeSearchIn,
    user: User = Depends(get_current_user),
    db: OrmSession = Depends(get_db),
) -> KnowledgeSearchOut:
    top_k = settings.kb_search_top_k if payload.top_k is None else payload.top_k
    if not 1 <= top_k <= settings.kb_search_top_k_max:
        raise HTTPException(
            status_code=422,
            detail=f"top_k 需在 1 到 {settings.kb_search_top_k_max} 之间",
        )

    hits = search(db, user, payload.query, top_k, payload.document_ids)
    return KnowledgeSearchOut(query=payload.query, hits=hits)
