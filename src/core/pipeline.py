"""创作流水线。

    设定与架构 ──► 章节细纲 ──► 正文（可流式）──► 定稿归档
                                                  ├─ 章节摘要
                                                  ├─ 角色状态
                                                  ├─ 伏笔埋设/回收
                                                  └─ 滚动前情

与"一次调 API 出一段文字"的区别：每一步的产物都落库，下一章生成时重新装配上下文。
"""

from __future__ import annotations

import time
from typing import Dict, Iterator, List, Optional

from src.core import context as ctx_mod
from src.core import genres, llm, prompts
from src.database import repo

DIALOGUE_TONES = {
    "normal": "自然日常",
    "conflict": "剑拔弩张、火药味浓",
    "sweet": "甜蜜暧昧",
    "sad": "悲伤压抑",
    "tense": "紧张刺激",
}

POLISH_LEVELS = {
    "light": "轻微润色（只改错别字、病句，保持原味）",
    "medium": "中等润色（提升文笔与节奏，保留情节）",
    "large": "大幅改写（强化爽点与画面感，可调整叙述顺序）",
    "heavy": "大幅改写（强化爽点与画面感，可调整叙述顺序）",
}


def _log(novel_id: Optional[int], task: str, prompt: str, output: str, started: float) -> None:
    repo.log_usage(novel_id, task, len(prompt), len(output), round(time.time() - started, 1))


# ---------------------------------------------------------------- 设定与架构


def bootstrap(novel_id: int, batch: int = 12) -> Dict:
    """生成简介/世界观/文风/角色/伏笔 + 首批章节细纲，并写入数据库。"""
    novel = repo.get_novel(novel_id)
    if not novel:
        raise ValueError("小说不存在")

    messages = prompts.bible_messages(novel, batch=batch)
    started = time.time()
    data = llm.chat_json(messages, max_tokens=5000)
    _log(novel_id, "bootstrap", str(messages), str(data), started)

    fields = {}
    for key in ("synopsis", "worldview", "style"):
        value = (data.get(key) or "").strip()
        if value:
            fields[key] = value
    # 用户没填主题时，用 AI 拟的补上不写入；title 保持用户输入
    if fields:
        repo.update_novel(novel_id, **fields)

    characters = [c for c in (data.get("characters") or []) if isinstance(c, dict) and c.get("name")]
    if characters:
        repo.replace_characters(novel_id, characters)

    foreshadows = [f for f in (data.get("foreshadows") or []) if isinstance(f, dict) and f.get("title")]
    if foreshadows:
        repo.replace_foreshadows(novel_id, foreshadows)

    chapters = _clean_chapters(data.get("chapters") or [])
    if chapters:
        repo.bulk_upsert_chapters(novel_id, chapters)

    return {
        "novel": repo.get_novel(novel_id),
        "characters": repo.list_characters(novel_id),
        "foreshadows": repo.list_foreshadows(novel_id),
        "chapters": repo.list_chapters(novel_id),
    }


def _clean_chapters(raw: List) -> List[Dict]:
    out = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            num = int(item.get("num") or 0)
        except (TypeError, ValueError):
            continue
        if num <= 0:
            continue
        out.append(
            {
                "num": num,
                "title": (item.get("title") or "").strip(),
                "beat": (item.get("beat") or "").strip(),
                "hook": (item.get("hook") or "").strip(),
            }
        )
    return sorted(out, key=lambda x: x["num"])


def plan_chapters(novel_id: int, start: int, count: int) -> Dict:
    """续规划章节细纲。已有正文的章节不会被覆盖。"""
    novel = repo.get_novel(novel_id)
    if not novel:
        raise ValueError("小说不存在")
    count = max(1, min(int(count), 20))

    existing = repo.list_chapters(novel_id, with_content=True)
    messages = prompts.chapter_plan_messages(novel, existing, start, count)
    started = time.time()
    data = llm.chat_json(messages, max_tokens=4000)
    _log(novel_id, "plan", str(messages), str(data), started)

    planned = _clean_chapters(data.get("chapters") or [])
    upper = start + count - 1
    # 已有正文的章节不能被重新规划覆盖掉细纲
    protected = {c["num"] for c in existing if (c.get("content") or "").strip()}
    kept = [c for c in planned if start <= c["num"] <= upper and c["num"] not in protected]
    if kept:
        repo.bulk_upsert_chapters(novel_id, kept)

    return {
        "planned": kept,
        "skipped": [c["num"] for c in planned if c not in kept],
        "chapters": repo.list_chapters(novel_id),
    }


