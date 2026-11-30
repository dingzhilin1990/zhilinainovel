"""本地 TXT 导入 —— 替代"爬排行榜"这种既脆弱又有合规风险的做法。

明确边界：本项目不做站点抓取，只处理用户自己拥有或已获授权的文本。
"""

from __future__ import annotations

import re
from typing import Dict, List

from src.database import repo

# 常见中文章节头：第一章 / 第12章 / 第 3 回 / 卷一 第一章 / Chapter 7
CHAPTER_PATTERNS = [
    re.compile(r"^\s*第\s*[0-9零〇一二三四五六七八九十百千万两]+\s*[章回节]\s*[^\n]{0,40}$", re.M),
    re.compile(r"^\s*(?:Chapter|CHAPTER)\s*\d{1,4}\s*[^\n]{0,40}$", re.M),
]

SPECIAL_HEADS = re.compile(r"^\s*(序章|楔子|引子|尾声|后记|番外)[^\n]{0,30}$", re.M)

# 卷标题：第一卷 / 卷一
VOLUME_HEAD = re.compile(r"^\s*第\s*[0-9零〇一二三四五六七八九十百千万两]+\s*卷[^\n]{0,30}$", re.M)

# 每次匹配前先清掉可能出现的 BOM 和零宽字符
CLEAN = re.compile(r"[\ufeff\u200b\u200c\u200d]")


def normalize_text(text: str) -> str:
    text = CLEAN.sub("", text or "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text


def split_chapters(text: str, min_chars: int = 60) -> List[Dict]:
    """按章节标题切分全文，返回 [{num, title, content}]。

    找不到章节标题时，退化为按 3000 字左右切块，避免整本当成一章。
    """
    text = normalize_text(text)
    if not text.strip():
        return []

    heads: List[tuple] = []
    for pattern in CHAPTER_PATTERNS:
        heads.extend((m.start(), m.group().strip()) for m in pattern.finditer(text))
    heads.extend((m.start(), m.group().strip()) for m in SPECIAL_HEADS.finditer(text))

    # 去掉卷标题（它只是分隔，不算章）
    volume_positions = {m.start() for m in VOLUME_HEAD.finditer(text)}
    heads = [h for h in heads if h[0] not in volume_positions]
    heads.sort(key=lambda x: x[0])

    if not heads:
        return _chunk_by_length(text, min_chars=min_chars)

    # 第一章之前的引言也算一章
    chapters: List[Dict] = []
    if heads[0][0] > min_chars:
        preface = text[: heads[0][0]].strip()
        if len(preface) >= min_chars:
            chapters.append({"num": 1, "title": "引子", "content": preface})

    for idx, (pos, head) in enumerate(heads):
        end = heads[idx + 1][0] if idx + 1 < len(heads) else len(text)
        body = text[pos:end].strip()
        if len(body) < 10:  # 章节标题是强信号，只跳过空壳
            continue
        title = re.sub(r"^第\s*[0-9零〇一二三四五六七八九十百千万两]+\s*[章回节]\s*", "", head).strip()
        chapters.append({"num": len(chapters) + 1, "title": title or head, "content": body})

    for idx, ch in enumerate(chapters, start=1):
        ch["num"] = idx
    return chapters


def _chunk_by_length(text: str, min_chars: int = 60, chunk: int = 3000) -> List[Dict]:
    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    result: List[Dict] = []
    buf: List[str] = []
    size = 0
    for para in paragraphs:
        buf.append(para)
        size += len(para)
        if size >= chunk:
            result.append({"num": len(result) + 1, "title": f"片段 {len(result) + 1}", "content": "\n".join(buf)})
            buf, size = [], 0
    if buf and sum(len(x) for x in buf) >= min_chars:
        result.append({"num": len(result) + 1, "title": f"片段 {len(result) + 1}", "content": "\n".join(buf)})
    return result


def preview(text: str, limit: int = 20) -> Dict:
    """只切分不写库，供 UI 预览。"""
    chapters = split_chapters(text)
    return {
        "count": len(chapters),
        "words": sum(len(c["content"]) for c in chapters),
        "chapters": [
            {"num": c["num"], "title": c["title"], "words": len(c["content"])} for c in chapters[:limit]
        ],
    }


def import_txt(novel_id: int, text: str, overwrite: bool = False) -> Dict:
    """把 TXT 切章后写入小说项目。

    overwrite=False 时跳过已有正文的章节。
    """
    chapters = split_chapters(text)
    if not chapters:
        raise ValueError("没有解析出任何章节，请检查文本编码或章节标题格式")

    existing = {c["num"]: c for c in repo.list_chapters(novel_id, with_content=True)}
    imported, skipped = 0, 0
    for ch in chapters:
        current = existing.get(ch["num"])
        if current and current.get("content") and not overwrite:
            skipped += 1
            continue
        repo.upsert_chapter(novel_id, ch["num"], title=ch["title"], content=ch["content"], status="draft")
        imported += 1

    return {"imported": imported, "skipped": skipped, "total": len(chapters)}
