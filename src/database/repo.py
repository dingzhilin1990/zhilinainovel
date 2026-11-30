"""数据访问层 —— 业务代码只通过这里读写数据库。"""

from __future__ import annotations

import re
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Iterable, List, Optional

from sqlalchemy import func

from src.database.models import (
    BranchPlan,
    Chapter,
    ChapterVersion,
    Character,
    ContinuationReport,
    Foreshadow,
    GeneTemplate,
    GoldenSentence,
    Material,
    Novel,
    RankingSnapshot,
    ScheduledTask,
    SchedulerState,
    StoryState,
    TaskRun,
    UsageLog,
)
from src.database.session import SessionLocal, init_db

_NOVEL_FIELDS = {
    "title",
    "genre",
    "theme",
    "length",
    "synopsis",
    "worldview",
    "style",
    "target_chapters",
    "words_per_chapter",
    "status",
}


@contextmanager
def session():
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def count_words(text: str) -> int:
    """中文按字符计，去掉空白。"""
    return len(re.sub(r"\s", "", text or ""))


# ---------------------------------------------------------------- Novel


def create_novel(**kwargs) -> dict:
    init_db()
    payload = {k: v for k, v in kwargs.items() if k in _NOVEL_FIELDS and v is not None}
    payload.setdefault("title", "未命名小说")
    with session() as db:
        novel = Novel(**payload)
        db.add(novel)
        db.flush()
        db.add(StoryState(novel_id=novel.id, rolling_summary="", last_chapter=0))
        return novel.to_dict(with_stats=True)


def get_novel(novel_id: int) -> Optional[dict]:
    init_db()
    with session() as db:
        novel = db.get(Novel, novel_id)
        return novel.to_dict(with_stats=True) if novel else None


def get_novel_model(novel_id: int) -> Optional[dict]:
    """返回不含 ORM 对象的快照，供上下文编排使用。"""
    return get_novel(novel_id)


def list_novels(limit: int = 50) -> List[dict]:
    init_db()
    with session() as db:
        rows = db.query(Novel).order_by(Novel.updated_at.desc()).limit(limit).all()
        return [n.to_dict(with_stats=True) for n in rows]


def update_novel(novel_id: int, **fields) -> Optional[dict]:
    init_db()
    payload = {k: v for k, v in fields.items() if k in _NOVEL_FIELDS and v is not None}
    with session() as db:
        novel = db.get(Novel, novel_id)
        if not novel:
            return None
        for key, value in payload.items():
            setattr(novel, key, value)
        novel.updated_at = datetime.utcnow()
        db.flush()
        return novel.to_dict(with_stats=True)


def delete_novel(novel_id: int) -> bool:
    init_db()
    with session() as db:
        novel = db.get(Novel, novel_id)
        if not novel:
            return False
        db.delete(novel)
        return True


def touch_novel(novel_id: int) -> None:
    with session() as db:
        novel = db.get(Novel, novel_id)
        if novel:
            novel.updated_at = datetime.utcnow()


# ---------------------------------------------------------------- Character


def list_characters(novel_id: int) -> List[dict]:
    init_db()
    with session() as db:
        rows = (
            db.query(Character)
            .filter(Character.novel_id == novel_id)
            .order_by(Character.id.asc())
            .all()
        )
        return [c.to_dict() for c in rows]


def replace_characters(novel_id: int, characters: Iterable[dict]) -> List[dict]:
    """整体替换角色卡（bootstrap 时用）。"""
    init_db()
    with session() as db:
        db.query(Character).filter(Character.novel_id == novel_id).delete()
        for item in characters:
            name = (item.get("name") or "").strip()
            if not name:
                continue
            db.add(
                Character(
                    novel_id=novel_id,
                    name=name,
                    role=item.get("role") or "配角",
                    gender=item.get("gender") or "",
                    age=str(item.get("age") or ""),
                    personality=item.get("personality") or "",
                    motivation=item.get("motivation") or "",
                    ability=item.get("ability") or "",
                    speech_style=item.get("speech_style") or "",
                    arc=item.get("arc") or "",
                    status_note=item.get("status_note") or "",
                )
            )
        db.flush()
        rows = db.query(Character).filter(Character.novel_id == novel_id).all()
        return [c.to_dict() for c in rows]


def upsert_character(novel_id: int, data: dict) -> dict:
    init_db()
    with session() as db:
        target = None
        if data.get("id"):
            target = db.get(Character, int(data["id"]))
        if target is None and data.get("name"):
            target = (
                db.query(Character)
                .filter(Character.novel_id == novel_id, Character.name == data["name"])
                .first()
            )
        if target is None:
            target = Character(novel_id=novel_id, name=data.get("name") or "无名")
            db.add(target)
        for key in (
            "name",
            "role",
            "gender",
            "age",
            "personality",
            "motivation",
            "ability",
            "speech_style",
            "arc",
            "status_note",
            "secrets",
        ):
            if key in data and data[key] is not None:
                setattr(target, key, str(data[key]))
        if data.get("reveal_chapter") is not None:
            try:
                target.reveal_chapter = int(data["reveal_chapter"])
            except (TypeError, ValueError):
                target.reveal_chapter = 0
        db.flush()
        return target.to_dict()


def delete_character(character_id: int) -> bool:
    init_db()
    with session() as db:
        obj = db.get(Character, character_id)
        if not obj:
            return False
        db.delete(obj)
        return True


def update_character_status(novel_id: int, name: str, status_note: str) -> None:
    """定稿时按姓名回写角色当前状态。"""
    if not name or not status_note:
        return
    with session() as db:
        obj = (
            db.query(Character)
            .filter(Character.novel_id == novel_id, Character.name == name)
            .first()
        )
        if obj:
            obj.status_note = status_note[:500]


# ---------------------------------------------------------------- Foreshadow


def list_foreshadows(novel_id: int, open_only: bool = False) -> List[dict]:
    init_db()
    with session() as db:
        query = db.query(Foreshadow).filter(Foreshadow.novel_id == novel_id)
        if open_only:
            query = query.filter(Foreshadow.status == "open")
        rows = query.order_by(Foreshadow.plant_chapter.asc(), Foreshadow.id.asc()).all()
        return [f.to_dict() for f in rows]