# ---------------------------------------------------------------- 正文


def ensure_chapter(novel_id: int, num: int) -> Dict:
    chapter = repo.get_chapter(novel_id, num)
    if chapter:
        return chapter
    return repo.upsert_chapter(novel_id, num, title="", beat="", status="planned")


def _chapter_view(novel: Dict, chapter: Dict) -> Dict:
    return {
        "num": chapter["num"],
        "title": chapter.get("title") or "",
        "beat": chapter.get("beat") or "",
        "hook": chapter.get("hook") or "",
        "target_words": novel.get("words_per_chapter") or 2500,
    }


def write_chapter(
    novel_id: int,
    num: int,
    instruction: str = "",
    stream: bool = False,
    mode: str = "write",
    feedback: str = "",
    extra_words: int = 1200,
) -> str | Iterator[str]:
    """写/重写/续写章节正文。

    stream=True 时返回生成器，产出正文片段，结束后自动落库。
    """
    novel = repo.get_novel(novel_id)
    if not novel:
        raise ValueError("小说不存在")
    chapter = ensure_chapter(novel_id, num)
    view = _chapter_view(novel, chapter)
    story = ctx_mod.build_context(novel_id, num, include_prev=True, novel=novel)
    context_block = story.render()
    due = story.due_foreshadows

    if mode == "rewrite":
        messages = prompts.rewrite_messages(novel, view, context_block, feedback or instruction or "整体重写，提升质量", due)
        target = int(view["target_words"])
    elif mode == "continue":
        messages = prompts.continue_messages(novel, view, context_block, chapter.get("content") or "", extra_words)
        target = int(extra_words)
    else:
        messages = prompts.chapter_write_messages(novel, view, context_block, instruction, due)
        target = int(view["target_words"])

    started = time.time()

    def _finish(text: str) -> str:
        # llm 层已做流式过滤；这里再兜一次底，保证落库内容永远干净
        text = llm.strip_think(text or "").strip()
        # 覆盖之前先留档，重写写废了还能退回去
        if (chapter.get("content") or "").strip():
            repo.snapshot_chapter(novel_id, num, source=mode)
        if mode == "continue":
            merged = ((chapter.get("content") or "").rstrip() + "\n\n" + text).strip()
        else:
            merged = text
        repo.upsert_chapter(novel_id, num, content=merged, status="draft")
        _log(novel_id, f"write:{mode}", str(messages), merged, started)
        return merged

    if not stream:
        text = llm.chat(messages, max_tokens=target + 600)
        return _finish(text)

    def _generator() -> Iterator[str]:
        buf: List[str] = []
        for piece in llm.chat_stream(messages, max_tokens=target + 600):
            buf.append(piece)
            yield piece
        _finish("".join(buf))

    return _generator()


# ---------------------------------------------------------------- 定稿归档


def finalize_chapter(novel_id: int, num: int, use_ai: bool = True) -> Dict:
    """定稿：提取摘要/角色变化/伏笔，写回记忆，并更新滚动前情。"""
    novel = repo.get_novel(novel_id)
    chapter = repo.get_chapter(novel_id, num)
    if not novel or not chapter:
        raise ValueError("小说或章节不存在")
    content = (chapter.get("content") or "").strip()
    if not content:
        raise ValueError("本章还没有正文，无法定稿")

    open_fs = [f for f in repo.list_foreshadows(novel_id) if f["status"] == "open"]
    summary = ""
    events: List[str] = []
    updates: List[Dict] = []
    new_fs: List[Dict] = []
    paid_fs: List[Dict] = []

    if use_ai:
        started = time.time()
        data = llm.chat_json(prompts.finalize_messages(novel, chapter, open_fs), max_tokens=1500)
        _log(novel_id, "finalize", content[:500], str(data), started)
        summary = (data.get("summary") or "").strip()
        events = [e for e in (data.get("events") or []) if isinstance(e, str)]
        updates = [u for u in (data.get("character_updates") or []) if isinstance(u, dict) and u.get("name")]
        new_fs = [f for f in (data.get("new_foreshadows") or []) if isinstance(f, dict) and f.get("title")]
        paid_fs = [f for f in (data.get("paid_foreshadows") or []) if isinstance(f, dict) and f.get("title")]

    if not summary:
        summary = content[:120].replace("\n", " ") + "……"

    repo.upsert_chapter(novel_id, num, summary=summary, status="final")

    for upd in updates:
        repo.update_character_status(novel_id, upd["name"], (upd.get("status_note") or "").strip())

    for item in new_fs:
        title = item["title"].strip()
        exists = any(f["title"] == title for f in repo.list_foreshadows(novel_id))
        if exists:
            continue
        payoff = item.get("payoff_chapter") or 0
        try:
            payoff = int(payoff)
        except (TypeError, ValueError):
            payoff = 0
        repo.upsert_foreshadow(
            novel_id,
            {
                "title": title,
                "detail": item.get("detail") or "",
                "plant_chapter": num,
                "payoff_chapter": payoff or num + 5,
            },
        )

    for item in paid_fs:
        repo.pay_foreshadow_by_title(novel_id, item["title"].strip(), item.get("resolution") or "")

    rolling = _append_rolling(novel_id, num, summary)

    # 定稿后给出"下一章写哪"的建议，UI 用它可以一键接续
    chapters = repo.list_chapters(novel_id)
    next_num = next(
        (c["num"] for c in chapters if c["num"] > num and not c.get("word_count")),
        num + 1,
    )

    return {
        "chapter": repo.get_chapter(novel_id, num),
        "summary": summary,
        "events": events,
        "character_updates": updates,
        "new_foreshadows": new_fs,
        "paid_foreshadows": paid_fs,
        "rolling_summary": rolling,
        "next_num": next_num,
    }


