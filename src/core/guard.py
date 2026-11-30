"""写前守卫与写后体检。

长篇崩掉通常不是"文笔差"，而是几件小事没做：

- 没细纲就直接写 → 写到一半不知道往哪走；
- 上一章没定稿就开下一章 → 前情摘要、角色状态、伏笔台账全是旧的，
  模型等于在失忆状态下续写；
- 写完没回头看 → 半截断章、大纲词漏进正文、角色说出他不该知道的事。

参考 zenstory-ai/oh-story-claudecode 的读写守卫：**能提前拦的别等写完再返工**。
这里的检查都是本地判断，不调模型、不花钱。
"""

from __future__ import annotations

from typing import Dict, List, Optional

from src.core import deslop
from src.database import repo

# 大纲/工作词一旦漏进正文，说明生成时串了台
OUTLINE_WORDS = ("本章要写", "本章任务", "细纲", "结尾钩子", "（待补）", "[待补]", "【本章")


def _issue(level: str, title: str, detail: str, fix: str = "") -> Dict:
    return {"level": level, "title": title, "detail": detail, "fix": fix}


def preflight(novel_id: int, num: int) -> Dict:
    """动笔前的检查清单。levels: error / warn / info。"""
    novel = repo.get_novel(novel_id) or {}
    chapters = repo.list_chapters(novel_id, with_content=True)
    chapter = next((c for c in chapters if c["num"] == num), None)
    issues: List[Dict] = []

    if chapter is None:
        issues.append(
            _issue("error", "第 %d 章不存在" % num, "该章还没有建档，先在大纲页生成细纲。", "去大纲页规划")
        )
    else:
        if not (chapter.get("beat") or "").strip():
            issues.append(
                _issue(
                    "warn",
                    "本章还没有细纲",
                    "没有细纲就动笔，模型只能按前文惯性推进，容易写成温吞水。",
                    "补一句「本章要写」再生成",
                )
            )
        if not (chapter.get("hook") or "").strip():
            issues.append(_issue("info", "没有结尾钩子", "补一个钩子，生成时会照着收尾。", ""))

    written = [c for c in chapters if (c.get("word_count") or 0) > 0 and c["num"] < num]
    if written:
        prev = written[-1]
        if (prev.get("status") or "") != "final":
            issues.append(
                _issue(
                    "warn",
                    "第 %d 章还没定稿" % prev["num"],
                    "定稿才会提取前情摘要、更新角色状态与伏笔台账。不定稿就写下一章，等于在旧记忆上续写。",
                    "回写作台点「定稿」",
                )
            )

    # 伏笔到期
    from src.core import context as ctx_mod

    due = ctx_mod.due_foreshadows(repo.list_foreshadows(novel_id), num)
    if due:
        overdue = [f for f in due if (f.get("payoff_chapter") or 0) and f["payoff_chapter"] < num]
        detail = "、".join(f.get("title") or "" for f in due[:4])
        issues.append(
            _issue(
                "warn" if overdue else "info",
                "本章该收 %d 个伏笔" % len(due),
                detail + ("（含逾期）" if overdue else ""),
                "生成时已自动注入强制指令",
            )
        )

    # 角色真相揭示章到期
    chars = repo.list_characters(novel_id)
    due_secrets = [
        c
        for c in chars
        if (c.get("secrets") or "").strip() and (c.get("reveal_chapter") or 0) == num
    ]
    for c in due_secrets:
        issues.append(
            _issue(
                "info",
                "%s 的真相计划在本章揭示" % c.get("name"),
                (c.get("secrets") or "")[:80],
                "已在提示词里标为「可揭示」",
            )
        )

    blocking = [i for i in issues if i["level"] == "error"]
    return {"num": num, "ok": not blocking, "issues": issues, "book": novel.get("title") or ""}


def postcheck(novel_id: int, num: int, content: Optional[str] = None) -> Dict:
    """写完之后的自动体检。"""
    novel = repo.get_novel(novel_id) or {}
    chapter = repo.get_chapter(novel_id, num) or {}
    text = (content if content is not None else chapter.get("content") or "").strip()
    target = int(chapter.get("target_words") or novel.get("words_per_chapter") or 2500)
    issues: List[Dict] = []

    if not text:
        return {
            "num": num,
            "ok": False,
            "words": 0,
            "target": target,
            "issues": [_issue("error", "本章没有正文", "生成失败或内容为空。", "重试一次")],
            "deslop": deslop.scan(""),
        }

    words = len(text)
    if words < target * 0.6:
        issues.append(
            _issue(
                "warn",
                "字数明显偏少",
                "现在 %d 字，目标 %d 字。" % (words, target),
                "用「续写」补齐，或降低本书每章目标",
            )
        )

    tail = text.rstrip()
    if tail and tail[-1] not in "。！？…”』」）!?\"'":
        issues.append(
            _issue("warn", "可能是半截断章", "结尾停在「%s」。" % tail[-12:], "续写补完再定稿")
        )

    leaked = [w for w in OUTLINE_WORDS if w in text]
    if leaked:
        issues.append(
            _issue(
                "error",
                "大纲词漏进正文",
                "正文里出现了：" + "、".join(leaked),
                "把这些词所在的句子删掉或改写",
            )
        )

    scan_result = deslop.scan(text)
    if scan_result["score"] < 78:
        issues.append(
            _issue(
                "warn",
                "AI 味偏重（%d 分）" % scan_result["score"],
                deslop.rewrite_hint(scan_result) or "套话密度偏高",
                "到「审校 → AI 味体检」看逐处标注",
            )
        )

    # 角色真相提前泄露：把作者的秘密切成关键词，在正文里找
    for char in repo.list_characters(novel_id):
        secrets = (char.get("secrets") or "").strip()
        if not secrets:
            continue
        reveal = int(char.get("reveal_chapter") or 0)
        if reveal and num >= reveal:
            continue
        for frag in _keywords(secrets):
            if frag and frag in text:
                issues.append(
                    _issue(
                        "error",
                        "%s 的真相被提前写出" % char.get("name"),
                        "本章出现「%s」，但计划第 %s 章才揭示。"
                        % (frag, reveal or "未定"),
                        "删掉这句，或改「揭示章」",
                    )
                )
                break

    errors = [i for i in issues if i["level"] == "error"]
    return {
        "num": num,
        "ok": not errors,
        "words": words,
        "target": target,
        "issues": issues,
        "deslop": scan_result,
    }


def _keywords(secrets: str, min_len: int = 4, limit: int = 6) -> List[str]:
    """从「作者真相」里切出可以在正文里检索的片段。

    只取较长的片段：太短的词（"他""不是"）会误报。
    """
    parts = []
    for chunk in secrets.replace("；", "，").replace(";", ",").replace("。", "，").split("，"):
        chunk = chunk.strip().strip("、 ").strip()
        if len(chunk) >= min_len:
            parts.append(chunk[:24])
    return parts[:limit]