def replace_foreshadows(novel_id: int, items: Iterable[dict]) -> List[dict]:
    init_db()
    with session() as db:
        db.query(Foreshadow).filter(Foreshadow.novel_id == novel_id).delete()
        for item in items:
            title = (item.get("title") or item.get("name") or "").strip()
            if not title:
                continue
            db.add(
                Foreshadow(
                    novel_id=novel_id,
                    title=title[:200],
                    detail=item.get("detail") or "",
                    plant_chapter=int(item.get("plant_chapter") or 0),
                    payoff_chapter=int(item.get("payoff_chapter") or 0),
                    status=item.get("status") or "open",
                )
            )
        db.flush()
        rows = db.query(Foreshadow).filter(Foreshadow.novel_id == novel_id).all()
        return [f.to_dict() for f in rows]


def upsert_foreshadow(novel_id: int, data: dict) -> dict:
    init_db()
    with session() as db:
        target = None
        if data.get("id"):
            target = db.get(Foreshadow, int(data["id"]))
        if target is None and data.get("title"):
            target = (
                db.query(Foreshadow)
                .filter(Foreshadow.novel_id == novel_id, Foreshadow.title == data["title"])
                .first()
            )
        if target is None:
            target = Foreshadow(novel_id=novel_id, title=(data.get("title") or "未命名伏笔")[:200])
            db.add(target)
        for key in ("detail", "status", "resolution", "title"):
            if key in data and data[key] is not None:
                setattr(target, key, data[key])
        for key in ("plant_chapter", "payoff_chapter"):
            if key in data and data[key] is not None:
                setattr(target, key, int(data[key]))
        db.flush()
        return target.to_dict()


def pay_foreshadow_by_title(novel_id: int, title: str, resolution: str = "") -> bool:
    if not title:
        return False
    with session() as db:
        obj = (
            db.query(Foreshadow)
            .filter(Foreshadow.novel_id == novel_id, Foreshadow.title == title)
            .first()
        )
        if not obj:
            return False
        obj.status = "paid"
        if resolution:
            obj.resolution = resolution[:500]
        return True


def delete_foreshadow(foreshadow_id: int) -> bool:
    init_db()
    with session() as db:
        obj = db.get(Foreshadow, foreshadow_id)
        if not obj:
            return False
        db.delete(obj)
        return True


# ---------------------------------------------------------------- Chapter


def list_chapters(novel_id: int, with_content: bool = False) -> List[dict]:
    init_db()
    with session() as db:
        rows = (
            db.query(Chapter)
            .filter(Chapter.novel_id == novel_id)
            .order_by(Chapter.num.asc())
            .all()
        )
        return [c.to_dict(with_content=with_content) for c in rows]


def get_chapter(novel_id: int, num: int) -> Optional[dict]:
    init_db()
    with session() as db:
        row = (
            db.query(Chapter)
            .filter(Chapter.novel_id == novel_id, Chapter.num == num)
            .first()
        )
        return row.to_dict() if row else None


def upsert_chapter(novel_id: int, num: int, **fields) -> dict:
    """按 (novel_id, num) 插入或更新章节。"""
    init_db()
    allowed = {"title", "beat", "hook", "summary", "content", "status"}
    with session() as db:
        row = (
            db.query(Chapter)
            .filter(Chapter.novel_id == novel_id, Chapter.num == num)
            .first()
        )
        if row is None:
            row = Chapter(novel_id=novel_id, num=num)
            db.add(row)
        for key, value in fields.items():
            if key in allowed and value is not None:
                setattr(row, key, value)
        if "content" in fields and fields["content"] is not None:
            row.word_count = count_words(fields["content"])
        row.updated_at = datetime.utcnow()
        # 项目列表按 updated_at 排序，写作活动要能把它顶到前面
        novel = db.get(Novel, novel_id)
        if novel:
            novel.updated_at = datetime.utcnow()
        db.flush()
        return row.to_dict()


def bulk_upsert_chapters(novel_id: int, items: Iterable[dict]) -> List[dict]:
    """批量写入章节细纲（保留已有正文）。"""
    init_db()
    result = []
    with session() as db:
        for item in items:
            num = int(item.get("num") or 0)
            if num <= 0:
                continue
            row = (
                db.query(Chapter)
                .filter(Chapter.novel_id == novel_id, Chapter.num == num)
                .first()
            )
            if row is None:
                row = Chapter(novel_id=novel_id, num=num, status="planned")
                db.add(row)
            if item.get("title"):
                row.title = str(item["title"])[:200]
            if item.get("beat"):
                row.beat = str(item["beat"])
            if item.get("hook"):
                row.hook = str(item["hook"])
            if not row.content:
                row.status = "planned"
            result.append(num)
        db.flush()
        rows = (
            db.query(Chapter)
            .filter(Chapter.novel_id == novel_id)
            .order_by(Chapter.num.asc())
            .all()
        )
        return [c.to_dict(with_content=False) for c in rows]


def delete_chapter(novel_id: int, num: int) -> bool:
    init_db()
    with session() as db:
        row = (
            db.query(Chapter)
            .filter(Chapter.novel_id == novel_id, Chapter.num == num)
            .first()
        )
        if not row:
            return False
        db.delete(row)
        return True


def previous_chapters(novel_id: int, before_num: int, limit: int = 2) -> List[dict]:
    """取本章之前已写正文的若干章，按时间正序返回。"""
    init_db()
    with session() as db:
        rows = (
            db.query(Chapter)
            .filter(
                Chapter.novel_id == novel_id,
                Chapter.num < before_num,
                Chapter.content.isnot(None),
                Chapter.content != "",
            )
            .order_by(Chapter.num.desc())
            .limit(limit)
            .all()
        )
        return [c.to_dict() for c in reversed(rows)]


# ---------------------------------------------------------------- 版本快照