def _append_rolling(novel_id: int, num: int, summary: str) -> str:
    state = repo.get_state(novel_id)
    rolling = (state.get("rolling_summary") or "").strip()
    line = f"第{num}章：{summary}"
    rolling = (rolling + "\n" + line).strip() if rolling else line

    # 前情过长则压缩，避免上下文预算被吃满
    if len(rolling) > int(1200 * 1.6):
        try:
            rolling = llm.chat(prompts.compress_messages(rolling, 1200), max_tokens=1500, temperature=0.3)
        except llm.LLMError:
            rolling = rolling[-1600:]
    repo.update_state(novel_id, rolling_summary=rolling, last_chapter=num)
    return rolling


# ---------------------------------------------------------------- 审校


def review(novel_id: int, from_num: int = 1, to_num: int = 0, max_chapters: int = 5) -> Dict:
    """一致性审校：取最近若干章做交叉检查。"""
    novel = repo.get_novel(novel_id)
    if not novel:
        raise ValueError("小说不存在")
    chapters = [c for c in repo.list_chapters(novel_id, with_content=True) if c.get("content")]
    if not chapters:
        return {"score": 0, "issues": [], "summary": "还没有正文可审校"}

    chapters = [c for c in chapters if c["num"] >= from_num]
    if to_num:
        chapters = [c for c in chapters if c["num"] <= to_num]
    chapters = chapters[-max_chapters:]

    started = time.time()
    data = llm.chat_json(
        prompts.review_messages(novel, chapters, repo.list_characters(novel_id), repo.list_foreshadows(novel_id)),
        max_tokens=2500,
    )
    _log(novel_id, "review", str(chapters), str(data), started)

    def _score(value) -> int:
        try:
            return max(0, min(100, int(value)))
        except (TypeError, ValueError):
            return 0

    return {
        "score": _score(data.get("score")),
        "issues": data.get("issues") or [],
        "summary": data.get("summary") or "",
        "chapters": [c["num"] for c in chapters],
    }


# ---------------------------------------------------------------- 拆书


def decompose(text: str) -> Dict:
    """把已有文本反推成可复用的创作设定。"""
    text = (text or "").strip()
    if len(text) < 200:
        raise ValueError("文本太短，至少 200 字")
    started = time.time()
    data = llm.chat_json(prompts.decompose_messages(text), max_tokens=3000)
    _log(None, "decompose", text[:500], str(data), started)
    data.setdefault("characters", [])
    data.setdefault("foreshadows", [])
    data.setdefault("chapters", [])
    return data


def import_decomposed(novel_id: int, data: Dict) -> Dict:
    """把拆书结果写入一个小说项目。"""
    fields = {k: data.get(k) for k in ("synopsis", "worldview", "style") if data.get(k)}
    if data.get("genre"):
        fields["genre"] = data["genre"]
    if fields:
        repo.update_novel(novel_id, **fields)
    if data.get("characters"):
        repo.replace_characters(novel_id, data["characters"])
    if data.get("foreshadows"):
        repo.replace_foreshadows(novel_id, data["foreshadows"])
    chapters = _clean_chapters(data.get("chapters") or [])
    if chapters:
        repo.bulk_upsert_chapters(novel_id, chapters)
    return repo.get_novel(novel_id)


