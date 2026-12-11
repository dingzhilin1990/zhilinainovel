"""小说项目、角色、伏笔相关接口。"""

from fastapi import APIRouter, HTTPException

from src.api.schemas import (
    BootstrapRequest,
    CharacterIn,
    ForeshadowIn,
    NovelCreate,
    NovelUpdate,
    PayForeshadowRequest,
)
from src.core import context as ctx_mod
from src.core import genres, pipeline
from src.database import repo

router = APIRouter(prefix="/api", tags=["novels"])


def _novel_or_404(novel_id: int) -> dict:
    novel = repo.get_novel(novel_id)
    if not novel:
        raise HTTPException(status_code=404, detail=f"小说 {novel_id} 不存在")
    return novel


# ---------------------------------------------------------------- 题材


@router.get("/genres")
def list_genres():
    return {
        "genres": [
            {"name": name, "structure": info["structure"], "elements": info["elements"], "tone": info.get("tone", "")}
            for name, info in genres.GENRE_GENES.items()
        ]
    }


# ---------------------------------------------------------------- 项目


@router.post("/novels")
def create_novel(req: NovelCreate):
    length = req.length or "中篇"
    novel = repo.create_novel(
        title=req.title.strip() or "未命名小说",
        genre=req.genre or genres.DEFAULT_GENRE,
        theme=req.theme,
        length=length,
        target_chapters=req.target_chapters or genres.default_chapters(length),
        words_per_chapter=req.words_per_chapter or genres.default_words(length),
    )
    return novel


@router.get("/novels")
def list_novels(limit: int = 50):
    return {"items": repo.list_novels(limit)}


@router.get("/novels/{novel_id}")
def get_novel(novel_id: int):
    novel = _novel_or_404(novel_id)
    novel["state"] = repo.get_state(novel_id)
    return novel


@router.patch("/novels/{novel_id}")
def update_novel(novel_id: int, req: NovelUpdate):
    _novel_or_404(novel_id)
    updated = repo.update_novel(novel_id, **req.model_dump(exclude_none=True))
    return updated


@router.delete("/novels/{novel_id}")
def delete_novel(novel_id: int):
    if not repo.delete_novel(novel_id):
        raise HTTPException(status_code=404, detail="小说不存在")
    return {"deleted": novel_id}


@router.get("/novels/{novel_id}/usage")
def novel_usage(novel_id: int):
    return repo.usage_stats(novel_id)


@router.get("/novels/{novel_id}/state")
def novel_state(novel_id: int):
    _novel_or_404(novel_id)
    return repo.get_state(novel_id)


@router.get("/novels/{novel_id}/overview")
def novel_overview(novel_id: int):
    """工作台聚合数据：进度、待办、到期伏笔、近七日产出。"""
    _novel_or_404(novel_id)
    return repo.novel_overview(novel_id)


@router.get("/novels/{novel_id}/search")
def search_novel(novel_id: int, q: str, limit: int = 30):
    """在正文里全文检索，返回带上下文的片段。"""
    _novel_or_404(novel_id)
    if not q.strip():
        raise HTTPException(status_code=400, detail="搜索词不能为空")
    return {"keyword": q, "items": repo.search_chapters(novel_id, q, limit=limit)}


# ---------------------------------------------------------------- 设定生成


@router.post("/novels/{novel_id}/bootstrap")
def bootstrap(novel_id: int, req: BootstrapRequest = BootstrapRequest()):
    """生成世界观/文风/角色/伏笔 + 首批章节细纲。耗时较长（约 1 分钟）。"""
    _novel_or_404(novel_id)
    result = pipeline.bootstrap(novel_id, batch=req.batch)
    return {
        "novel": result["novel"],
        "characters": result["characters"],
        "foreshadows": result["foreshadows"],
        "chapters": result["chapters"],
    }


@router.get("/novels/{novel_id}/context/{chapter_num}")
def preview_context(novel_id: int, chapter_num: int):
    """查看第 N 章生成时实际注入给模型的上下文（排查"AI 为什么忘了"用）。"""
    _novel_or_404(novel_id)
    story = ctx_mod.build_context(novel_id, chapter_num)
    return {
        "stats": story.stats(),
        "text": story.render(),
        "blocks": {
            "bible": story.bible_block(),
            "due_foreshadows": story.due_block(),
            "characters": story.character_block(),
            "foreshadows": story.foreshadow_block(),
            "assets": story.asset_block(),
            "summary": story.summary_block(),
            "prev_chapters": story.prev_block(),
        },
    }


# ---------------------------------------------------------------- 角色


@router.get("/novels/{novel_id}/characters")
def list_characters(novel_id: int):
    _novel_or_404(novel_id)
    return {"items": repo.list_characters(novel_id)}


@router.post("/novels/{novel_id}/characters")
def upsert_character(novel_id: int, req: CharacterIn):
    _novel_or_404(novel_id)
    return repo.upsert_character(novel_id, req.model_dump())


@router.delete("/characters/{character_id}")
def delete_character(character_id: int):
    if not repo.delete_character(character_id):
        raise HTTPException(status_code=404, detail="角色不存在")
    return {"deleted": character_id}


# ---------------------------------------------------------------- 伏笔


@router.get("/novels/{novel_id}/foreshadows")
def list_foreshadows(novel_id: int, open_only: bool = False):
    _novel_or_404(novel_id)
    return {"items": repo.list_foreshadows(novel_id, open_only=open_only)}


@router.post("/novels/{novel_id}/foreshadows")
def upsert_foreshadow(novel_id: int, req: ForeshadowIn):
    _novel_or_404(novel_id)
    return repo.upsert_foreshadow(novel_id, req.model_dump())


@router.post("/novels/{novel_id}/foreshadows/{foreshadow_id}/pay")
def pay_foreshadow(novel_id: int, foreshadow_id: int, req: PayForeshadowRequest = PayForeshadowRequest()):
    _novel_or_404(novel_id)
    items = {f["id"]: f for f in repo.list_foreshadows(novel_id)}
    target = items.get(foreshadow_id)
    if not target:
        raise HTTPException(status_code=404, detail="伏笔不存在")
    return repo.upsert_foreshadow(
        novel_id, {"id": foreshadow_id, "title": target["title"], "status": "paid", "resolution": req.resolution}
    )


@router.delete("/foreshadows/{foreshadow_id}")
def delete_foreshadow(foreshadow_id: int):
    if not repo.delete_foreshadow(foreshadow_id):
        raise HTTPException(status_code=404, detail="伏笔不存在")
    return {"deleted": foreshadow_id}


# ---------------------------------------------------------------- 金句


@router.get("/golden-sentences")
def golden_sentences(genre: str = "", limit: int = 50):
    return {"items": repo.list_golden_sentences(genre or None, limit)}


# ---------------------------------------------------------------- 剧情多线推演


@router.post("/novels/{novel_id}/fork")
def fork_branches(novel_id: int, num: int, count: int = 3):
    """给某章推演几条互斥走向（不改正文）。"""
    _novel_or_404(novel_id)
    try:
        return pipeline.fork_branches(novel_id, num, count)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/novels/{novel_id}/branches")
def list_branches(novel_id: int, num: int):
    _novel_or_404(novel_id)
    return {"num": num, "branches": repo.list_branches(novel_id, num)}


@router.post("/novels/{novel_id}/branches/{branch_id}/adopt")
def adopt_branch(novel_id: int, branch_id: int, num: int):
    """把一条走向写入本章细纲（beat / hook）。"""
    _novel_or_404(novel_id)
    try:
        return pipeline.adopt_branch(novel_id, num, branch_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