def snapshot_chapter(novel_id: int, num: int, source: str = "manual", keep: int = 15) -> Optional[dict]:
    """把章节当前正文存成一份历史版本。

    返回新建的快照；正文为空、或与上一份快照完全相同（无实质改动）时返回 None，
    避免每按一次保存就堆一条重复记录。
    """
    init_db()
    with session() as db:
        row = (
            db.query(Chapter)
            .filter(Chapter.novel_id == novel_id, Chapter.num == num)
            .first()
        )
        if not row or not (row.content or "").strip():
            return None

        latest = (
            db.query(ChapterVersion)
            .filter(ChapterVersion.novel_id == novel_id, ChapterVersion.num == num)
            .order_by(ChapterVersion.id.desc())
            .first()
        )
        if latest and latest.content == row.content:
            return None

        version = ChapterVersion(
            novel_id=novel_id,
            num=num,
            content=row.content,
            word_count=count_words(row.content),
            source=source[:30],
        )
        db.add(version)
        db.flush()

        # 只保留最近 keep 份，防止 SQLite 被历史版本撑爆
        stale = (
            db.query(ChapterVersion.id)
            .filter(ChapterVersion.novel_id == novel_id, ChapterVersion.num == num)
            .order_by(ChapterVersion.id.desc())
            .offset(keep)
            .all()
        )
        if stale:
            ids = [item[0] for item in stale]
            db.query(ChapterVersion).filter(ChapterVersion.id.in_(ids)).delete(synchronize_session=False)

        return version.to_dict()


def list_versions(novel_id: int, num: int, limit: int = 20) -> List[dict]:
    init_db()
    with session() as db:
        rows = (
            db.query(ChapterVersion)
            .filter(ChapterVersion.novel_id == novel_id, ChapterVersion.num == num)
            .order_by(ChapterVersion.id.desc())
            .limit(limit)
            .all()
        )
        return [v.to_dict() for v in rows]


def get_version(version_id: int) -> Optional[dict]:
    init_db()
    with session() as db:
        row = db.get(ChapterVersion, version_id)
        return row.to_dict(with_content=True) if row else None


def restore_version(novel_id: int, version_id: int) -> dict:
    """回滚到某个历史版本。回滚前会把当前正文再存一份，防止"回滚错了"无法挽回。"""
    init_db()
    with session() as db:
        version = db.get(ChapterVersion, version_id)
        if not version or version.novel_id != novel_id:
            raise ValueError("版本不存在")
        num = version.num
        content = version.content or ""
    snapshot_chapter(novel_id, num, source="restore", keep=30)
    return upsert_chapter(novel_id, num, content=content, status="draft")


# ---------------------------------------------------------------- 检索


def search_chapters(novel_id: int, keyword: str, limit: int = 30, width: int = 46) -> List[dict]:
    """在章节正文里找关键词，返回带上下文的片段。"""
    keyword = (keyword or "").strip()
    if not keyword:
        return []
    init_db()
    with session() as db:
        rows = (
            db.query(Chapter)
            .filter(Chapter.novel_id == novel_id)
            .order_by(Chapter.num.asc())
            .all()
        )
        hits: List[dict] = []
        for row in rows:
            text = row.content or ""
            if keyword not in text:
                continue
            total = text.count(keyword)
            pos = text.find(keyword)
            start = max(0, pos - width)
            end = min(len(text), pos + len(keyword) + width)
            snippet = text[start:end].replace("\n", " ")
            hits.append(
                {
                    "num": row.num,
                    "title": row.title or "",
                    "count": total,
                    "snippet": ("…" if start else "") + snippet + ("…" if end < len(text) else ""),
                    "status": row.status,
                }
            )
            if len(hits) >= limit:
                break
        return hits


# ---------------------------------------------------------------- 看板


def novel_overview(novel_id: int) -> dict:
    """工作台需要的聚合数据：进度、待办、最近章节、到期伏笔、近七日产出。"""
    init_db()
    novel = get_novel(novel_id)
    if not novel:
        raise ValueError("小说不存在")

    now = datetime.utcnow()
    with session() as db:
        chapters = (
            db.query(Chapter)
            .filter(Chapter.novel_id == novel_id)
            .order_by(Chapter.num.asc())
            .all()
        )
        fores = (
            db.query(Foreshadow)
            .filter(Foreshadow.novel_id == novel_id, Foreshadow.status == "open")
            .order_by(Foreshadow.payoff_chapter.asc())
            .all()
        )

        written = [c for c in chapters if (c.content or "").strip()]
        drafts = [c for c in written if c.status != "final"]
        unwritten = [c for c in chapters if not (c.content or "").strip()]
        no_beat = [c for c in unwritten if not (c.beat or "").strip()]
        last_written = max([c.num for c in written], default=0)
        max_num = max([c.num for c in chapters], default=0)

        # 下一章：优先取最靠前的未写章节（用户可能跳着写），都写完了就顺延
        next_num = min([c.num for c in unwritten], default=max_num + 1)

        # 到期：计划回收章 ≤ 下一章要写的章号，却还没收 —— 也就是说"现在就该处理了"
        horizon = max(last_written + 1, 1)
        due = [
            f.to_dict()
            for f in fores
            if (f.payoff_chapter or 0) and f.payoff_chapter <= horizon
        ]
        # 临近到期：未来 3 章内该收
        upcoming = [
            f.to_dict()
            for f in fores
            if (f.payoff_chapter or 0)
            and horizon < f.payoff_chapter <= horizon + 3
            and f.to_dict() not in due
        ]

        recent = sorted(written, key=lambda c: (c.updated_at or datetime.min), reverse=True)[:5]

        # 近七日产出：按天汇总模型输出字数，缺的天补 0，图表才不会断
        span = 7
        anchor = now.replace(hour=0, minute=0, second=0, microsecond=0)
        buckets = {
            (anchor - timedelta(days=span - 1 - i)).strftime("%m-%d"): 0 for i in range(span)
        }
        logs = (
            db.query(UsageLog)
            .filter(UsageLog.novel_id == novel_id, UsageLog.created_at >= anchor - timedelta(days=span - 1))
            .all()
        )
        for log in logs:
            key = (log.created_at or now).strftime("%m-%d")
            if key in buckets:
                buckets[key] += log.output_chars or 0

        word_series = [
            {"num": c.num, "title": c.title or "", "words": c.word_count or 0}
            for c in written
        ]

        return {
            "novel": novel,
            "stats": novel["stats"],
            "last_written": last_written,
            "next_num": next_num,
            "drafts": [{"num": c.num, "title": c.title or "", "words": c.word_count or 0} for c in drafts],
            "planned_open": len(unwritten),
            "no_beat": [c.num for c in no_beat][:12],
            "due_foreshadows": due,
            "upcoming_foreshadows": upcoming,
            "recent": [
                {
                    "num": c.num,
                    "title": c.title or "",
                    "words": c.word_count or 0,
                    "status": c.status,
                    "updated_at": c.updated_at.isoformat() if c.updated_at else None,
                }
                for c in recent
            ],
            "daily_words": buckets,
            "word_series": word_series,
        }