# ---------------------------------------------------------------- 辅助功能


def polish(content: str, level: str = "medium") -> str:
    content = (content or "").strip()
    if not content:
        raise ValueError("内容为空")
    started = time.time()
    text = llm.chat(prompts.polish_messages(content, level, POLISH_LEVELS), max_tokens=len(content) + 800)
    _log(None, "polish", content[:500], text, started)
    return text


def dialogue(character1: str, character2: str, context: str, emotion: str = "normal") -> str:
    started = time.time()
    text = llm.chat(
        prompts.dialogue_messages(character1, character2, context, emotion, DIALOGUE_TONES),
        max_tokens=1200,
    )
    _log(None, "dialogue", context[:300], text, started)
    return text


def analyze(content: str, genre: Optional[str] = None) -> Dict:
    started = time.time()
    data = llm.chat_json(prompts.analyze_messages(content, genre), max_tokens=2500)
    _log(None, "analyze", content[:500], str(data), started)
    data["emotion_points"] = _normalize_points(data.get("emotion_points"))
    return data


def _normalize_points(raw) -> List[Dict]:
    """把模型给的情绪采样点洗成 [{pos,tension,label}]，越界值夹到 0-100。

    模型偶尔会把 pos 写成 0-1 的小数，这里统一换算成百分比。
    """
    points: List[Dict] = []
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        try:
            pos = float(item.get("pos") or 0)
            tension = float(item.get("tension") or 0)
        except (TypeError, ValueError):
            continue
        if pos <= 1.0 and tension > 1:
            pos *= 100
        elif pos <= 1.0 and tension <= 1:
            pos *= 100
            tension *= 100
        points.append(
            {
                "pos": max(0.0, min(100.0, pos)),
                "tension": max(0.0, min(100.0, tension)),
                "label": str(item.get("label") or "")[:12],
            }
        )
    points.sort(key=lambda p: p["pos"])
    return points


def scene(location: str, time: str, mood: str, events: Optional[List[str]] = None, words: int = 400) -> str:
    started = time.time()
    text = llm.chat(prompts.scene_messages(location, time, mood, events or [], words), max_tokens=words * 2 + 400)
    _log(None, "scene", f"{location}/{mood}", text, started)
    return text


def names(genre: str, kind: str, count: int = 10, style_hint: str = "") -> List[Dict]:
    started = time.time()
    data = llm.chat_json(prompts.names_messages(genre, kind, count, style_hint), max_tokens=1200)
    _log(None, "names", f"{genre}/{kind}", str(data)[:300], started)
    rows = data.get("names") if isinstance(data, dict) else data
    out: List[Dict] = []
    for item in rows or []:
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip()
            note = str(item.get("note") or "").strip()
        else:
            name, note = str(item).strip(), ""
        if name:
            out.append({"name": name, "note": note})
    return out[: max(1, count)]


# ---------------------------------------------------------------- 剧情多线推演


def _clean_branches(raw, limit: int = 4) -> List[Dict]:
    """把模型返回的分支洗干净：节拍必须是非空字符串，fit 归一到 0-100。"""
    out: List[Dict] = []
    rows = raw if isinstance(raw, list) else (raw or {}).get("branches") or []
    for item in rows:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        beats = [str(b).strip() for b in (item.get("beats") or []) if str(b).strip()]
        try:
            fit = int(float(item.get("fit") or 0))
        except (TypeError, ValueError):
            fit = 0
        out.append(
            {
                "title": title[:20],
                "summary": str(item.get("summary") or "").strip()[:120],
                "beats": beats[:6],
                "choice": str(item.get("choice") or "").strip()[:120],
                "change": str(item.get("change") or "").strip()[:120],
                "risk": str(item.get("risk") or "").strip()[:120],
                "hook": str(item.get("hook") or "").strip()[:40],
                "fit": max(0, min(100, fit)),
            }
        )
    return out[:limit]


def fork_branches(novel_id: int, num: int, count: int = 3) -> Dict:
    """给第 num 章推演几条互斥走向，落库后返回。不碰正文。"""
    novel = repo.get_novel(novel_id)
    if not novel:
        raise ValueError("小说不存在")
    chapter = ensure_chapter(novel_id, num)
    view = _chapter_view(novel, chapter)
    story = ctx_mod.build_context(novel_id, num, include_prev=True, novel=novel)

    started = time.time()
    data = llm.chat_json(
        prompts.fork_messages(novel, view, story.render(), count),
        max_tokens=2600,
    )
    _log(novel_id, "fork", str(num), str(data)[:400], started)
    branches = _clean_branches(data, limit=max(1, count))
    if branches:
        repo.save_branches(novel_id, num, branches)
    return {"num": num, "branches": branches, "count": len(branches)}


