from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from app.core.admin_audit import record_audit
from app.models import KnowledgePoint, Word
from app.routers.admin_library import (
    Cursor, Db, Id, Limit, Owner, _apply_changes, _import_error, _import_result, _page,
    cursor_id, export_resource, parse_import_items,
)
from app.schemas.admin_library import KnowledgeImportItem, KnowledgePatch, LibraryImport, WordImportItem, WordPatch
from app.services.library import field_diff, lock_resource_write

router = APIRouter(prefix="/admin", tags=["admin"])
Search = Annotated[str | None, Query(max_length=200)]
LabelFilter = Annotated[str | None, Query(max_length=32)]


def _search(stmt, q, *columns):
    if q and q.strip():
        stmt = stmt.where(or_(*(column.icontains(q.strip(), autoescape=True) for column in columns)))
    return stmt


def _word_query(level, q):
    stmt = select(Word)
    if level is not None:
        stmt = stmt.where(Word.level == level)
    return _search(stmt, q, Word.headword, Word.phonetic)


def _word_view(row):
    return {
        "id": row.id, "headword": row.headword, "phonetic": row.phonetic, "definitions": row.definitions,
        "example": row.example, "collocations": row.collocations, "confusions": row.confusions, "level": row.level,
    }


async def _commit(db):
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "resource_write_conflict") from None


@router.get("/words")
async def list_words(owner: Owner, db: Db, level: LabelFilter = None, q: Search = None, cursor: Cursor = None, limit: Limit = 20):
    rows, next_cursor = await _page(db, _word_query(level, q), Word.id, cursor, limit)
    return {"items": [_word_view(row) for row in rows], "nextCursor": next_cursor}


@router.get("/words/export")
async def export_words(request: Request, owner: Owner, db: Db, level: LabelFilter = None, q: Search = None):
    return await export_resource(db, _word_query(level, q), Word.id, lambda result: _word_view(result[0]),
                                 "words", request, owner, "word.export", "word", bool(level or q))


@router.get("/words/{item_id}")
async def word_detail(item_id: Id, owner: Owner, db: Db):
    row = await db.get(Word, item_id)
    if row is None:
        raise HTTPException(404, "word_not_found")
    return _word_view(row)


@router.patch("/words/{item_id}")
async def patch_word(item_id: Id, body: WordPatch, request: Request, owner: Owner, db: Db):
    await lock_resource_write(db, Word, 2)
    row = await db.get(Word, item_id)
    if row is None:
        raise HTTPException(404, "word_not_found")
    diff = field_diff(row, body.model_dump(exclude_unset=True))
    if not diff:
        raise HTTPException(422, "library_empty_diff")
    before = _word_view(row)
    _apply_changes(row, diff)
    after = _word_view(row)
    record_audit(db, request, owner, "word.patch", "word", row.id, before=before, after=after)
    await _commit(db)
    return after


def _duplicates(items, key):
    seen = set()
    errors = []
    for index, item in items:
        value = getattr(item, key)
        if value in seen:
            errors.append({"index": index, "code": "duplicate_import_item"})
        seen.add(value)
    return errors


async def _flush_import(db):
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        return _import_error(409, "library_import_conflict", [{"code": "resource_write_conflict"}])
    return None


@router.post("/words/import")
async def import_words(body: LibraryImport, request: Request, owner: Owner, db: Db):
    items, errors = parse_import_items(body, WordImportItem)
    if errors:
        return _import_error(422, "invalid_import_items", errors)
    if errors := _duplicates(items, "headword"):
        return _import_error(409, "library_import_conflict", errors)
    if not body.dry_run:
        await lock_resource_write(db, Word, 2)
    existing = {row.headword: row for row in (await db.scalars(select(Word).where(
        Word.headword.in_([item.headword for _, item in items]),
    ))).all()}
    changes = []
    for _, item in items:
        row = existing.get(item.headword)
        values = item.model_dump(exclude_unset=True, exclude={"id"})
        diff = field_diff(row, values) if row else values
        if diff:
            changes.append((row, diff))
    created = sum(row is None for row, _ in changes)
    result = _import_result(created, len(changes) - created, len(items) - len(changes))
    if body.dry_run or not changes:
        return result
    pending = []
    for row, diff in changes:
        before = _word_view(row) if row else None
        if row is None:
            row = Word(**diff)
            db.add(row)
        else:
            _apply_changes(row, diff)
        pending.append((row, before))
    if failure := await _flush_import(db):
        return failure
    for row, before in pending:
        record_audit(db, request, owner, "word.import", "word", row.id, before=before, after=_word_view(row))
    await db.commit()
    return result


def _knowledge_query(subject, q):
    parent = aliased(KnowledgePoint)
    stmt = select(KnowledgePoint, parent.code).outerjoin(parent, KnowledgePoint.parent_id == parent.id)
    if subject is not None:
        stmt = stmt.where(KnowledgePoint.subject == subject)
    return _search(stmt, q, KnowledgePoint.code, KnowledgePoint.name, KnowledgePoint.description)


def _knowledge_view(row, parent_code):
    return {"id": row.id, "subject": row.subject, "code": row.code, "name": row.name,
            "description": row.description, "parentId": row.parent_id, "parentCode": parent_code}