# ---------------------------------------------------------------- StoryState


def get_state(novel_id: int) -> dict:
    init_db()
    with session() as db:
        state = db.query(StoryState).filter(StoryState.novel_id == novel_id).first()
        if state is None:
            state = StoryState(novel_id=novel_id, rolling_summary="", last_chapter=0)
            db.add(state)
            db.flush()
        return {
            "novel_id": state.novel_id,
            "rolling_summary": state.rolling_summary or "",
            "last_chapter": state.last_chapter or 0,
            "updated_at": state.updated_at.isoformat() if state.updated_at else None,
        }


def update_state(novel_id: int, rolling_summary: Optional[str] = None, last_chapter: Optional[int] = None) -> dict:
    init_db()
    with session() as db:
        state = db.query(StoryState).filter(StoryState.novel_id == novel_id).first()
        if state is None:
            state = StoryState(novel_id=novel_id)
            db.add(state)
        if rolling_summary is not None:
            state.rolling_summary = rolling_summary
        if last_chapter is not None:
            state.last_chapter = last_chapter
        db.flush()
        return {
            "novel_id": novel_id,
            "rolling_summary": state.rolling_summary or "",
            "last_chapter": state.last_chapter or 0,
        }


# ---------------------------------------------------------------- Usage / 基因库


def log_usage(novel_id: Optional[int], task: str, prompt_chars: int, output_chars: int, elapsed: float) -> None:
    try:
        with session() as db:
            db.add(
                UsageLog(
                    novel_id=novel_id,
                    task=task[:50],
                    prompt_chars=prompt_chars,
                    output_chars=output_chars,
                    elapsed=elapsed,
                )
            )
    except Exception:  # 统计失败不能影响主流程
        pass


def usage_stats(novel_id: Optional[int] = None) -> dict:
    init_db()
    with session() as db:
        query = db.query(
            func.count(UsageLog.id),
            func.coalesce(func.sum(UsageLog.output_chars), 0),
            func.coalesce(func.sum(UsageLog.elapsed), 0.0),
        )
        if novel_id:
            query = query.filter(UsageLog.novel_id == novel_id)
        calls, chars, elapsed = query.one()
        return {"calls": calls or 0, "output_chars": int(chars or 0), "elapsed": round(float(elapsed or 0), 1)}


def seed_gene_templates(templates: dict) -> int:
    """把内置题材基因写入库（幂等）。

    除了 elements/excitement/structure/keywords，还把 principle/beats/avoid 塞进 payload：
    虐文、古文这类题材光有「要素清单」没用，真正能用的是写法约束。
    """
    init_db()
    inserted = 0
    with session() as db:
        for genre, info in templates.items():
            exists = db.query(GeneTemplate).filter(GeneTemplate.genre == genre).first()
            if exists:
                continue
            payload = {
                key: info[key]
                for key in ("principle", "beats", "avoid")
                if info.get(key)
            }
            db.add(
                GeneTemplate(
                    genre=genre,
                    name=genre,
                    kind="genre",
                    elements=info.get("elements", []),
                    excitement=info.get("excitement", []),
                    structure=info.get("structure", ""),
                    keywords=info.get("keywords", []),
                    style_notes=info.get("tone", ""),
                    payload=payload or None,
                    source="内置",
                )
            )
            inserted += 1
    return inserted


def list_gene_templates() -> List[dict]:
    init_db()
    with session() as db:
        rows = db.query(GeneTemplate).all()
        return [g.to_dict() for g in rows]


def add_golden_sentences(novel_id: Optional[int], genre: str, sentences: Iterable[str], source: str = "") -> int:
    init_db()
    count = 0
    with session() as db:
        for text in sentences:
            text = (text or "").strip()
            if len(text) < 6:
                continue
            db.add(GoldenSentence(novel_id=novel_id, genre=genre, sentence=text, source=source))
            count += 1
    return count


def list_golden_sentences(genre: Optional[str] = None, limit: int = 50) -> List[dict]:
    init_db()
    with session() as db:
        query = db.query(GoldenSentence)
        if genre:
            query = query.filter(GoldenSentence.genre == genre)
        rows = query.order_by(GoldenSentence.id.desc()).limit(limit).all()
        return [g.to_dict() for g in rows]


# ---------------------------------------------------------------- 基因库
# 四类基因共表不同 kind：genre（题材）/ hook（爽点）/ persona（人设）/ style（文风）。
# 用 payload 存各自明细，避免为每种类型建表。

GENE_KINDS = {
    "genre": "题材基因",
    "hook": "爽点基因",
    "persona": "人设基因",
    "style": "文风基因",
}


def list_genes(
    kind: Optional[str] = None,
    genre: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = 200,
) -> List[dict]:
    init_db()
    with session() as db:
        query = db.query(GeneTemplate)
        if kind:
            query = query.filter(GeneTemplate.kind == kind)
        if genre:
            query = query.filter(GeneTemplate.genre == genre)
        if q:
            like = f"%{q.strip()}%"
            query = query.filter(
                (GeneTemplate.name.like(like))
                | (GeneTemplate.style_notes.like(like))
                | (GeneTemplate.source.like(like))
            )
        rows = query.order_by(GeneTemplate.id.desc()).limit(limit).all()
        return [g.to_dict() for g in rows]