def adopt_branch(novel_id: int, num: int, branch_id: int) -> Dict:
    """把一条走向落成本章细纲。

    只改 beat / hook，不动正文；正文怎么写仍由作者点「生成」决定。
    """
    row = repo.adopt_branch(novel_id, num, branch_id)
    if not row:
        raise ValueError("分支不存在")
    payload = row.get("payload") or {}
    beats = payload.get("beats") or []
    beat = "；".join(beats) if beats else (payload.get("summary") or payload.get("title") or "")
    hook = payload.get("hook") or ""
    repo.upsert_chapter(novel_id, num, beat=beat, hook=hook)
    return {"chapter": repo.get_chapter(novel_id, num), "beat": beat, "hook": hook}


# ---------------------------------------------------------------- 烂尾续写


def _slice_for_analysis(text: str) -> tuple:
    """取开头 + 结尾两段。

    开头给世界观与人设打底，结尾给断点与未回收线索。中段流水账对续写没帮助，
    全塞进去只会把真正重要的信息挤掉。
    """
    text = text or ""
    if len(text) <= 16000:
        return text, text
    return text[:7000], text[-11000:]


def _clean_continuation(data: dict) -> Dict:
    """把续写报告洗干净：字段缺失给默认值，脏条目丢掉。"""
    characters = []
    for item in data.get("characters") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        characters.append(
            {
                "name": name[:30],
                "role": str(item.get("role") or "配角")[:10],
                "personality": str(item.get("personality") or "")[:120],
                "motivation": str(item.get("motivation") or "")[:120],
                "ability": str(item.get("ability") or "")[:120],
                "speech_style": str(item.get("speech_style") or "")[:80],
                "status_note": str(item.get("status_note") or "")[:200],
                "arc": str(item.get("arc") or "")[:200],
            }
        )

    threads = []
    for item in data.get("threads") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        try:
            chapter = int(item.get("chapter") or 0)
        except (TypeError, ValueError):
            chapter = 0
        threads.append(
            {"title": title[:60], "detail": str(item.get("detail") or "")[:200], "chapter": chapter}
        )

    directions = []
    for item in data.get("directions") or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        directions.append(
            {
                "title": title[:20],
                "desc": str(item.get("desc") or item.get("summary") or "")[:240],
                "risk": str(item.get("risk") or "")[:120],
            }
        )

    return {
        "genre": str(data.get("genre") or "").strip()[:20],
        "summary": str(data.get("summary") or "").strip()[:3000],
        "breakpoint_note": str(data.get("breakpoint_note") or "").strip()[:600],
        "style": str(data.get("style") or "").strip()[:600],
        "characters": characters[:6],
        "threads": threads[:8],
        "directions": directions[:3],
    }


def analyze_unfinished(
    text: str,
    title: str = "",
    genre: str = "",
    source_note: str = "",
) -> Dict:
    """读一本没写完的书，产出可续写的结构化报告（不建项目、不动数据库）。"""
    from src.crawler import importer

    text = (text or "").strip()
    if len(text) < 1000:
        raise ValueError("原文太短：至少 1000 字才能看出情节走向")

    parts = importer.split_chapters(text)
    head, tail = _slice_for_analysis(text)
    started = time.time()
    data = llm.chat_json(
        prompts.continue_analyze_messages(title, genre, head, tail, len(parts), len(text)),
        max_tokens=4200,
    )
    _log(None, "continue-analyze", text[:400], str(data)[:400], started)

    report = _clean_continuation(data if isinstance(data, dict) else {})
    report["chapters"] = len(parts)
    report["chars_analyzed"] = len(text)
    report["source_note"] = (source_note or title or "")[:200]
    if not report["summary"]:
        report["summary"] = text[:300].replace("\n", " ") + "……"
    return report


