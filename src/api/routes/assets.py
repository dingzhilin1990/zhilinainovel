"""故事资产 API —— 把导入/沉淀的结构化资产开放给界面与外部调用。

只读接口：分级大纲、人物关系、组织与成员、职业体系、故事记忆、
情节分析、情绪曲线、文风预设，以及「本章资产汇总」。
"""

from typing import Optional

from fastapi import APIRouter, HTTPException

from src.core import assets as A
from src.database import repo

router = APIRouter(prefix="/api/novels/{novel_id}/assets", tags=["assets"])


def _check(novel_id: int) -> None:
    if not repo.get_novel(novel_id):
        raise HTTPException(status_code=404, detail=f"小说 {novel_id} 不存在")


@router.get("/summary")
def summary(novel_id: int):
    _check(novel_id)
    return {"novel_id": novel_id, "available": A.available(), "counts": A.summary(novel_id)}


@router.get("/memories")
def memories(novel_id: int, q: str = "", chapter: int = 0, limit: int = 40):
    _check(novel_id)
    items = A.memories(novel_id, chapter, q, limit)
    return {"count": len(items), "items": items}


@router.get("/relationships")
def relationships(novel_id: int):
    _check(novel_id)
    items = A.relationships(novel_id)
    return {"count": len(items), "items": items}


@router.get("/organizations")
def organizations(novel_id: int):
    _check(novel_id)
    return {
        "organizations": A.organizations(novel_id),
        "members": A.org_members(novel_id),
    }


@router.get("/outlines")
def outlines(novel_id: int):
    _check(novel_id)
    items = A.outlines(novel_id)
    return {"count": len(items), "items": items}


@router.get("/careers")
def careers(novel_id: int):
    _check(novel_id)
    return {"careers": A.careers(novel_id), "character_careers": A.character_careers(novel_id)}


@router.get("/plot-analyses")
def plot_analyses(novel_id: int, chapter: int = 0, limit: int = 400):
    _check(novel_id)
    items = A.plot_analyses(novel_id, chapter or None, limit)
    return {"count": len(items), "items": items}


@router.get("/emotion-curve")
def emotion_curve(novel_id: int):
    _check(novel_id)
    items = A.emotion_curve(novel_id)
    return {"count": len(items), "items": items}


@router.get("/writing-styles")
def writing_styles(novel_id: int):
    _check(novel_id)
    items = A.writing_styles(novel_id)
    return {"count": len(items), "items": items}


@router.get("/context/{chapter_num}")
def chapter_assets(novel_id: int, chapter_num: int, memory_limit: int = 24):
    """第 N 章会用到的资产（与写作上下文装配同源），便于排查「AI 为什么忘了」。"""
    _check(novel_id)
    a = A.collect(novel_id, chapter_num, memory_limit)
    a["org_names"] = sorted(a.get("org_names") or [])
    return {"novel_id": novel_id, "chapter_num": chapter_num, "assets": a}