def get_gene(gene_id: int) -> Optional[dict]:
    init_db()
    with session() as db:
        row = db.query(GeneTemplate).filter(GeneTemplate.id == gene_id).first()
        return row.to_dict() if row else None


def find_gene(name: str, kind: Optional[str] = None) -> Optional[dict]:
    """按名字找基因 —— 同一作者重复提取风格时，应该覆盖而不是堆一堆同名卡片。"""
    init_db()
    with session() as db:
        query = db.query(GeneTemplate).filter(GeneTemplate.name == name)
        if kind:
            query = query.filter(GeneTemplate.kind == kind)
        row = query.order_by(GeneTemplate.id.desc()).first()
        return row.to_dict() if row else None


def upsert_gene(data: dict) -> int:
    """新建或更新基因。带 id 且存在则更新。返回 id。"""
    init_db()
    with session() as db:
        gid = data.get("id")
        row = db.query(GeneTemplate).filter(GeneTemplate.id == gid).first() if gid else None
        if row is None:
            row = GeneTemplate()
            db.add(row)
        for field in (
            "genre", "name", "kind", "elements", "excitement",
            "structure", "keywords", "style_notes", "payload",
            "source", "novel_id",
        ):
            if field in data and data[field] is not None:
                setattr(row, field, data[field])
        if not row.kind:
            row.kind = "genre"
        db.flush()
        new_id = row.id
    return new_id


def delete_gene(gene_id: int) -> None:
    init_db()
    with session() as db:
        db.query(GeneTemplate).filter(GeneTemplate.id == gene_id).delete()


def bump_gene_use(gene_id: int) -> None:
    init_db()
    with session() as db:
        row = db.query(GeneTemplate).filter(GeneTemplate.id == gene_id).first()
        if row:
            row.uses = (row.uses or 0) + 1


def apply_gene_to_novel(novel_id: int, gene_id: int, chapter_num: Optional[int] = None) -> str:
    """把基因写进书的设定（题材/爽点/人设/文风分别落到不同字段）。

    返回值是写入了什么，供 UI 回显。
    """
    gene = get_gene(gene_id)
    if not gene:
        raise ValueError("基因不存在")

    detail = gene.get("payload") or {}
    if not isinstance(detail, dict):
        detail = {}
    kind = gene.get("kind") or "genre"
    lines: List[str] = []

    if kind == "genre":
        for key, label in (("elements", "要素"), ("excitement", "爽点")):
            items = gene.get(key) or detail.get(key) or []
            if items:
                lines.append(f"{label}：" + "、".join(str(x) for x in items if x))
        if gene.get("structure"):
            lines.append(f"结构：{gene['structure']}")
        if detail.get("principle"):
            lines.append("原理：" + str(detail["principle"])[:220])
        if detail.get("beats"):
            lines.append("节拍：" + "→".join(str(x)[:24] for x in detail["beats"][:6]))
        if detail.get("avoid"):
            lines.append("忌：" + "；".join(str(x)[:40] for x in detail["avoid"][:4]))
    elif kind == "hook":
        if detail.get("why"):
            lines.append(f"爽点原理：{detail['why']}")
        if detail.get("where"):
            lines.append(f"适用位置：{detail['where']}")
    elif kind == "persona":
        for key, label in (("traits", "性格"), ("growth", "成长线"), ("cheat", "金手指")):
            if detail.get(key):
                lines.append(f"{label}：{detail[key]}")
    else:  # style —— 风格指纹要拼成能执行的契约，不能只写一句「文风：冷峻」
        brief = str(detail.get("brief") or gene.get("style_notes") or "").strip()
        if brief:
            lines.append("写法：" + brief)
        if detail.get("signature"):
            lines.append("标签：" + "、".join(str(x) for x in detail["signature"][:5]))
        syntax = detail.get("syntax") if isinstance(detail.get("syntax"), dict) else {}
        syntax_bits = [str(v) for v in syntax.values() if v]
        if syntax_bits:
            lines.append("句法：" + "；".join(syntax_bits))
        diction = detail.get("diction") if isinstance(detail.get("diction"), dict) else {}
        if diction.get("register"):
            lines.append("语体：" + str(diction["register"]))
        if diction.get("favored"):
            lines.append("惯用词：" + "、".join(str(x) for x in diction["favored"][:10]))
        if diction.get("banned"):
            lines.append("禁用词：" + "、".join(str(x) for x in diction["banned"][:6]))
        if detail.get("imagery"):
            lines.append("意象取材：" + "、".join(str(x) for x in detail["imagery"][:6]))
        narration = detail.get("narration") if isinstance(detail.get("narration"), dict) else {}
        narration_bits = [str(v) for v in narration.values() if v]
        if narration_bits:
            lines.append("叙述：" + "；".join(narration_bits))
        if detail.get("devices"):
            lines.append("手法：" + "；".join(str(x)[:40] for x in detail["devices"][:5]))
        if detail.get("avoid"):
            lines.append("忌：" + "；".join(str(x)[:40] for x in detail["avoid"][:5]))

    if not lines:
        lines.append(gene.get("name") or "（该基因没有明细）")

    block = f"【{GENE_KINDS.get(kind, '基因')}·{gene.get('name') or gene.get('genre') or ''}】" + "；".join(lines)

    novel = get_novel(novel_id) or {}
    if kind == "style":
        old = (novel.get("style") or "").strip()
        update_novel(novel_id, style=(old + "\n" + block).strip() if old else block)
    else:
        old = (novel.get("worldview") or "").strip()
        update_novel(novel_id, worldview=(old + "\n" + block).strip() if old else block)

    bump_gene_use(gene_id)
    return block


