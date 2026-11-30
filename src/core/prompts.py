"""Prompt 模板集中管理。

原则：
1. 每个模板都有明确的输出契约（JSON 字段固定），便于程序解析；
2. 写作模板严禁输出标题/解释/markdown，只出正文；
3. 上下文用分区标签包起来，模型更容易区分"设定"与"任务"。
"""

from typing import Dict, List, Optional

from src.core import genres

SYS_PLANNER = (
    "你是资深网文策划，擅长把一个模糊的点子做成可连载的故事架构。"
    "你输出的必须是严格合法的 JSON，不含任何解释文字或 markdown 代码块。"
)

SYS_WRITER = (
    "你是职业网文写手，擅长写节奏明快、画面感强、情绪到位的正文。"
    "你只输出小说正文本身：不写章节标题、不写说明、不做总结、不使用 markdown 标记。"
    "除专有名词外不夹杂英文单词。"
)

SYS_ANALYST = (
    "你是网文拆解专家，能从文本中还原出作者的写作套路、结构设计与商业卖点。"
    "你输出的必须是严格合法的 JSON。"
)

SYS_STYLIST = (
    "你是文体学家，专门从作家原文里反推「怎么写出来的」：句法、用词、意象取材、叙述距离、节奏。"
    "你只下可验证的结论，每一条都要能在原文里找到证据；宁可留空，也不写「优美」「细腻」这种无法执行的评语。"
    "你输出的必须是严格合法的 JSON。"
)

SYS_CLASSICAL = (
    "你是古籍整理与文言写作专家：能逐句对译文言与白话，能辨别文体年代，也能写出合乎体例的文言。"
    "你做对译时讲究字字有着落，不为通顺而漏字；你写作时不堆生僻字，以短句、实词、留白取胜。"
    "你输出的必须是严格合法的 JSON。"
)


def _json_rule() -> str:
    return (
        "【输出要求】\n"
        "1. 只输出一个 JSON 对象，不要 markdown 代码块，不要任何前后解释；\n"
        "2. 所有字符串使用双引号，不要有尾逗号；\n"
        "3. 中文字段直接写中文，不要用拼音或英文占位；\n"
        "4. 除专有名词外不要出现英文单词，章节标题必须是纯中文。"
    )


# ---------------------------------------------------------------- 设定与架构


def bible_messages(novel: Dict, batch: int = 12) -> List[Dict[str, str]]:
    """一次生成：简介 + 世界观 + 文风 + 角色卡 + 伏笔 + 首批章节细纲。"""
    genre = novel.get("genre") or genres.DEFAULT_GENRE
    target = int(novel.get("target_chapters") or genres.default_chapters(novel.get("length", "中篇")))
    first_batch = min(target, batch)

    user = f"""请为下面这部小说做完整的前期策划。

【作品信息】
- 书名：{novel.get('title') or '未命名'}
- 题材：{genre}
- 主题/一句话卖点：{novel.get('theme') or '（自拟一个）'}
- 篇幅：{novel.get('length', '中篇')}，计划 {target} 章，每章约 {novel.get('words_per_chapter') or 2500} 字

【{genre}题材经验】
{genres.genre_brief(genre)}

【任务】
1. 写一段 120-180 字的简介，突出卖点与钩子，不要剧透结局。
2. 写世界观设定 400-700 字：时代/地域背景、核心规则或力量体系、主要势力或关键场景、本故事的特殊设定。
3. 定文风：100 字内，说明人称、句式偏好、节奏、对话比例、禁忌（例如"不要旁白抒情"）。
4. 设计 3-5 个角色，至少 1 主角 1 主要对手，每人要有明确动机和说话风格。
5. 设计 2-4 条贯穿全书的核心伏笔，标注埋设章与计划回收章。
6. 规划前 {first_batch} 章的细纲，每章给出标题、本章要发生什么（60-100 字，含冲突与爽点）、结尾钩子（20 字内）。

【字段契约】
{{
  "synopsis": "……",
  "worldview": "……",
  "style": "……",
  "characters": [
    {{"name": "姓名", "role": "主角|女主|配角|反派", "gender": "男|女", "age": "28",
      "personality": "性格 30 字内", "motivation": "动机 30 字内", "ability": "能力或金手指 30 字内",
      "speech_style": "说话风格 20 字内", "arc": "成长弧线 40 字内"}}
  ],
  "foreshadows": [
    {{"title": "伏笔短名", "detail": "具体是什么 40 字内", "plant_chapter": 1, "payoff_chapter": {max(1, target // 2)}}}
  ],
  "chapters": [
    {{"num": 1, "title": "章节标题", "beat": "本章内容 60-100 字", "hook": "结尾钩子 20 字内"}}
  ]
}}

{_json_rule()}"""

    return [
        {"role": "system", "content": SYS_PLANNER},
        {"role": "user", "content": user},
    ]