@router.get("/knowledge-points")
async def list_knowledge(owner: Owner, db: Db, subject: LabelFilter = None, q: Search = None, cursor: Cursor = None, limit: Limit = 20):
    stmt = _knowledge_query(subject, q)
    if cursor is not None:
        stmt = stmt.where(KnowledgePoint.id < cursor_id(cursor))
    rows = (await db.execute(stmt.order_by(KnowledgePoint.id.desc()).limit(limit + 1))).all()
    return {"items": [_knowledge_view(*row) for row in rows[:limit]],
            "nextCursor": str(rows[limit - 1][0].id) if len(rows) > limit else None}


@router.get("/knowledge-points/export")
async def export_knowledge(request: Request, owner: Owner, db: Db, subject: LabelFilter = None, q: Search = None):
    return await export_resource(db, _knowledge_query(subject, q), KnowledgePoint.id, lambda row: _knowledge_view(*row),
                                 "knowledge-points", request, owner, "knowledge_point.export", "knowledge_point", bool(subject or q))


@router.get("/knowledge-points/{item_id}")
async def knowledge_detail(item_id: Id, owner: Owner, db: Db):
    result = (await db.execute(_knowledge_query(None, None).where(KnowledgePoint.id == item_id))).one_or_none()
    if result is None:
        raise HTTPException(404, "knowledge_point_not_found")
    return _knowledge_view(*result)


async def _knowledge_graph(db):
    rows = (await db.scalars(select(KnowledgePoint))).all()
    by_id = {row.id: row.code for row in rows}
    return {row.code: row for row in rows}, {row.code: by_id.get(row.parent_id) for row in rows}


def _parent_error(code, parents):
    seen = set()
    while code is not None:
        if code in seen:
            return "knowledge_parent_cycle"
        seen.add(code)
        if code not in parents:
            return "knowledge_parent_not_found"
        code = parents[code]
    return None


@router.patch("/knowledge-points/{item_id}")
async def patch_knowledge(item_id: Id, body: KnowledgePatch, request: Request, owner: Owner, db: Db):
    await lock_resource_write(db, KnowledgePoint, 3)
    row = await db.get(KnowledgePoint, item_id)
    if row is None:
        raise HTTPException(404, "knowledge_point_not_found")
    by_code, parents = await _knowledge_graph(db)
    before = _knowledge_view(row, parents[row.code])
    values = body.model_dump(exclude_unset=True)
    parent_code = values.pop("parent_code", parents[row.code])
    parents[row.code] = parent_code
    if error := _parent_error(row.code, parents):
        raise HTTPException(409, error)
    values["parent_id"] = by_code[parent_code].id if parent_code is not None else None
    diff = field_diff(row, values)
    if not diff:
        raise HTTPException(422, "library_empty_diff")
    _apply_changes(row, diff)
    after = _knowledge_view(row, parent_code)
    record_audit(db, request, owner, "knowledge_point.patch", "knowledge_point", row.id, before=before, after=after)
    await _commit(db)
    return after


@router.post("/knowledge-points/import")
async def import_knowledge(body: LibraryImport, request: Request, owner: Owner, db: Db):
    items, errors = parse_import_items(body, KnowledgeImportItem)
    if errors:
        return _import_error(422, "invalid_import_items", errors)
    if errors := _duplicates(items, "code"):
        return _import_error(409, "library_import_conflict", errors)
    if not body.dry_run:
        await lock_resource_write(db, KnowledgePoint, 3)
    by_code, original_parents = await _knowledge_graph(db)
    parents = original_parents.copy()
    changes = []
    for index, item in items:
        row = by_code.get(item.code)
        if row is not None and item.subject != row.subject:
            errors.append({"index": index, "code": "knowledge_subject_conflict"})
        values = item.model_dump(exclude_unset=True, exclude={"id", "parent_id", "parent_code"})
        parent_code = item.parent_code if "parent_code" in item.model_fields_set else parents.get(item.code)
        parents[item.code] = parent_code
        diff = field_diff(row, values) if row else values
        if diff or parent_code != original_parents.get(item.code):
            changes.append((item.code, row, diff))
    for index, item in items:
        if error := _parent_error(item.code, parents):
            errors.append({"index": index, "code": error})
    if errors:
        return _import_error(409, "library_import_conflict", errors)
    created = sum(row is None for _, row, _ in changes)
    result = _import_result(created, len(changes) - created, len(items) - len(changes))
    if body.dry_run or not changes:
        return result
    pending = []
    for code, row, diff in changes:
        before = _knowledge_view(row, original_parents[code]) if row else None
        if row is None:
            row = by_code[code] = KnowledgePoint(**diff)
            db.add(row)
        else:
            _apply_changes(row, diff)
        pending.append((row, before))
    if failure := await _flush_import(db):
        return failure
    for row, before in pending:
        parent_code = parents[row.code]
        row.parent_id = by_code[parent_code].id if parent_code is not None else None
        record_audit(db, request, owner, "knowledge_point.import", "knowledge_point", row.id, before=before,
                     after=_knowledge_view(row, parent_code))
    await db.commit()
    return result