def save_analysis_genes(report: dict, novel_id: Optional[int] = None, source: str = "拆书") -> dict:
    """把一次拆书报告落成基因 + 金句，返回写入了什么。

    拆书结果不沉淀，是 v0.4 最大的浪费：同一份分析看完就扔。
    """
    genre = (report.get("genre") or "").strip() or "未分类"
    created = {"genes": 0, "sentences": 0}

    persona = report.get("personality") or {}
    if persona:
        upsert_gene(
            {
                "genre": genre,
                "kind": "persona",
                "name": f"{genre}·人设基因",
                "payload": persona,
                "source": source,
                "novel_id": novel_id,
            }
        )
        created["genes"] += 1

    excitement = report.get("excitement") or []
    if excitement:
        upsert_gene(
            {
                "genre": genre,
                "kind": "hook",
                "name": f"{genre}·爽点基因",
                "excitement": [e.get("type") if isinstance(e, dict) else str(e) for e in excitement],
                "payload": {"items": excitement},
                "source": source,
                "novel_id": novel_id,
            }
        )
        created["genes"] += 1

    techniques = report.get("techniques") or []
    if techniques:
        upsert_gene(
            {
                "genre": genre,
                "kind": "genre",
                "name": f"{genre}·结构基因",
                "elements": techniques,
                "structure": (report.get("genre_reason") or "")[:200],
                "payload": {"techniques": techniques, "emotion_curve": report.get("emotion_curve")},
                "source": source,
                "novel_id": novel_id,
            }
        )
        created["genes"] += 1

    sentences = [s for s in (report.get("golden_sentences") or []) if isinstance(s, str)]
    if sentences:
        created["sentences"] = add_golden_sentences(novel_id, genre, sentences, source=source)

    return created


# ---------------------------------------------------------------- 金句库


def list_sentences(
    genre: Optional[str] = None,
    q: Optional[str] = None,
    only_unused: bool = False,
    limit: int = 200,
) -> List[dict]:
    init_db()
    with session() as db:
        query = db.query(GoldenSentence)
        if genre:
            query = query.filter(GoldenSentence.genre == genre)
        if q:
            query = query.filter(GoldenSentence.sentence.like(f"%{q.strip()}%"))
        if only_unused:
            query = query.filter(GoldenSentence.used_chapter.is_(None))
        rows = query.order_by(GoldenSentence.id.desc()).limit(limit).all()
        return [g.to_dict() for g in rows]


def delete_sentence(sentence_id: int) -> None:
    init_db()
    with session() as db:
        db.query(GoldenSentence).filter(GoldenSentence.id == sentence_id).delete()


def mark_sentence_used(sentence_id: int, chapter_num: Optional[int]) -> None:
    init_db()
    with session() as db:
        row = db.query(GoldenSentence).filter(GoldenSentence.id == sentence_id).first()
        if row:
            row.used_chapter = chapter_num


def sentence_stats(genre: Optional[str] = None) -> dict:
    init_db()
    with session() as db:
        query = db.query(GoldenSentence)
        if genre:
            query = query.filter(GoldenSentence.genre == genre)
        total = query.count()
        used = query.filter(GoldenSentence.used_chapter.isnot(None)).count()
    return {"total": total, "used": used, "unused": total - used}


# ---------------------------------------------------------------- 剧情多线推演


def save_branches(novel_id: int, num: int, branches: Iterable[dict]) -> int:
    """覆盖写入某章的多线推演结果。返回写入条数。"""
    init_db()
    items = [b for b in branches if isinstance(b, dict)]
    with session() as db:
        db.query(BranchPlan).filter(
            BranchPlan.novel_id == novel_id, BranchPlan.num == num
        ).delete()
        for item in items:
            db.add(BranchPlan(novel_id=novel_id, num=num, payload=item))
        return len(items)


def list_branches(novel_id: int, num: int) -> List[dict]:
    init_db()
    with session() as db:
        rows = (
            db.query(BranchPlan)
            .filter(BranchPlan.novel_id == novel_id, BranchPlan.num == num)
            .order_by(BranchPlan.id.asc())
            .all()
        )
        return [r.to_dict() for r in rows]


def adopt_branch(novel_id: int, num: int, branch_id: int) -> Optional[dict]:
    """标记某条走向为已采用（只改标记，不碰正文）。"""
    init_db()
    with session() as db:
        db.query(BranchPlan).filter(
            BranchPlan.novel_id == novel_id, BranchPlan.num == num
        ).update({"adopted": 0})
        row = (
            db.query(BranchPlan)
            .filter(BranchPlan.id == branch_id, BranchPlan.novel_id == novel_id)
            .first()
        )
        if row is None:
            return None
        row.adopted = 1
        return row.to_dict()


def delete_branches(novel_id: int, num: int) -> None:
    init_db()
    with session() as db:
        db.query(BranchPlan).filter(
            BranchPlan.novel_id == novel_id, BranchPlan.num == num
        ).delete()


# ---------------------------------------------------------------- 续写报告


def save_continuation_report(novel_id: int, report: dict) -> dict:
    """一份书只保留最近一次续写报告（重跑覆盖），避免多份报告互相打架。"""
    init_db()
    with session() as db:
        db.query(ContinuationReport).filter(ContinuationReport.novel_id == novel_id).delete()
        row = ContinuationReport(
            novel_id=novel_id,
            summary=(report.get("summary") or "")[:6000],
            breakpoint_note=(report.get("breakpoint_note") or "")[:1000],
            style=(report.get("style") or "")[:1000],
            threads=report.get("threads") or [],
            directions=report.get("directions") or [],
            chars_analyzed=int(report.get("chars_analyzed") or 0),
            chapters_imported=int(report.get("chapters_imported") or 0),
            source_note=(report.get("source_note") or "")[:200],
        )
        db.add(row)
        db.flush()
        return row.to_dict()


def get_continuation_report(novel_id: int) -> Optional[dict]:
    init_db()
    with session() as db:
        row = (
            db.query(ContinuationReport)
            .filter(ContinuationReport.novel_id == novel_id)
            .order_by(ContinuationReport.id.desc())
            .first()
        )
        return row.to_dict() if row else None