def import_unfinished(
    text: str,
    report: Dict,
    title: str = "",
    genre: str = "",
    length: str = "长篇",
    words_per_chapter: int = 2500,
    extra_chapters: int = 0,
) -> Dict:
    """把原作导入成一个项目：正文原样保留（标为已定稿），设定与线索写进台账。

    原作章节标 final 是刻意的：它们不是我们要改的稿子，而是"既成事实"。
    这样写新章时上下文装配会把它当作已发生内容，不会当成待写草稿。
    """
    from src.crawler import importer

    text = (text or "").strip()
    if not text:
        raise ValueError("原文为空")
    parts = importer.split_chapters(text)
    if not parts:
        raise ValueError("没能切出章节，检查一下文本里有没有章节标题")

    final_genre = (genre or report.get("genre") or genres.DEFAULT_GENRE).strip()
    if final_genre not in genres.GENRE_GENES:
        final_genre = genres.DEFAULT_GENRE
    target = len(parts) + max(0, int(extra_chapters))

    created = repo.create_novel(
        title=(title or "续写·未命名").strip()[:200],
        genre=final_genre,
        theme=(report.get("summary") or "")[:150],
        length=length,
        synopsis=(report.get("summary") or "")[:1000],
        style=(report.get("style") or "")[:800],
        target_chapters=target,
        words_per_chapter=words_per_chapter,
    )
    nid = created["id"]

    if report.get("characters"):
        repo.replace_characters(nid, report["characters"])
    threads = [
        {
            "title": t.get("title"),
            "detail": t.get("detail") or "",
            "plant_chapter": int(t.get("chapter") or 0),
            "payoff_chapter": 0,          # 计划未定：不主动催收，避免模型硬塞
            "status": "open",
        }
        for t in (report.get("threads") or [])
        if isinstance(t, dict) and t.get("title")
    ]
    if threads:
        repo.replace_foreshadows(nid, threads)

    for index, part in enumerate(parts, 1):
        repo.upsert_chapter(
            nid,
            index,
            title=(part.get("title") or f"第{index}章")[:200],
            content=part.get("content") or "",
            status="final",
        )

    # 前情摘要直接吃报告，让第 N+1 章的上下文一开始就是"读过的"
    repo.update_state(nid, rolling_summary=(report.get("summary") or "")[:1600], last_chapter=len(parts))
    repo.save_continuation_report(
        nid,
        {
            **report,
            "chapters_imported": len(parts),
            "source_note": report.get("source_note") or (title or ""),
        },
    )

    return {
        "novel": repo.get_novel(nid),
        "report": repo.get_continuation_report(nid),
        "imported_chapters": len(parts),
        "next_num": len(parts) + 1,
    }


def plan_continuation(novel_id: int, start: int, count: int, extra: str = "") -> Dict:
    """按续写报告规划后续章节（与前作不冲突）。"""
    novel = repo.get_novel(novel_id)
    if not novel:
        raise ValueError("小说不存在")
    report = repo.get_continuation_report(novel_id) or {
        "summary": repo.get_state(novel_id).get("rolling_summary") or "",
    }
    count = max(1, min(int(count), 20))
    started = time.time()
    data = llm.chat_json(
        prompts.continue_outline_messages(novel, report, start, count, extra),
        max_tokens=4000,
    )
    _log(novel_id, "continue-plan", f"{start}/{count}", str(data)[:400], started)

    planned = _clean_chapters(data.get("chapters") or [])
    upper = start + count - 1
    existing = repo.list_chapters(novel_id, with_content=True)
    protected = {c["num"] for c in existing if (c.get("content") or "").strip()}
    kept = [c for c in planned if start <= c["num"] <= upper and c["num"] not in protected]
    if kept:
        repo.bulk_upsert_chapters(novel_id, kept)
    return {"planned": kept, "chapters": repo.list_chapters(novel_id)}


# ---------------------------------------------------------------- 素材推荐


def _clean_materials(raw, count: int = 12) -> List[Dict]:
    """把模型返回的素材洗干净：类别归位、去重、每类最多 4 条。"""
    rows = raw if isinstance(raw, list) else (raw or {}).get("materials") or []
    seen = set()
    buckets: Dict[str, List[Dict]] = {k: [] for k in prompts.MATERIAL_KINDS}
    for item in rows:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if len(text) < 6 or text in seen:
            continue
        kind = str(item.get("kind") or "").strip().lower()
        if kind not in prompts.MATERIAL_KINDS:
            kind = "bridge"
        seen.add(text)
        buckets[kind].append(
            {
                "kind": kind,
                "text": text[:160],
                "hint": str(item.get("where") or item.get("hint") or "").strip()[:20],
                "why": str(item.get("why") or "").strip()[:80],
            }
        )

    out: List[Dict] = []
    for kind in prompts.MATERIAL_KINDS:
        out.extend(buckets[kind][:4])
    # 模型可能只给了两三类，数量不足时按原顺序补齐，别让用户看到空白的格子
    if len(out) < count:
        used = {item["text"] for item in out}
        for item in rows:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or "").strip()
            if len(text) < 6 or text in used:
                continue
            used.add(text)
            out.append(
                {
                    "kind": str(item.get("kind") or "bridge").lower()
                    if str(item.get("kind") or "").lower() in prompts.MATERIAL_KINDS
                    else "bridge",
                    "text": text[:160],
                    "hint": str(item.get("where") or "").strip()[:20],
                    "why": str(item.get("why") or "").strip()[:80],
                }
            )
            if len(out) >= count:
                break
    return out[:count]


