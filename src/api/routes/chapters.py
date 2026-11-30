"""章节：细纲规划、正文生成（含流式）、定稿归档、审校。"""

import json

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from src.api.schemas import ChapterPlanRequest, ChapterUpdate, ChapterWriteRequest, FinalizeRequest, ReviewRequest
from src.core import pipeline
from src.database import repo

router = APIRouter(prefix="/api/novels/{novel_id}", tags=["chapters"])


def _check(novel_id: int) -> dict:
    novel = repo.get_novel(novel_id)
    if not novel:
        raise HTTPException(status_code=404, detail=f"小说 {novel_id} 不存在")
    return novel


@router.get("/chapters")
def list_chapters(novel_id: int, with_content: bool = False):
    _check(novel_id)
    return {"items": repo.list_chapters(novel_id, with_content=with_content)}


@router.post("/chapters/plan")
def plan_chapters(novel_id: int, req: ChapterPlanRequest):
    """续规划章节细纲（每次最多 20 章）。"""
    _check(novel_id)
    return pipeline.plan_chapters(novel_id, req.start, req.count)


@router.get("/chapters/{num}")
def get_chapter(novel_id: int, num: int):
    _check(novel_id)
    chapter = repo.get_chapter(novel_id, num)
    if not chapter:
        raise HTTPException(status_code=404, detail=f"第 {num} 章不存在")
    return chapter


@router.put("/chapters/{num}")
def save_chapter(novel_id: int, num: int, req: ChapterUpdate):
    _check(novel_id)
    fields = req.model_dump(exclude_none=True)
    if "content" in fields and "status" not in fields:
        fields["status"] = "draft"
    # 覆盖前留档：手改也是一种"覆盖"
    if "content" in fields:
        existing = repo.get_chapter(novel_id, num)
        if existing and (existing.get("content") or "").strip():
            repo.snapshot_chapter(novel_id, num, source="manual")
    return repo.upsert_chapter(novel_id, num, **fields)


@router.get("/chapters/{num}/versions")
def list_versions(novel_id: int, num: int, limit: int = 20):
    """章节历史版本列表（不含正文，避免响应过大）。"""
    _check(novel_id)
    return {"items": repo.list_versions(novel_id, num, limit=limit)}


@router.get("/versions/{version_id}")
def get_version(novel_id: int, version_id: int):
    _check(novel_id)
    version = repo.get_version(version_id)
    if not version or version["novel_id"] != novel_id:
        raise HTTPException(status_code=404, detail="版本不存在")
    return version


@router.post("/versions/{version_id}/restore")
def restore_version(novel_id: int, version_id: int):
    """回滚正文到某个历史版本。回滚前会把当前正文再存一份。"""
    _check(novel_id)
    try:
        return repo.restore_version(novel_id, version_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.delete("/chapters/{num}")
def delete_chapter(novel_id: int, num: int):
    _check(novel_id)
    if not repo.delete_chapter(novel_id, num):
        raise HTTPException(status_code=404, detail="章节不存在")
    return {"deleted": num}


@router.post("/chapters/{num}/write")
def write_chapter(novel_id: int, num: int, req: ChapterWriteRequest = ChapterWriteRequest()):
    """生成正文。stream=true 时返回 SSE，便于前端边写边看。"""
    _check(novel_id)

    if not req.stream:
        content = pipeline.write_chapter(
            novel_id,
            num,
            instruction=req.instruction,
            stream=False,
            mode=req.mode,
            feedback=req.feedback,
            extra_words=req.extra_words,
        )
        chapter = repo.get_chapter(novel_id, num)
        return {"content": content, "chapter": chapter}

    def event_stream():
        try:
            for piece in pipeline.write_chapter(
                novel_id,
                num,
                instruction=req.instruction,
                stream=True,
                mode=req.mode,
                feedback=req.feedback,
                extra_words=req.extra_words,
            ):
                yield f"data: {json.dumps({'delta': piece}, ensure_ascii=False)}\n\n"
            chapter = repo.get_chapter(novel_id, num)
            yield f"data: {json.dumps({'done': True, 'word_count': chapter.get('word_count') if chapter else 0}, ensure_ascii=False)}\n\n"
        except Exception as exc:  # noqa: BLE001 - 已开始推流，只能通过事件报错
            yield f"data: {json.dumps({'error': str(exc)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/chapters/{num}/finalize")
def finalize_chapter(novel_id: int, num: int, req: FinalizeRequest = FinalizeRequest()):
    """定稿：提取摘要/角色变化/伏笔，写回记忆并更新滚动前情。"""
    _check(novel_id)
    return pipeline.finalize_chapter(novel_id, num, use_ai=req.use_ai)


@router.post("/review")
def review(novel_id: int, req: ReviewRequest = ReviewRequest()):
    """一致性审校。"""
    _check(novel_id)
    return pipeline.review(novel_id, req.from_num, req.to_num, req.max_chapters)