# ---------------------------------------------------------------- 素材库
# 素材是"这一章能直接用的一句话"，按章存。和基因不同：基因可跨书复用，
# 素材贴着具体章节的细纲，通常用完就不必再留（但已采用的会保留，便于回看）。

MATERIAL_KINDS = {
    "bridge": "桥段",
    "twist": "反转",
    "dialogue": "对话梗",
    "detail": "细节/道具",
}


def save_materials(novel_id: int, num: int, items: Iterable[dict], replace: bool = True) -> List[dict]:
    """写入某章素材。replace=True 时先清掉本章「未被采用」的旧素材，避免越攒越多。"""
    init_db()
    rows = [item for item in items if isinstance(item, dict) and (item.get("text") or "").strip()]
    with session() as db:
        if replace:
            db.query(Material).filter(
                Material.novel_id == novel_id,
                Material.num == num,
                Material.adopted == 0,
            ).delete(synchronize_session=False)
        for item in rows:
            kind = item.get("kind") if item.get("kind") in MATERIAL_KINDS else "bridge"
            db.add(
                Material(
                    novel_id=novel_id,
                    num=num,
                    kind=kind,
                    text=str(item.get("text") or "").strip(),
                    hint=str(item.get("hint") or item.get("where") or "")[:60],
                    why=str(item.get("why") or "")[:200],
                    tags=item.get("tags") or None,
                    adopted=1 if item.get("adopted") else 0,
                )
            )
        db.flush()
        saved = (
            db.query(Material)
            .filter(Material.novel_id == novel_id, Material.num == num)
            .order_by(Material.id.asc())
            .all()
        )
        return [m.to_dict() for m in saved]


def list_materials(
    novel_id: Optional[int] = None,
    num: Optional[int] = None,
    kind: Optional[str] = None,
    only_adopted: bool = False,
    limit: int = 300,
) -> List[dict]:
    init_db()
    with session() as db:
        query = db.query(Material)
        if novel_id:
            query = query.filter(Material.novel_id == novel_id)
        if num:
            query = query.filter(Material.num == num)
        if kind:
            query = query.filter(Material.kind == kind)
        if only_adopted:
            query = query.filter(Material.adopted == 1)
        rows = query.order_by(Material.num.asc(), Material.id.asc()).limit(limit).all()
        return [m.to_dict() for m in rows]


def adopt_material(material_id: int) -> Optional[dict]:
    init_db()
    with session() as db:
        row = db.get(Material, material_id)
        if not row:
            return None
        row.adopted = 1
        db.flush()
        return row.to_dict()


def delete_material(material_id: int) -> bool:
    init_db()
    with session() as db:
        row = db.get(Material, material_id)
        if not row:
            return False
        db.delete(row)
        return True


def material_stats(novel_id: Optional[int] = None) -> dict:
    init_db()
    with session() as db:
        query = db.query(Material)
        if novel_id:
            query = query.filter(Material.novel_id == novel_id)
        total = query.count()
        adopted = query.filter(Material.adopted == 1).count()
    return {"total": total, "adopted": adopted, "unused": total - adopted}


# ---------------------------------------------------------------- 榜单快照


def save_ranking_snapshot(source: str, items: Iterable[dict], note: str = "") -> dict:
    """把一次榜单解析结果存成快照，聚合数据同时算好。"""
    from src.crawler import ranking as ranking_mod

    rows = [item for item in items if isinstance(item, dict) and (item.get("title") or "").strip()]
    init_db()
    with session() as db:
        snap = RankingSnapshot(
            source=(source or "手动")[:50],
            note=(note or "")[:200],
            count=len(rows),
            items=rows,
            genres=ranking_mod.genre_distribution(rows),
            keywords=ranking_mod.hot_keywords(rows),
        )
        db.add(snap)
        db.flush()
        return snap.to_dict()


def list_ranking_snapshots(limit: int = 30) -> List[dict]:
    init_db()
    with session() as db:
        rows = (
            db.query(RankingSnapshot)
            .order_by(RankingSnapshot.id.desc())
            .limit(limit)
            .all()
        )
        return [s.to_dict() for s in rows]


def get_ranking_snapshot(snapshot_id: int) -> Optional[dict]:
    init_db()
    with session() as db:
        row = db.get(RankingSnapshot, snapshot_id)
        return row.to_dict(with_items=True) if row else None


def delete_ranking_snapshot(snapshot_id: int) -> bool:
    init_db()
    with session() as db:
        row = db.get(RankingSnapshot, snapshot_id)
        if not row:
            return False
        db.delete(row)
        return True


def ranking_diff(from_id: int, to_id: int) -> dict:
    """对比两份快照的排名变化。from 为基线，to 为较新的一份。"""
    from src.crawler import ranking as ranking_mod

    base = get_ranking_snapshot(from_id)
    newer = get_ranking_snapshot(to_id)
    if not base or not newer:
        raise ValueError("快照不存在")
    diff = ranking_mod.diff_snapshots(base.get("items") or [], newer.get("items") or [])
    return {"from": base, "to": newer, "diff": diff}


def previous_ranking_snapshot(before_id: int) -> Optional[dict]:
    """取比 before_id 更早的最近一份快照（用于一键对比）。"""
    init_db()
    with session() as db:
        row = (
            db.query(RankingSnapshot)
            .filter(RankingSnapshot.id < before_id)
            .order_by(RankingSnapshot.id.desc())
            .first()
        )
        return row.to_dict(with_items=True) if row else None


# ---------------------------------------------------------------- 定时任务
# 任务表里所有时间都是「挂钟时间」（UTC+TZ_OFFSET），和 cron 的 next_run 同一把尺子。


def _task_next_run(cron_expr: str, base: Optional[datetime] = None) -> Optional[datetime]:
    from src.core import cron as cron_mod

    try:
        return cron_mod.next_run(cron_expr, base)
    except ValueError:
        return None


def list_tasks(enabled_only: bool = False) -> List[dict]:
    init_db()
    with session() as db:
        query = db.query(ScheduledTask)
        if enabled_only:
            query = query.filter(ScheduledTask.enabled == 1)
        rows = query.order_by(ScheduledTask.id.asc()).all()
        return [r.to_dict() for r in rows]