def recommend_materials(novel_id: int, num: int, count: int = 12, use_genes: bool = True) -> Dict:
    """给第 num 章推荐素材，并落库。返回本次推荐结果（含已存条目）。"""
    novel = repo.get_novel(novel_id)
    if not novel:
        raise ValueError("小说不存在")
    chapter = ensure_chapter(novel_id, num)
    story = ctx_mod.build_context(novel_id, num, include_prev=True, novel=novel)
    genes = []
    if use_genes:
        genes = repo.list_genes(kind="hook", genre=novel.get("genre"), limit=4)
        if not genes:
            genes = repo.list_genes(kind="hook", limit=4)

    started = time.time()
    data = llm.chat_json(
        prompts.materials_messages(novel, chapter, story.render(), genes, count),
        max_tokens=2600,
    )
    _log(novel_id, "materials", str(num), str(data)[:400], started)
    items = _clean_materials(data, count=max(4, count))
    saved = repo.save_materials(novel_id, num, items, replace=True) if items else []
    return {"num": num, "count": len(saved), "materials": saved, "rejected": max(0, len(items) - len(saved))}


# ---------------------------------------------------------------- 灵感


def ideas(seed: str, genre: str, count: int = 5, platform: str = "") -> List[Dict]:
    started = time.time()
    data = llm.chat_json(
        prompts.ideas_messages(seed, genre, count, platform), max_tokens=2000
    )
    _log(None, "ideas", seed, str(data)[:300], started)
    rows = data.get("ideas") if isinstance(data, dict) else data
    out: List[Dict] = []
    for item in rows or []:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        out.append(
            {
                "title": title[:24],
                "opening": str(item.get("opening") or "").strip()[:200],
                "twist": str(item.get("twist") or "").strip()[:120],
                "why": str(item.get("why") or "").strip()[:120],
                "cost": str(item.get("cost") or "").strip()[:8],
            }
        )
    return out[: max(1, count)]


# ---------------------------------------------------------------- 风格指纹（文章基因提取）


def _str_list(raw, limit: int = 8, width: int = 60) -> List[str]:
    """把模型给的各种形状洗成去重字符串数组（字符串 / 对象 / None 都吃）。"""
    if isinstance(raw, str):
        raw = [raw]
    out: List[str] = []
    for item in raw or []:
        if isinstance(item, dict):
            item = item.get("name") or item.get("text") or item.get("point") or ""
        text = str(item or "").strip()
        if text and text not in out:
            out.append(text[:width])
    return out[:limit]