def chapter_plan_messages(
    novel: Dict,
    existing: List[Dict],
    start: int,
    count: int,
) -> List[Dict[str, str]]:
    """续规划后续章节细纲，要求与前文和总设定一致。"""
    genre = novel.get("genre") or genres.DEFAULT_GENRE
    tail = existing[-5:]
    history = "\n".join(
        f"第{c['num']}章《{c.get('title') or ''}》：{c.get('beat') or c.get('summary') or ''}"
        for c in tail
    )
    last = max([c["num"] for c in existing], default=0)

    user = f"""继续规划《{novel.get('title')}》的章节细纲。

【世界观摘要】
{(novel.get('worldview') or '')[:900]}

【文风】
{(novel.get('style') or '')[:300]}

【最近章节】
{history or '（尚无）'}

【任务】
从第 {start} 章开始，规划连续 {count} 章（到第 {start + count - 1} 章）。
要求：
- 与前文无缝衔接，不要重复已写过的情节；
- 每 3-5 章一个小高潮，每章结尾必须有钩子；
- 全书写到第 {novel.get('target_chapters')} 章收束，本批要朝这个方向推进；
- 已写到第 {last} 章，不要倒退。

【字段契约】
{{"chapters": [{{"num": {start}, "title": "标题", "beat": "60-100 字本章内容", "hook": "20 字内结尾钩子"}}]}}

{_json_rule()}"""

    return [
        {"role": "system", "content": SYS_PLANNER},
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------- 正文写作


def _due_block(due: Optional[List[Dict]], current: int = 0) -> str:
    """把"本章该回收的伏笔"渲染成一段强指令。"""
    if not due:
        return ""
    lines = []
    for item in due:
        plan = item.get("payoff_chapter") or 0
        tag = "已逾期" if plan and current and plan < current else "本章到期"
        lines.append(f"- {item.get('title')}：{item.get('detail') or ''}（{tag}）")
    return (
        "\n【本章必须处理的伏笔】\n"
        + "\n".join(lines)
        + "\n要求：在本章情节里自然回收上述伏笔（揭开谜底、兑现承诺或推进关键线索），"
        "不要生硬解释，也不要一句话带过。\n"
    )


def chapter_write_messages(
    novel: Dict,
    chapter: Dict,
    context_block: str,
    instruction: str = "",
    due: Optional[List[Dict]] = None,
) -> List[Dict[str, str]]:
    words = int(chapter.get("target_words") or novel.get("words_per_chapter") or 2500)
    genre = novel.get("genre") or genres.DEFAULT_GENRE
    extra = f"\n【本次额外要求】\n{instruction.strip()}\n" if instruction and instruction.strip() else ""

    # 题材专属要求 + 文风契约。两者都比通用「多动作少独白」更具体，所以要能覆盖它。
    hints = genres.write_hints(genre)
    hint_block = "".join(f"- {line}\n" for line in hints)
    style = (novel.get("style") or "").strip()
    style_block = ""
    if style:
        style_block = (
            "\n【文风契约（本书硬约束）】\n"
            f"{style[:900]}\n"
            "执行要求：句式长度、用词层级、比喻取材、情绪浓度都按上面这份契约来；"
            "它比任何通用写作偏好优先，只有情节逻辑可以压过它。\n"
        )
    generic_line = (
        "- 多用动作和对话推进，少用大段心理独白与形容词堆砌；\n"
        if not hints
        else "- 上下文的题材要求优先级高于「多动作、少独白」这类通用偏好；\n"
    )

    user = f"""请写《{novel.get('title')}》第 {chapter['num']} 章正文。

{context_block}

【本章任务】
- 标题参考：{chapter.get('title') or '（自拟）'}
- 本章要写：{chapter.get('beat') or '（按前文自然推进）'}
- 结尾钩子：{chapter.get('hook') or '（自拟一个让人想追下一章的钩子）'}
{_due_block(due, int(chapter['num']))}{extra}{style_block}
【写作要求】
- 字数约 {words} 字（不少于 {int(words * 0.85)} 字）；
- {genre}题材，{genres.genre_brief(genre)}；
{hint_block}- 承接上文，不要重复前文已经写过的场景；
{generic_line}- 角色言行必须符合角色卡设定，不要让人物知道他不该知道的信息；
- 直接开始写正文，第一句就进入场景。"""

    return [
        {"role": "system", "content": SYS_WRITER},
        {"role": "user", "content": user},
    ]


def rewrite_messages(
    novel: Dict,
    chapter: Dict,
    context_block: str,
    feedback: str,
    due: Optional[List[Dict]] = None,
) -> List[Dict[str, str]]:
    user = f"""请重写《{novel.get('title')}》第 {chapter['num']} 章正文。

{context_block}

【重写原因 / 修改要求】
{feedback.strip()}

【本章任务】
- 本章要写：{chapter.get('beat') or ''}
- 结尾钩子：{chapter.get('hook') or ''}
- 目标字数：约 {chapter.get('target_words') or novel.get('words_per_chapter') or 2500} 字
{_due_block(due, int(chapter['num']))}
【要求】
- 针对上面的问题做实质修改，不要只换同义词；
- 保持与前文的事实一致（人物位置、物品归属、已知信息）；
- 直接输出正文，不要标题、不要解释。"""

    return [
        {"role": "system", "content": SYS_WRITER},
        {"role": "user", "content": user},
    ]


def continue_messages(novel: Dict, chapter: Dict, context_block: str, existing_text: str, words: int) -> List[Dict[str, str]]:
    tail = (existing_text or "")[-1200:]
    user = f"""继续写《{novel.get('title')}》第 {chapter['num']} 章，接着下面这段往下写。

{context_block}

【已经写到这里（结尾片段）】
{tail}

【要求】
- 再写约 {words} 字，自然收尾到本章钩子：{chapter.get('hook') or '（自拟）'}；
- 不要重复已有内容，不要总结，不要说"未完待续"；
- 直接续写正文。"""

    return [
        {"role": "system", "content": SYS_WRITER},
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------- 定稿提取


def finalize_messages(novel: Dict, chapter: Dict, open_foreshadows: List[Dict]) -> List[Dict[str, str]]:
    fs_lines = "\n".join(
        f"- [{f['id']}] {f['title']}：{f.get('detail') or ''}" for f in open_foreshadows[:10]
    )
    user = f"""下面是《{novel.get('title')}》第 {chapter['num']} 章的正文。请做定稿归档。

【本章正文】
{(chapter.get('content') or '')[:8000]}

【尚未回收的伏笔】
{fs_lines or '（无）'}

【任务】
1. 用 100-150 字客观概述本章发生了什么（只写事实，不评价）。
2. 列出 1-4 条关键事件。
3. 指出本章中角色状态发生变化的地方（处境、心态、关系、能力），只写有变化的角色。
4. 找出本章新埋下的伏笔（如果有），以及本章回收了上面清单里的哪些伏笔。

【字段契约】
{{
  "summary": "……",
  "events": ["……"],
  "character_updates": [{{"name": "角色名", "status_note": "当前处境/心态/关系 40 字内"}}],
  "new_foreshadows": [{{"title": "伏笔短名", "detail": "40 字内", "payoff_chapter": 0}}],
  "paid_foreshadows": [{{"title": "必须是上面清单里的标题", "resolution": "如何回收 40 字内"}}]
}}

{_json_rule()}"""

    return [
        {"role": "system", "content": SYS_ANALYST},
        {"role": "user", "content": user},
    ]


def compress_messages(old_summary: str, limit: int = 1200) -> List[Dict[str, str]]:
    user = f"""下面是一部长篇小说的前情摘要，已经过长。请压缩到 {limit} 字以内。

要求：
- 保留：主线进展、关键转折、人物关系变化、尚未回收的悬念；
- 删除：具体对话、环境描写、重复信息；
- 按时间顺序叙述，用"第X章"锚定关键节点；
- 直接输出压缩后的摘要文本，不要任何前言。

【原摘要】
{old_summary}"""

    return [
        {"role": "system", "content": "你是严谨的编辑，擅长做无损压缩式的情节摘要。"},
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------- 审校


def review_messages(novel: Dict, chapters: List[Dict], characters: List[Dict], foreshadows: List[Dict]) -> List[Dict[str, str]]:
    char_lines = "\n".join(f"- {c['name']}（{c['role']}）：{c.get('personality') or ''}；{c.get('status_note') or ''}" for c in characters[:8])
    fs_lines = "\n".join(f"- {f['title']}（{f['status']}）：{f.get('detail') or ''}" for f in foreshadows[:12])
    text = "\n\n".join(
        f"=== 第{c['num']}章 {c.get('title') or ''} ===\n{(c.get('content') or '')[:2500]}" for c in chapters
    )

    user = f"""请对《{novel.get('title')}》以下章节做一致性审校。

【设定】
世界观：{(novel.get('worldview') or '')[:800]}
文风：{(novel.get('style') or '')[:200]}

【角色卡】
{char_lines or '（无）'}

【伏笔台账】
{fs_lines or '（无）'}

【待审章节】
{text}

【检查项】
1. 设定冲突：是否违反世界观规则；
2. 角色不一致：言行是否偏离角色卡，是否知道了不该知道的信息；
3. 物品/位置错乱：关键道具归属、人物位置是否前后矛盾；
4. 伏笔问题：该收未收、收了没交代、重复埋设；
5. 节奏问题：是否有连续多章无推进。

【字段契约】
{{"score": 0, "issues": [{{"chapter": 1, "type": "设定冲突|角色不一致|物品错乱|伏笔问题|节奏问题", "detail": "问题描述", "suggestion": "修改建议"}}], "summary": "总体评价 60 字内"}}
score 为 0-100 的整体一致性评分。

{_json_rule()}"""

    return [
        {"role": "system", "content": SYS_ANALYST},
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------- 拆书 / 分析


def decompose_messages(text: str, chunk_chars: int = 6000) -> List[Dict[str, str]]:
    user = f"""下面是一部小说的正文片段。请反推出它的创作设定，供我复用其套路。

【正文】
{text[:chunk_chars]}

【任务】
1. 判断题材；
2. 写 150 字简介；
3. 提炼世界观要点 300 字内；
4. 总结文风 80 字内（人称、句式、节奏、对话比例）；
5. 还原主要角色（最多 5 个）；
6. 列出文中可见的伏笔与悬念；
7. 拆出 5-10 个章节要点（若原文有章节标题，按原文；否则按情节切分）。

【字段契约】
{{
  "genre": "题材",
  "synopsis": "……",
  "worldview": "……",
  "style": "……",
  "characters": [{{"name": "", "role": "", "personality": "", "motivation": "", "ability": "", "speech_style": "", "arc": ""}}],
  "foreshadows": [{{"title": "", "detail": ""}}],
  "chapters": [{{"num": 1, "title": "", "beat": "", "hook": ""}}]
}}

{_json_rule()}"""

    return [
        {"role": "system", "content": SYS_ANALYST},
        {"role": "user", "content": user},
    ]


def analyze_messages(content: str, genre: Optional[str] = None) -> List[Dict[str, str]]:
    genre_hint = f"已知题材：{genre}。" if genre else "题材请自行判断。"
    user = f"""请拆解下面这段小说文本的成功要素。{genre_hint}

【文本】
{content[:6000]}

【任务】
1. 题材判断与依据；
2. 人设（性格、成长线、金手指）；
3. 核心爽点，按类型归类并指出出现位置；
4. 情绪曲线（开篇/中段/高潮的节奏），并给出可量化的采样点；
5. 3-5 句金句原文；
6. 可复用的写作套路 3 条。

【字段契约】
{{
  "genre": "", "genre_reason": "",
  "personality": {{"traits": "", "growth": "", "cheat": ""}},
  "excitement": [{{"type": "", "where": "", "why": ""}}],
  "emotion_curve": {{"opening": "", "middle": "", "climax": ""}},
  "emotion_points": [{{"pos": 0, "tension": 40, "label": "开篇"}}],
  "golden_sentences": ["原文金句"],
  "techniques": ["套路1", "套路2", "套路3"]
}}

emotion_points 必须给 10-14 个采样点：pos 是全文百分比 0-100（递增），tension 是张力 0-100，
label 是 2-4 个字的位置说明（如"开篇钩子""第一次打脸""章末悬念"）。

{_json_rule()}"""

    return [
        {"role": "system", "content": SYS_ANALYST},
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------- 辅助创作


def dialogue_messages(character1: str, character2: str, context: str, emotion: str, tone_map: Dict[str, str]) -> List[Dict[str, str]]:
    user = f"""请写 {character1} 与 {character2} 的对话。

【场景】{context or '（自拟一个合理的场景）'}
【情绪基调】{tone_map.get(emotion, emotion)}

要求：
- 300-800 字，对话为主，穿插必要的动作与神态；
- 两个人的说话方式要有明显区别；
- 对话要推动情节或暴露信息，不要空转；
- 直接输出对话片段，不要标题。"""

    return [
        {"role": "system", "content": "你是擅长写人物对话的小说作者。"},
        {"role": "user", "content": user},
    ]


def polish_messages(content: str, level: str, level_map: Dict[str, str]) -> List[Dict[str, str]]:
    user = f"""请对下面的章节做{level_map.get(level, level)}。

【原文】
{content}

要求：
- 不改变情节、人物关系和事实；
- 输出润色后的完整正文，不要解释改了什么；
- 直接输出正文。"""

    return [
        {"role": "system", "content": "你是小说润色编辑，能提升文笔而不失原味。"},
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------- 工具箱


def scene_messages(location: str, time: str, mood: str, events: List[str], words: int = 400) -> List[Dict[str, str]]:
    event_text = "；".join([e for e in events if e]) or "（自拟一个能推进主线的事件）"
    user = f"""请写一个小说场景。

【地点】{location}
【时间】{time}
【氛围】{mood}
【必须发生】{event_text}

要求：
- 约 {words} 字，直接给正文，不要解释、不要小标题；
- 以感官细节开场（声音/气味/光线任选），不要"他走进房间，看到……"这种流水账；
- 场景里至少有一处能推动情节的信息或转折；
- 有对话时，对话要短，符合场景氛围。"""
    return [
        {"role": "system", "content": "你是擅长氛围描写的网络小说作者，文字干净、有画面感。"},
        {"role": "user", "content": user},
    ]


def names_messages(genre: str, kind: str, count: int = 10, style_hint: str = "") -> List[Dict[str, str]]:
    hint = f"风格偏好：{style_hint}。" if style_hint else ""
    user = f"""请为{genre}题材的小说起 {count} 个{kind}。{hint}

要求：
- 每个名字 2-5 个字，符合{genre}题材的语感；
- 不要烂大街的（张三、李四、王大锤、龙傲天一律不要）；
- 名字之间不重复用字过多；
- 给每个名字附一句 10 字以内的说明（身份/气质/用途）。

【字段契约】
{{"names": [{{"name": "", "note": ""}}]}}

{_json_rule()}"""
    return [
        {"role": "system", "content": "你是起名高手，懂中文语感与题材调性，反对套路化命名。"},
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------- 剧情多线推演


def fork_messages(
    novel: Dict,
    chapter: Dict,
    context_block: str,
    count: int = 3,
) -> List[Dict[str, str]]:
    """写下一章之前，先给几条互斥走向让作者挑。"""
    user = f"""你在为《{novel.get('title')}》第 {chapter.get('num')} 章做走向推演。

{context_block}

【本章已知】
- 标题：{chapter.get('title') or '（未定）'}
- 本章要写：{chapter.get('beat') or '（未定，你可以自由设计）'}
- 结尾钩子：{chapter.get('hook') or '（未定）'}

【任务】
给出 {count} 条**互斥**的走向。差别必须在"主角做了什么选择"上，
而不是同一件事换三种说法。

要求：
- 每条 3-5 个节拍，节拍要具体到"谁在哪里做了什么"，不要写"气氛紧张"这种空话；
- 每条都要说明：主角的关键选择、这一章结束时局面变成什么样、风险在哪；
- 至少有一条要"偏离舒适区"（让主角付出代价或失去东西）；
- 不要写实现不了的大场面，考虑本章字数约 {novel.get('words_per_chapter') or 2500} 字。

【字段契约】
{{"branches": [{{
  "title": "8 字以内走向名",
  "summary": "40 字内一句话说清这条走向",
  "beats": ["节拍1", "节拍2", "节拍3"],
  "choice": "主角的关键选择",
  "change": "本章结束时局面变成什么样",
  "risk": "这条走向的风险（读者可能不买账的地方）",
  "fit": 85,
  "hook": "20 字内结尾钩子"
}}]}}
fit 是 0-100 的整数，表示与本书既有设定的匹配度。

{_json_rule()}"""

    return [
        {"role": "system", "content": SYS_PLANNER},
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------- 灵感


def ideas_messages(seed: str, genre: str, count: int = 5, platform: str = "") -> List[Dict[str, str]]:
    """一句话卖点 → 若干条可落地的开篇切入点。"""
    plat = f"目标平台：{platform}。" if platform else ""
    user = f"""作者给了一个点子：「{seed}」
题材：{genre}。{plat}

请给出 {count} 个**互不重复**的开篇切入点。

要求：
- 每个都要说清"前 500 字让读者看到什么"——是场景，不是概述；
- 每个都要有一处"信息差"或"反常"：读者比角色多知道一点，或角色做的事说不通；
- 不要写"主角重生后开始变强"这种谁都能想到的；
- 至少要有一个是"低成本的"：不依赖大场面、大设定，靠对话和处境就能成立。

【字段契约】
{{"ideas": [{{
  "title": "8 字以内切入点名",
  "opening": "前 500 字具体写什么（60 字内，要像镜头）",
  "twist": "反常或信息差在哪",
  "why": "为什么读者会追下去",
  "cost": "写起来的成本（低/中/高）"
}}]}}

{_json_rule()}"""

    return [
        {"role": "system", "content": SYS_PLANNER},
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------- 烂尾续写


def continue_analyze_messages(
    title: str,
    genre_hint: str,
    head_text: str,
    tail_text: str,
    chapters: int,
    total_chars: int,
) -> List[Dict[str, str]]:
    """把一本没写完的书读成一份「可续写」的结构化报告。

    只给开头和结尾：开头决定世界观与人设的底色，结尾决定断点与未回收的线索。
    中段的流水账对续写没有帮助，硬塞进来只会挤掉真正重要的信息。
    """
    genre_line = f"作者标注题材：{genre_hint}。" if genre_hint else "题材请自行判断。"
    user = f"""下面是一部**未完结**的小说（书名：《{title or '未命名'}》，共 {chapters} 章、约 {total_chars} 字）。
作者准备续写，请你先把它读透。{genre_line}

【开头部分（原始文本节选）】
{head_text[:6000]}

【结尾部分（最接近断点的若干章）】
{tail_text[:9000]}

【任务】
1. 用 300-500 字概括全书主线：谁、要什么、被什么阻挡、现在走到哪一步。只写事实，不评价文笔。
2. 精确说明**断点**：最后一章结束在哪个动作/哪句话/哪个悬念上，哪些人物此刻在哪、在做什么。
3. 提取主要角色（最多 6 个）：姓名、身份、性格、当前处境（尤其是有没有受伤、失势、被囚、误会未解）。
4. 列出**尚未回收的线索**：作者埋了但没交代的（身世、信物、仇人、约定、神秘组织）。只列文本里真有依据的。
5. 总结文风：人称、句长、对话比例、每章大致字数、有无旁白抒情。
6. 给 3 条续写方向：各自说明"接下来 3-5 章怎么写"、"爽点在哪"、"风险在哪"。

【字段契约】
{{
  "genre": "题材",
  "summary": "全书主线 300-500 字",
  "breakpoint_note": "断点描述 120 字内",
  "style": "文风 100 字内",
  "characters": [
    {{"name": "姓名", "role": "主角|女主|配角|反派", "personality": "30 字内",
      "motivation": "30 字内", "ability": "30 字内", "speech_style": "20 字内",
      "status_note": "断点时的处境 40 字内", "arc": "已知的成长轨迹 40 字内"}}
  ],
  "threads": [{{"title": "线索短名", "detail": "文本依据 50 字内", "chapter": 0}}],
  "directions": [{{"title": "8 字以内方向名", "desc": "接下来 3-5 章怎么推进 80 字内", "risk": "风险 40 字内"}}]
}}

要求：
- 不要编造文中没有的设定；文本没交代清楚的，就写"未交代"；
- 角色名字必须与原文一致，不要改名；
- 续写方向必须承接断点，不能另起炉灶。

{_json_rule()}"""

    return [
        {"role": "system", "content": SYS_ANALYST},
        {"role": "user", "content": user},
    ]


def continue_outline_messages(
    novel: Dict,
    report: Dict,
    start: int,
    count: int,
    extra: str = "",
) -> List[Dict[str, str]]:
    """按续写报告规划后续章节，保持原作者的人物与线索不被写丢。"""
    threads = report.get("threads") or []
    thread_lines = "\n".join(
        f"- {t.get('title')}：{t.get('detail') or ''}" for t in threads[:8] if isinstance(t, dict)
    )
    directions = report.get("directions") or []
    dir_lines = "\n".join(
        f"- {d.get('title')}：{d.get('desc') or ''}" for d in directions[:3] if isinstance(d, dict)
    )
    extra_block = f"\n【作者补充要求】\n{extra.strip()}\n" if extra.strip() else ""

    user = f"""《{novel.get('title')}》是原作者写下、由你接手续写的作品。请规划第 {start} 章到第 {start + count - 1} 章的细纲。

【原作主线】
{(report.get('summary') or '')[:1200]}

【断点】
{(report.get('breakpoint_note') or '')[:500]}

【原作未回收的线索】
{thread_lines or '（无明显未回收线索）'}

【可选的续写方向】
{dir_lines or '（自行判断）'}
{extra_block}
【要求】
- 严格承接断点，不推翻原作已发生的事实，不改人物姓名与人设；
- 前 2 章先回收一条原作线索，让老读者觉得"作者回来了"；
- 每 3-5 章一个高潮，每章结尾留钩子；
- 文风向原作靠拢：{(report.get('style') or '')[:120]}
- 共 {count} 章，写到第 {start + count - 1} 章。

【字段契约】
{{"chapters": [{{"num": {start}, "title": "标题", "beat": "60-100 字本章内容", "hook": "20 字内钩子"}}]}}

{_json_rule()}"""

    return [
        {"role": "system", "content": SYS_PLANNER},
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------- 素材推荐


MATERIAL_KINDS = {
    "bridge": "桥段",
    "twist": "反转",
    "dialogue": "对话梗",
    "detail": "细节/道具",
}


def materials_messages(
    novel: Dict,
    chapter: Dict,
    context_block: str,
    genes: Optional[List[Dict]] = None,
    count: int = 12,
) -> List[Dict[str, str]]:
    """给某一章找可以直接落笔的素材。

    和「写这一章」的区别：不生成正文，只给零件。零件的好处是可以挑、可以改，
    不会像整章生成那样一错全错。
    """
    gene_lines = ""
    for gene in (genes or [])[:4]:
        note = gene.get("style_notes") or ""
        detail = gene.get("payload") or {}
        extra = ""
        if isinstance(detail, dict) and detail.get("items"):
            extra = "；".join(
                str(i.get("type") or "") for i in detail.get("items")[:4] if isinstance(i, dict)
            )
        line = f"- {gene.get('name') or gene.get('genre') or ''}"
        if extra:
            line += f"（爽点：{extra}）"
        if note:
            line += f"：{note[:60]}"
        gene_lines += line + "\n"

    per_kind = max(1, count // 4)
    user = f"""你在为《{novel.get('title')}》第 {chapter.get('num')} 章找素材。

{context_block}

【本章细纲】
- 标题：{chapter.get('title') or '（未定）'}
- 要写：{chapter.get('beat') or '（未定，按前文自然推进）'}
- 钩子：{chapter.get('hook') or '（未定）'}

【可参考的爽点基因】
{gene_lines or '（基因库还没有可用的爽点基因，按题材常识判断）'}

【任务】
给出 {count} 条**能直接写进正文**的素材，四类各 {per_kind} 条：
1. bridge 桥段：一个具体的小情节（谁做了什么、结果如何），不是"加一段冲突"这种废话；
2. twist 反转：一个能让读者愣一下的信息或身份翻转，必须和本章已定内容不矛盾；
3. dialogue 对话梗：一句可以直接放进人物嘴里的台词（带说话人），要有角色味；
4. detail 细节/道具：一个能被反复使用的具体物件或感官细节（气味、声音、票据、旧物）。

要求：
- 每条都要落到"这一章能用在哪儿"，给插入位置（章首/前段/中段/高潮/章末）；
- 不要重复本章细纲里已经写明的事；
- 不要空泛的形容词堆砌，素材本身要能看见画面。

【字段契约】
{{"materials": [{{
  "kind": "bridge|twist|dialogue|detail",
  "text": "素材本身（一句话，40 字内，对话梗要带说话人）",
  "where": "章首|前段|中段|高潮|章末",
  "why": "为什么有效（20 字内）"
}}]}}

{_json_rule()}"""

    return [
        {"role": "system", "content": SYS_PLANNER},
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------- 风格指纹（文章基因提取）


STYLE_DIMENSIONS = [
    ("signature", "风格标签"),
    ("syntax", "句法"),
    ("diction", "用词"),
    ("imagery", "意象取材"),
    ("narration", "叙述"),
    ("rhythm", "节奏"),
    ("opening", "开头习惯"),
    ("closing", "收尾习惯"),
    ("devices", "标志手法"),
    ("avoid", "仿写雷区"),
]


def style_messages(samples: str, author: str = "", era: str = "") -> List[Dict[str, str]]:
    """从作家原文里蒸馏「风格指纹」。

    关键设计：要求每条结论带原文例证，并且允许留空。
    否则模型会给每个维度都填上「细腻、深沉」这类正确但没法执行的词，
    蒸馏出来的基因套用时完全不生效。
    """
    who = author.strip() or "这位作者"
    period = era.strip() or "（未指定，请据文本判断）"
    user = f"""下面是要分析的作品原文样本，作者：{who}；时期：{period}。

【原文样本】
{samples}

【任务】提取这位作者的「风格指纹」——不是读后感，是能指导别人仿写的操作说明。

硬要求：
1. 每条结论必须能在原文里找到证据，evidence 里给出不超过 15 字的原文片段；
2. 禁止使用「优美」「细腻」「大气」「有张力」这类无法执行的形容词；
3. 某个维度样本里看不出来就留空数组或空字符串，不要编；
4. 只描述「怎么写的」，不评价「写得好不好」。

【字段契约】
{{
  "author": "{who}",
  "era": "文本判断出的时期与文体（如：1920 年代白话文 / 明清章回白话）",
  "signature": ["3-5 个可执行的风格标签，如：冷眼白描、名词句收束"],
  "syntax": {{"sentence": "句长分布与长短句关系", "punctuation": "标点习惯（破折号/省略号/句号密度）", "paragraph": "分段习惯"}},
  "diction": {{"register": "文白与口语程度", "favored": ["5-10 个高频词、虚词、方言词"], "banned": ["3-6 个此人绝不会用的词，如网络词、翻译腔"]}},
  "imagery": ["比喻与意象的取材域，如：旧器物 / 身体 / 天气 / 市井声音"],
  "narration": {{"person": "人称与视角", "distance": "叙述距离（贴着人物还是冷眼旁观）", "interior": "是否进入内心，进入多深"}},
  "rhythm": "一句话说清推进节奏：信息怎么给、悬念怎么留",
  "opening": "他最常用的开头方式（给一个范式，不要举例原文）",
  "closing": "他最常用的收尾方式（同上）",
  "devices": ["3-5 个标志性手法，每个写清「怎么用」"],
  "avoid": ["3-5 条仿写时最容易写错的地方（形似神不似的典型失误）"],
  "evidence": [{{"point": "结论", "quote": "原文片段（15 字内）"}}],
  "brief": "300-450 字的文风指令，用第二人称命令句写成，可以直接塞进写作提示词；要具体到句式长度、用词层级、意象来源、情绪浓度"
}}

{_json_rule()}"""

    return [
        {"role": "system", "content": SYS_STYLIST},
        {"role": "user", "content": user},
    ]


def imitate_messages(profile: Dict, prompt: str, words: int = 300) -> List[Dict[str, str]]:
    """照风格指纹试笔：写一小段，用来判断「像不像」。"""
    signature = "、".join(str(x) for x in (profile.get("signature") or [])[:5])
    avoid = "；".join(str(x) for x in (profile.get("avoid") or [])[:4])
    brief = str(profile.get("brief") or "").strip()
    user = f"""请仿写一段文字，检验下面的风格指纹是否可执行。

【风格指纹】
{brief}
标签：{signature or '（未提取）'}
【必须避免】
{avoid or '（无）'}

【仿写任务】
{prompt}

要求：
- 约 {words} 字，直接给正文，不写标题与说明；
- 严格按上面的指纹写，宁可牺牲辞藻也不要跑风格；
- 不要照抄样本里的句子和人物名。"""

    return [
        {"role": "system", "content": SYS_WRITER},
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------- 文言（对译 / 改写 / 赏析）


CLASSICAL_MODES = {
    "to_modern": "文言 → 白话",
    "to_classical": "白话 → 文言",
    "appreciate": "赏析与化用",
}


def classical_messages(text: str, mode: str = "to_modern", era: str = "明清") -> List[Dict[str, str]]:
    """文言三件事：读不懂的对译，想写得古的改写，想学句法的赏析。"""
    if mode == "to_classical":
        task = (
            f"把这段现代白话改写成文言，文体参照「{era}」：\n"
            "1. 逐句给出改写对照（src 白话 → dst 文言）；\n"
            "2. 虚词、代词、判断句按该时代习惯处理，不用生僻字硬凑；\n"
            "3. polished 给整段成稿，语体统一，可朗读。"
        )
    elif mode == "appreciate":
        task = (
            "赏析这段文言：\n"
            "1. 逐句拆解（src 原句 → dst 白话直译 → note 句式与虚词说明）；\n"
            "2. glossary 列难词，allusions 列典故（name/from/use）；\n"
            "3. reusable 给 3-5 句可以直接化用到小说里的句式，并说明现代怎么用。"
        )
    else:
        task = (
            "把这段文言译成白话：\n"
            "1. 逐句对译（src 原句 → dst 白话），字字有着落，不为通顺漏字；\n"
            "2. note 说明该句的难点：通假、活用、省略、倒装、虚词；\n"
            "3. glossary 列难词；有典故的进 allusions；\n"
            "4. polished 给整段白话成稿，保留原文语气，不要改成现代小说腔。"
        )

    user = f"""【原文】
{text[:6000]}

【任务】
{task}

【字段契约】
{{
  "style_note": "文体判断与依据（如：明清话本白话夹文言，判断依据是……）",
  "lines": [{{"src": "原句", "dst": "译文或改写", "note": "难点/句式说明"}}],
  "glossary": [{{"word": "", "mean": ""}}],
  "allusions": [{{"name": "典故名", "from": "出处", "use": "文中用法"}}],
  "summary": "50 字内说清这段在讲什么",
  "reusable": ["3-5 句可直接化用的句子，附现代用法"],
  "polished": "整段成稿"
}}

{_json_rule()}"""

    return [
        {"role": "system", "content": SYS_CLASSICAL},
        {"role": "user", "content": user},
    ]
