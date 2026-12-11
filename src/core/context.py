"""上下文编排 —— 长篇不崩的关键。

思路与主流开源项目（AI_NovelGenerator / InkOS）一致：不指望模型记住几十万字，
而是在每次生成时按预算重新装配一份"这一章需要知道的信息"：

    小说档案（世界观+文风）
      ├─ 角色卡（含当前状态）
      ├─ 尚未回收的伏笔
      ├─ 滚动前情摘要（全书压缩）
      └─ 最近 N 章原文（保证文风与细节衔接）
            └─ 本章细纲与钩子

每个区块都有字符预算，超了就从中间截断，绝不让某一项挤爆窗口。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from src import config
from src.core import assets as assets_mod
from src.database import repo


def clip(text: Optional[str], limit: int, keep: str = "head") -> str:
    """按字符裁剪，保留头或尾，并标注截断。"""
    text = (text or "").strip()
    if limit <= 0 or len(text) <= limit:
        return text
    if keep == "tail":
        return "……（前文略）" + text[-limit:]
    return text[:limit] + "……（后文略）"


def clip_middle(text: Optional[str], limit: int) -> str:
    """保留头尾、丢掉中间，适合"既要开头设定又要最新进展"的摘要。"""
    text = (text or "").strip()
    if limit <= 0 or len(text) <= limit:
        return text
    head = int(limit * 0.6)
    tail = limit - head
    return text[:head] + "\n……（中间省略）……\n" + text[-tail:]


@dataclass
class StoryContext:
    """一次生成所需的全部上下文。"""

    novel: Dict
    characters: List[Dict] = field(default_factory=list)
    foreshadows: List[Dict] = field(default_factory=list)
    summary: str = ""
    prev_chapters: List[Dict] = field(default_factory=list)
    include_prev: bool = True
    chapter_num: int = 0
    # 本章计划回收、或已经逾期未收的伏笔 —— 必须显式提醒，否则会被忘掉
    due_foreshadows: List[Dict] = field(default_factory=list)
    # 导入/沉淀的结构化资产：故事记忆、人物关系、组织、职业、分级大纲、情节分析
    assets: Dict = field(default_factory=dict)

    # ---- 各区块 ----

    def bible_block(self) -> str:
        novel = self.novel
        head = (
            f"书名：{novel.get('title') or '未命名'}\n"
            f"题材：{novel.get('genre') or ''}\n"
            f"主题：{novel.get('theme') or ''}\n"
            f"篇幅：{novel.get('length') or ''}（计划 {novel.get('target_chapters') or '?'} 章，"
            f"每章约 {novel.get('words_per_chapter') or '?'} 字）"
        )
        if novel.get("synopsis"):
            head += f"\n简介：{clip(novel['synopsis'], 220)}"
        body = clip(novel.get("worldview"), config.CTX_BIBLE)
        style = clip(novel.get("style"), 900)
        parts = [head]
        if body:
            parts.append(f"世界观：\n{body}")
        if style:
            parts.append(f"文风契约（必须执行）：\n{style}")
        return "\n".join(parts)

    def character_block(self) -> str:
        if not self.characters:
            return ""
        # 主角优先，其次女主/反派，再配角
        weight = {"主角": 0, "女主": 1, "男主": 1, "反派": 2, "配角": 3}

        def key(c: Dict) -> tuple:
            return (weight.get(c.get("role") or "配角", 9), c.get("id") or 0)

        budget = config.CTX_CHARACTERS
        lines: List[str] = []
        for char in sorted(self.characters, key=key):
            line = clip(char_brief(char), 300)
            if not line:
                continue
            truth = self.truth_note(char)
            if truth:
                line += truth
            if budget - len(line) < 0 and lines:
                break
            lines.append(f"- {line}")
            budget -= len(line)
        return "\n".join(lines)

    def truth_note(self, char: Dict) -> str:
        """把「作者真相」交给模型，但明确它什么时候能说。

        不给内容反而更危险：模型会自己编一个"秘密"写进正文。
        正确做法是给全，但把边界说死。
        """
        secrets = (char.get("secrets") or "").strip()
        if not secrets:
            return ""
        try:
            reveal = int(char.get("reveal_chapter") or 0)
        except (TypeError, ValueError):
            reveal = 0
        body = clip(secrets, 140)
        if reveal and self.chapter_num and self.chapter_num < reveal:
            return (
                f"；【作者真相·第 {reveal} 章才揭示：本章一个字都不能写出，"
                f"其他角色也不得表现得早已知情】{body}"
            )
        if reveal and self.chapter_num >= reveal:
            return f"；【本章可揭示的作者真相】{body}"
        return f"；【作者真相·揭示章未定，默认不得写进正文】{body}"

    def foreshadow_block(self) -> str:
        open_items = [f for f in self.foreshadows if (f.get("status") or "open") == "open"]
        if not open_items:
            return ""
        lines: List[str] = []
        budget = config.CTX_FORESHADOW
        for item in open_items:
            line = f"- {item.get('title')}：{clip(item.get('detail'), 80)}"
            if item.get("payoff_chapter"):
                line += f"（计划第 {item['payoff_chapter']} 章回收）"
            if budget - len(line) < 0 and lines:
                break
            lines.append(line)
            budget -= len(line)
        return "\n".join(lines)

    def due_block(self) -> str:
        """本章必须处理的伏笔（到期的 + 逾期的）。"""
        if not self.due_foreshadows:
            return ""
        lines = []
        for item in self.due_foreshadows:
            plan = item.get("payoff_chapter") or 0
            if not plan:
                tag = "待回收"
            elif plan < self.chapter_num:
                tag = "已逾期"
            else:
                tag = "本章到期"
            lines.append(f"- {item.get('title')}：{clip(item.get('detail'), 100)}（{tag}）")
        return "\n".join(lines)

    def asset_block(self) -> str:
        """把导入资产压成「本章该知道的事实」，按字符预算分段注入。

        这些表是后来扩展的，老库/普通项目没有它们 —— 空则整块不出现，
        不占用任何提示词预算。
        """
        a = self.assets or {}
        if not a:
            return ""
        budget = getattr(config, "CTX_ASSETS", 2400)
        out: List[str] = []

        # ① 故事记忆：最有价值的长篇事实，给一半预算
        mems = a.get("memories") or []
        labels = {
            "chapter_summary": "章节摘要", "character_event": "角色事件",
            "foreshadow": "伏笔", "hook": "钩子", "plot_point": "情节点",
        }
        if mems:
            lines: List[str] = []
            used = 0
            cap = int(budget * 0.5)
            for m in mems:
                txt = clip(m.get("content") or m.get("title") or "", 170)
                if not txt:
                    continue
                tag = labels.get(m.get("memory_type") or "", m.get("memory_type") or "记忆")
                line = f"- 第{m.get('timeline') or 0}章·{tag}：{txt}"
                if used + len(line) > cap and lines:
                    break
                lines.append(line)
                used += len(line)
            if lines:
                out.append("【故事记忆（与本章最相关，务必与正文保持一致）】\n" + "\n".join(lines))

        # ② 人物关系 / 组织势力 / 职业体系
        rel_lines: List[str] = []
        for r in (a.get("relations") or [])[:14]:
            desc = clip(r.get("description") or "", 60)
            rel_lines.append(
                f"- {r.get('source_name') or '?'} —{r.get('name') or '关联'}→ "
                f"{r.get('target_name') or '?'}"
                + (f"（{desc}）" if desc else "")
            )
        for o in (a.get("organizations") or [])[:8]:
            bits = [x for x in (o.get("purpose"), o.get("location")) if x]
            rel_lines.append(f"- 势力「{o.get('name') or ''}」" + ("：" + "；".join(clip(str(b), 60) for b in bits) if bits else ""))
        for cc in (a.get("careers") or [])[:10]:
            rel_lines.append(f"- {cc.get('character_name') or ''}：{cc.get('career_name') or ''}"
                             + (f"·{cc.get('stage')}" if cc.get("stage") else ""))
        if rel_lines:
            out.append("【人物关系与势力（不得与已定事实冲突）】\n" +
                       clip("\n".join(rel_lines), int(budget * 0.22)))

        # ③ 本章分级大纲
        ol = a.get("outline") or {}
        st = ol.get("structure") or {}
        if st:
            parts = []
            if st.get("summary"):
                parts.append("本章梗概：" + clip(str(st["summary"]), 400))
            for label, key in (("关键出场", "characters"), ("要点", "key_points"), ("场景", "scenes")):
                vals = st.get(key) or []
                if vals:
                    parts.append(f"{label}：" + "、".join(str(x) for x in vals[:8]))
            if st.get("emotion"):
                parts.append("情绪基调：" + str(st["emotion"]))
            if st.get("goal"):
                parts.append("叙事目标：" + str(st["goal"]))
            if parts:
                out.append("【本章分级大纲】\n" + clip("\n".join(parts), int(budget * 0.18)))

        # ④ 情节分析（冲突/情绪/钩子）
        p = a.get("plot") or {}
        if p:
            hooks = p.get("hooks")
            try:
                hooks = json.loads(hooks) if isinstance(hooks, str) else (hooks or [])
            except Exception:  # noqa: BLE001
                hooks = []
            bits = [f"阶段：{p.get('plot_stage') or ''}",
                    f"冲突强度：{p.get('conflict_level') or 0}",
                    f"情绪：{p.get('emotional_tone') or ''}（{p.get('emotional_intensity') or 0}）"]
            if hooks and isinstance(hooks[0], dict):
                bits.append("待延续钩子：" + clip(str(hooks[0].get("content") or ""), 120))
            out.append("【上一章情节分析】\n" + clip("；".join(bits), int(budget * 0.1)))

        # ⑤ 文风预设
        styles = a.get("styles") or []
        if styles and styles[0].get("prompt"):
            head = styles[0].get("name") or "文风"
            out.append(f"【文风预设·{head}】\n" + clip(str(styles[0]["prompt"]), 600))

        text = "\n\n".join(x for x in out if x)
        return clip(text, budget)

    def summary_block(self) -> str:
        return clip_middle(self.summary, config.CTX_SUMMARY)

    def prev_block(self) -> str:
        if not self.include_prev or not self.prev_chapters:
            return ""
        share = max(400, config.CTX_PREV_CHAPTERS // max(1, len(self.prev_chapters)))
        chunks = []
        for ch in self.prev_chapters:
            body = clip(ch.get("content"), share, keep="tail")
            chunks.append(f"【第{ch['num']}章 {ch.get('title') or ''}·结尾】\n{body}")
        return "\n\n".join(chunks)

    # ---- 组装 ----

    def render(self) -> str:
        blocks: List[str] = [f"【小说档案】\n{self.bible_block()}"]

        due = self.due_block()
        if due:
            blocks.append(f"【本章应当回收的伏笔（务必在情节里处理）】\n{due}")

        chars = self.character_block()
        if chars:
            blocks.append(f"【角色卡】\n{chars}")

        fs = self.foreshadow_block()
        if fs:
            blocks.append(f"【尚未回收的伏笔】\n{fs}")

        asset = self.asset_block()
        if asset:
            blocks.append(asset)

        summary = self.summary_block()
        if summary:
            blocks.append(f"【前情提要】\n{summary}")

        prev = self.prev_block()
        if prev:
            blocks.append(f"【最近章节原文（用于衔接语气与细节）】\n{prev}")

        return "\n\n".join(blocks)

    def stats(self) -> Dict[str, int]:
        return {
            "bible": len(self.bible_block()),
            "due": len(self.due_block()),
            "characters": len(self.character_block()),
            "foreshadows": len(self.foreshadow_block()),
            "assets": len(self.asset_block()),
            "summary": len(self.summary_block()),
            "prev_chapters": len(self.prev_block()),
            "total": len(self.render()),
        }


def char_brief(char: Dict) -> str:
    """角色卡的紧凑表示（给模型看的版本）。"""
    head = f"{char.get('name')}（{char.get('role') or '配角'}"
    extras = [x for x in (char.get("gender"), char.get("age")) if x]
    if extras:
        head += "·" + "·".join(extras)
    head += "）"

    detail = []
    for label, key in (
        ("性格", "personality"),
        ("动机", "motivation"),
        ("能力", "ability"),
        ("说话", "speech_style"),
        ("当前", "status_note"),
    ):
        value = char.get(key)
        if value:
            detail.append(f"{label}：{value}")
    return head + ("；" + "；".join(detail) if detail else "")


def build_context(
    novel_id: int,
    chapter_num: int,
    include_prev: bool = True,
    novel: Optional[Dict] = None,
) -> StoryContext:
    """从数据库装配上下文。novel 可传入以避免重复查询。"""
    novel = novel or repo.get_novel(novel_id)
    if not novel:
        raise ValueError(f"小说 {novel_id} 不存在")

    state = repo.get_state(novel_id)
    prev = repo.previous_chapters(novel_id, chapter_num, config.PREV_CHAPTER_COUNT) if include_prev else []
    foreshadows = repo.list_foreshadows(novel_id)
    due = due_foreshadows(foreshadows, chapter_num)

    try:
        a = assets_mod.collect(novel_id, chapter_num)
    except Exception:  # noqa: BLE001 - 资产层永远不能拖垮写作
        a = {}
    characters = repo.list_characters(novel_id)
    org_names = a.get("org_names") or set()
    if org_names:
        # 组织/势力不是角色，别让它们混进角色卡被当成人物写
        characters = [c for c in characters if (c.get("name") or "").strip() not in org_names]

    return StoryContext(
        novel=novel,
        characters=characters,
        foreshadows=foreshadows,
        summary=state.get("rolling_summary") or "",
        prev_chapters=prev,
        include_prev=include_prev,
        chapter_num=chapter_num,
        due_foreshadows=due,
        assets=a,
    )


def due_foreshadows(foreshadows: List[Dict], chapter_num: int, limit: int = 5) -> List[Dict]:
    """挑出第 chapter_num 章该收的伏笔：计划回收章 ≤ 本章，且仍未回收。

    排前面的优先：先逾期的、再计划章靠前的。
    """
    items = [
        f
        for f in foreshadows
        if (f.get("status") or "open") == "open"
        and (f.get("payoff_chapter") or 0) > 0
        and int(f["payoff_chapter"]) <= chapter_num
    ]
    items.sort(key=lambda f: int(f.get("payoff_chapter") or 0))
    picked = items[:limit]

    # 导入项目里常有一批「已埋设、没写回收章」的开放伏笔。它们不会命中上面的
    # 到期条件，却最容易烂尾；埋得够久（≥8 章）就补进提醒，仍受 limit 约束。
    if len(picked) < limit:
        stale = [
            f
            for f in foreshadows
            if (f.get("status") or "open") == "open"
            and not (f.get("payoff_chapter") or 0)
            and (f.get("plant_chapter") or 0) > 0
            and chapter_num - int(f["plant_chapter"]) >= 8
        ]
        stale.sort(key=lambda f: int(f.get("plant_chapter") or 0))
        picked += stale[: limit - len(picked)]
    return picked


def chapters_digest(chapters: List[Dict], limit: int = 10) -> str:
    """把章节列表压成一行行的目录摘要，用于续规划。"""
    lines = []
    for ch in chapters[-limit:]:
        summary = ch.get("summary") or ch.get("beat") or ""
        lines.append(f"第{ch['num']}章《{ch.get('title') or ''}》：{clip(summary, 90)}")
    return "\n".join(lines)