def _clean_style(data, author: str = "", era: str = "") -> Dict:
    """把风格指纹洗成固定结构。

    固定结构的意义：套用基因时要拼成提示词，字段缺失就直接跳过那一行，
    不能因为模型少给一个 key 就整段崩掉。
    """
    src = data if isinstance(data, dict) else {}

    def sub(key: str, fields: tuple) -> Dict[str, str]:
        block = src.get(key) if isinstance(src.get(key), dict) else {}
        return {f: str(block.get(f) or "").strip()[:200] for f in fields}

    diction = sub("diction", ("register",))
    raw_diction = src.get("diction") if isinstance(src.get("diction"), dict) else {}
    diction["favored"] = _str_list(raw_diction.get("favored"), 10, 12)
    diction["banned"] = _str_list(raw_diction.get("banned"), 6, 12)

    evidence: List[Dict] = []
    for item in src.get("evidence") or []:
        if not isinstance(item, dict):
            continue
        point = str(item.get("point") or "").strip()
        quote = str(item.get("quote") or "").strip()
        if point:
            evidence.append({"point": point[:60], "quote": quote[:20]})

    profile = {
        "author": str(src.get("author") or author or "").strip()[:40],
        "era": str(src.get("era") or era or "").strip()[:60],
        "signature": _str_list(src.get("signature"), 5, 20),
        "syntax": sub("syntax", ("sentence", "punctuation", "paragraph")),
        "diction": diction,
        "imagery": _str_list(src.get("imagery"), 6, 30),
        "narration": sub("narration", ("person", "distance", "interior")),
        "rhythm": str(src.get("rhythm") or "").strip()[:180],
        "opening": str(src.get("opening") or "").strip()[:180],
        "closing": str(src.get("closing") or "").strip()[:180],
        "devices": _str_list(src.get("devices"), 6, 100),
        "avoid": _str_list(src.get("avoid"), 6, 100),
        "evidence": evidence[:6],
        "brief": str(src.get("brief") or "").strip()[:600],
    }

    if not profile["brief"]:
        # 模型偶尔只给结构不给 brief：这里自己拼一份，保证「套用到本书」有东西可写
        bits = []
        if profile["signature"]:
            bits.append("风格标签：" + "、".join(profile["signature"]))
        for key, label in (("syntax", "句法"), ("narration", "叙述"), ("diction", "用词")):
            row = profile[key]
            text = "；".join(f"{k}={v}" for k, v in row.items() if isinstance(v, str) and v)
            if text:
                bits.append(f"{label}：{text}")
        if profile["imagery"]:
            bits.append("意象取材：" + "、".join(profile["imagery"]))
        if profile["devices"]:
            bits.append("手法：" + "、".join(profile["devices"]))
        if profile["avoid"]:
            bits.append("忌：" + "、".join(profile["avoid"]))
        profile["brief"] = "。".join(bits)[:600]

    return profile


def extract_style(samples: str, author: str = "", era: str = "") -> Dict:
    """投喂某位作家的原文，蒸馏出可执行的风格指纹。

    只吃样本，不写正文，产出是一个 dict —— 落库、试笔、套用都基于它。
    """
    text = (samples or "").strip()
    if len(text) < 200:
        raise ValueError("样本太短（至少 200 字）。风格要靠足够的句法样本才看得出来。")
    started = time.time()
    data = llm.chat_json(prompts.style_messages(text[:24000], author, era), max_tokens=3200)
    _log(None, "style", f"{author}/{len(text)}字", str(data)[:400], started)
    return _clean_style(data, author, era)


def imitate_style(profile: Dict, prompt: str, words: int = 300) -> str:
    """照指纹试笔，用来验「像不像」。"""
    if not (profile or {}).get("brief"):
        raise ValueError("这份风格指纹还是空的，先做一次提取。")
    started = time.time()
    text = llm.chat(prompts.imitate_messages(profile, prompt, words), max_tokens=words * 2 + 600)
    _log(None, "imitate", prompt[:200], text, started)
    return text


# ---------------------------------------------------------------- 文言


def _clean_classical(data) -> Dict:
    src = data if isinstance(data, dict) else {}
    lines: List[Dict] = []
    for item in src.get("lines") or []:
        if not isinstance(item, dict):
            continue
        left = str(item.get("src") or "").strip()
        right = str(item.get("dst") or "").strip()
        if not (left or right):
            continue
        lines.append({"src": left[:400], "dst": right[:600], "note": str(item.get("note") or "").strip()[:200]})

    def pairs(key: str, fields: tuple) -> List[Dict]:
        out = []
        for item in src.get(key) or []:
            if not isinstance(item, dict):
                continue
            row = {f: str(item.get(f) or "").strip()[:200] for f in fields}
            if any(row.values()):
                out.append(row)
        return out[:40]

    return {
        "style_note": str(src.get("style_note") or "").strip()[:200],
        "lines": lines[:80],
        "glossary": pairs("glossary", ("word", "mean")),
        "allusions": pairs("allusions", ("name", "from", "use")),
        "summary": str(src.get("summary") or "").strip()[:200],
        "reusable": _str_list(src.get("reusable"), 8, 120),
        "polished": str(src.get("polished") or "").strip(),
    }


def classical(text: str, mode: str = "to_modern", era: str = "明清") -> Dict:
    """文言三件事：对译、改写、赏析。"""
    body = (text or "").strip()
    if len(body) < 8:
        raise ValueError("文本太短。")
    if mode not in prompts.CLASSICAL_MODES:
        mode = "to_modern"
    started = time.time()
    data = llm.chat_json(prompts.classical_messages(body, mode, era), max_tokens=4000)
    _log(None, f"classical/{mode}", body[:200], str(data)[:300], started)
    return _clean_classical(data)