def get_task(task_id: int) -> Optional[dict]:
    init_db()
    with session() as db:
        row = db.query(ScheduledTask).filter(ScheduledTask.id == task_id).first()
        return row.to_dict() if row else None


def create_task(
    name: str,
    kind: str,
    cron_expr: str,
    params: Optional[dict] = None,
    novel_id: Optional[int] = None,
    enabled: bool = True,
) -> dict:
    init_db()
    with session() as db:
        row = ScheduledTask(
            name=(name or "").strip()[:100] or kind,
            kind=kind,
            cron=cron_expr,
            params=params or {},
            novel_id=novel_id or None,
            enabled=1 if enabled else 0,
            next_run_at=_task_next_run(cron_expr) if enabled else None,
        )
        db.add(row)
        db.flush()
        return row.to_dict()


_TASK_FIELDS = {"name", "kind", "cron", "params", "novel_id", "enabled"}


def update_task(task_id: int, **fields) -> Optional[dict]:
    """改配置。cron 或开关变了就顺手重算 next_run，避免「改了时间还按老时间跑」。"""
    init_db()
    with session() as db:
        row = db.query(ScheduledTask).filter(ScheduledTask.id == task_id).first()
        if not row:
            return None
        for key, value in fields.items():
            if key not in _TASK_FIELDS:
                continue
            if key == "enabled":
                row.enabled = 1 if value else 0
            elif key == "novel_id":
                row.novel_id = int(value) or None if value else None
            else:
                setattr(row, key, value)
        if "cron" in fields or "enabled" in fields:
            row.next_run_at = _task_next_run(row.cron or "") if row.enabled else None
        db.flush()
        return row.to_dict()


def delete_task(task_id: int) -> bool:
    init_db()
    with session() as db:
        row = db.query(ScheduledTask).filter(ScheduledTask.id == task_id).first()
        if not row:
            return False
        db.query(TaskRun).filter(TaskRun.task_id == task_id).delete()
        db.delete(row)
        return True


def due_tasks(now: Optional[datetime] = None) -> List[dict]:
    """到点的启用任务。next_run_at 为空的（比如从没算过）视为立刻到期。"""
    from src.core import cron as cron_mod

    now = now or cron_mod.now_local()
    init_db()
    with session() as db:
        rows = (
            db.query(ScheduledTask)
            .filter(ScheduledTask.enabled == 1)
            .filter(
                (ScheduledTask.next_run_at.is_(None)) | (ScheduledTask.next_run_at <= now)
            )
            .order_by(ScheduledTask.next_run_at.asc())
            .all()
        )
        return [r.to_dict() for r in rows]


def finish_task_run(
    task_id: int,
    status: str,
    message: str,
    detail: Optional[dict] = None,
    elapsed: float = 0.0,
    next_run_at: Optional[datetime] = None,
    ran_at: Optional[datetime] = None,
) -> dict:
    """记一次执行：写日志 + 回填任务状态。两件事必须一起做，否则界面会自相矛盾。"""
    from src.core import cron as cron_mod

    ran_at = ran_at or cron_mod.now_local()
    init_db()
    with session() as db:
        task = db.query(ScheduledTask).filter(ScheduledTask.id == task_id).first()
        run = TaskRun(
            task_id=task_id,
            kind=(task.kind if task else ""),
            name=(task.name if task else ""),
            status=status,
            message=(message or "")[:4000],
            detail=detail or {},
            elapsed=float(elapsed or 0),
            started_at=ran_at,
        )
        db.add(run)
        if task:
            task.last_run_at = ran_at
            task.last_status = status
            task.last_message = (message or "")[:4000]
            task.run_count = (task.run_count or 0) + 1
            task.next_run_at = next_run_at
        db.flush()
        return run.to_dict()


def list_task_runs(task_id: Optional[int] = None, limit: int = 40) -> List[dict]:
    init_db()
    with session() as db:
        query = db.query(TaskRun)
        if task_id:
            query = query.filter(TaskRun.task_id == task_id)
        rows = query.order_by(TaskRun.id.desc()).limit(max(1, int(limit))).all()
        return [r.to_dict() for r in rows]


def prune_task_runs(keep: int = 300) -> int:
    """日志只留最近 N 条，防止跑一年后表比正文还大。"""
    init_db()
    keep = max(20, int(keep))
    with session() as db:
        total = db.query(TaskRun).count()
        if total <= keep:
            return 0
        cut = (
            db.query(TaskRun.id)
            .order_by(TaskRun.id.desc())
            .offset(keep)
            .first()
        )
        if not cut:
            return 0
        deleted = db.query(TaskRun).filter(TaskRun.id <= cut[0]).delete()
        return int(deleted or 0)


def heartbeat_scheduler(
    pid: int, host: str, tick_seconds: int = 30, note: str = "", boot_id: str = ""
) -> dict:
    """调度器每轮写一次心跳（单行表）。没心跳 = 没人自动跑任务，界面要如实说。"""
    from src.core import cron as cron_mod

    now = cron_mod.now_local()
    init_db()
    with session() as db:
        row = db.query(SchedulerState).filter(SchedulerState.id == 1).first()
        if not row:
            row = SchedulerState(id=1, started_at=now)
            db.add(row)
        elif boot_id and (row.boot_id or "") != boot_id:
            row.started_at = now  # 换进程了，启动时间要跟着换，否则是假的历史
        row.pid = int(pid or 0)
        row.host = (host or "")[:80]
        if boot_id:
            row.boot_id = boot_id[:40]
        row.enabled = 1
        row.heartbeat_at = now
        row.tick_seconds = int(tick_seconds or 30)
        if note:
            row.note = note[:200]
        db.flush()
        return row.to_dict()


def scheduler_state() -> dict:
    init_db()
    with session() as db:
        row = db.query(SchedulerState).filter(SchedulerState.id == 1).first()
        return row.to_dict() if row else {}
