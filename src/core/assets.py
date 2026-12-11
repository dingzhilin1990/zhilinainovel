"""故事资产读取层 —— 让导入的结构化资产真正参与创作，而不是躺在只读页里。

扩展表（分级大纲 / 人物关系 / 组织 / 职业 / 故事记忆 / 情节分析 / 文风）
由导入器写入，本模块把它们统一成「本章该知道的事实」供上下文装配、
API 与界面使用。

铁律：任何一张表缺失或坏掉都只返回空值，绝不让写作主流程崩掉。
"""

from __future__ import annotations

import json
import os
import sqlite3
from typing import Dict, Iterable, List, Optional

from src import config

TABLES = (
    "outlines", "relationships", "organizations", "org_members",
    "story_memories", "careers", "character_careers",
    "writing_styles", "plot_analyses",
)


def db_path() -> str:
    url = getattr(config, "DATABASE_URL", "") or ""
    if url.startswith("sqlite:///"):
        p = url.split("sqlite:///", 1)[1]
        if os.path.exists(p):
            return p
    for p in ("/app/data/zhilinainovel.db", "./data/zhilinainovel.db"):
        if os.path.exists(p):
            return p
    return url.split("sqlite:///", 1)[1] if url.startswith("sqlite:///") else "/app/data/zhilinainovel.db"


def _conn() -> sqlite3.Connection:
    c = sqlite3.connect(db_path(), timeout=8)
    c.row_factory = sqlite3.Row
    return c


def _rows(sql: str, params: Iterable = ()) -> List[dict]:
    try:
        c = _conn()
        try:
            return [dict(r) for r in c.execute(sql, tuple(params)).fetchall()]
        finally:
            c.close()
    except Exception:  # noqa: BLE001 - 表缺失/坏库一律降级
        return []


def _one(sql: str, params: Iterable = ()) -> dict:
    r = _rows(sql, params)
    return r[0] if r else {}


def available() -> List[str]:
    try:
        return [r["name"] for r in _rows(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN (" +
            ",".join("?" for _ in TABLES) + ")", TABLES
        )]
    except Exception:  # noqa: BLE001
        return []


def summary(novel_id: int) -> Dict[str, int]:
    out = {}
    for t in TABLES:
        out[t] = (_one(f"SELECT count(*) c FROM {t} WHERE novel_id=?", (novel_id,)) or {}).get("c", 0)
    return out


def organization_names(novel_id: int) -> set:
    return {
        (r.get("name") or "").strip()
        for r in _rows("SELECT name FROM organizations WHERE novel_id=?", (novel_id,))
        if (r.get("name") or "").strip()
    }


def memories(novel_id: int, chapter_num: int = 0, q: str = "", limit: int = 40) -> List[dict]:
    """按「本章附近 + 重要度」挑记忆；q 为关键词时做全文过滤。"""
    sql = "SELECT * FROM story_memories WHERE novel_id=?"
    params: list = [novel_id]
    if q:
        sql += " AND (content LIKE ? OR title LIKE ? OR full_context LIKE ?)"
        kw = f"%{q}%"
        params += [kw, kw, kw]
    elif chapter_num > 0:
        # 最近 5 章 + 更早的高重要度长记忆，避免只给眼前一章
        sql += " AND timeline BETWEEN ? AND ?"
        params += [max(1, chapter_num - 5), chapter_num]
    sql += " ORDER BY importance DESC, timeline ASC, id ASC LIMIT ?"
    params.append(max(1, min(int(limit or 40), 300)))
    return _rows(sql, params)


def relationships(novel_id: int) -> List[dict]:
    return _rows("SELECT * FROM relationships WHERE novel_id=? ORDER BY intimacy DESC", (novel_id,))


def organizations(novel_id: int) -> List[dict]:
    return _rows("SELECT * FROM organizations WHERE novel_id=?", (novel_id,))


def org_members(novel_id: int) -> List[dict]:
    return _rows("SELECT * FROM org_members WHERE novel_id=?", (novel_id,))


def careers(novel_id: int) -> List[dict]:
    return _rows("SELECT * FROM careers WHERE novel_id=?", (novel_id,))


def character_careers(novel_id: int) -> List[dict]:
    return _rows("SELECT * FROM character_careers WHERE novel_id=?", (novel_id,))


def outlines(novel_id: int) -> List[dict]:
    return _rows("SELECT * FROM outlines WHERE novel_id=? ORDER BY order_index", (novel_id,))


def outline_for(novel_id: int, num: int) -> dict:
    items = outlines(novel_id)
    for o in items:
        try:
            st = json.loads(o.get("structure") or "{}")
        except Exception:
            st = {}
        n = st.get("chapter_number") or o.get("order_index")
        try:
            if int(n) == int(num):
                return {"row": o, "structure": st}
        except (TypeError, ValueError):
            continue
    return {}


def plot_analyses(novel_id: int, chapter_num: Optional[int] = None, limit: int = 400) -> List[dict]:
    sql = "SELECT * FROM plot_analyses WHERE novel_id=?"
    params: list = [novel_id]
    if chapter_num:
        sql += " AND chapter_num=?"
        params.append(chapter_num)
    sql += " ORDER BY chapter_num, id LIMIT ?"
    params.append(limit)
    return _rows(sql, params)


def emotion_curve(novel_id: int) -> List[dict]:
    """给情绪曲线 / 审校页用：逐章冲突强度、情绪强度、阶段。"""
    rows = plot_analyses(novel_id)
    return [
        {
            "chapter_num": r.get("chapter_num") or 0,
            "plot_stage": r.get("plot_stage") or "",
            "conflict_level": r.get("conflict_level") or 0,
            "emotional_tone": r.get("emotional_tone") or "",
            "emotional_intensity": r.get("emotional_intensity") or 0,
        }
        for r in rows
    ]


def writing_styles(novel_id: int) -> List[dict]:
    """本书专属预设 + novel_id=0 的通用预设；专属排前面。"""
    return _rows(
        "SELECT * FROM writing_styles WHERE novel_id=? OR novel_id=0 "
        "ORDER BY novel_id DESC, order_index", (novel_id,)
    )


def collect(novel_id: int, chapter_num: int, memory_limit: int = 24) -> Dict[str, object]:
    """一次取齐本章要用的资产，供 StoryContext 使用。"""
    return {
        "memories": memories(novel_id, chapter_num, limit=memory_limit),
        "relations": relationships(novel_id),
        "organizations": organizations(novel_id),
        "org_members": org_members(novel_id),
        "careers": character_careers(novel_id),
        "outline": outline_for(novel_id, chapter_num),
        "plot": (plot_analyses(novel_id, chapter_num, limit=2) or [None])[0] or {},
        "styles": writing_styles(novel_id),
        "org_names": organization_names(novel_id),
    }
