"""AI 味体检 —— 本地规则扫描，零 token 消耗。

为什么不用模型判断"这段像不像 AI 写的"：模型对 AI 腔本身有盲区，
它自己不觉得"仿佛""一丝""缓缓"有什么问题。而这类毛病高度模式化，
用确定性规则扫反而更准、更快、更能解释——作者看到的是"第 7 行第 20 字，
多了一个破折号"，而不是一句"整体略显机械"。

参考 zenstory-ai/oh-story-claudecode 的 /story-deslop 思路：
**先扫，再改**。扫描不判对错，只提示"这里可能是套话，值得看一眼"。
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

# 逐处命中的规则：每命中一次算一处
PATTERN_RULES: List[Dict] = [
    {
        "code": "trailer-ending",
        "label": "预告式结尾",
        "level": "review",
        "hint": "把「悬念预告」删掉。读者读到「才刚刚开始」只会出戏，不如留白。",
        "patterns": [
            r"才[刚将]?刚?开始",
            r"没人知道",
            r"无人知晓",
            r"殊不知",
            r"[他她]不知道的是",
            r"直到多年以后",
            r"命运的齿轮",
        ],
    },
    {
        "code": "not-is-comparison",
        "label": "「不是…而是…」句式",
        "level": "advisory",
        "hint": "这是解释腔。改成人物当场看到、听到、做出的反应。",
        "patterns": [r"不是[^。！？\n]{1,24}?(?:而是|，?而是一种)"],
    },
    {
        "code": "negation-parade",
        "label": "否定排比",
        "level": "advisory",
        "hint": "连用三个「没有/不」是在堆气氛，留一个最狠的就够了。",
        "patterns": [r"没有[^。！？\n]{0,14}[，,]\s*没有[^。！？\n]{0,14}[，,]\s*没有"],
    },
    {
        "code": "voice-contrast",
        "label": "「声音不大，却…」反差句",
        "level": "advisory",
        "hint": "这类反差句已被用滥，直接写这句话造成了什么后果。",
        "patterns": [
            r"声音(?:不大|很轻|很平静)[，,]\s*却",
            r"语气(?:很)?(?:平淡|平静)[，,]\s*却",
            r"看似[^。！？\n]{1,18}?(?:实则|其实|却)",
        ],
    },
    {
        "code": "body-cliche",
        "label": "网文身体反应套话",
        "level": "review",
        "hint": "瞳孔骤缩／倒吸凉气／嘴角上扬：换成这个人特有的小动作。",
        "patterns": [
            r"瞳孔(?:骤|猛|微|一)(?:缩|张)",
            r"倒吸(?:了)?一口(?:凉气|冷气)",
            r"虎躯一震",
            r"嘴角(?:勾起|扬起|微微上扬|露出一丝)",
            r"眼中(?:闪过|划过|掠过)(?:一丝|一抹|一道)",
            r"心(?:中|里)?一(?:紧|沉|凛|颤)",
        ],
    },
    {
        "code": "telling-emotion",
        "label": "直接宣布情绪",
        "level": "review",
        "hint": "「他感到愤怒」是总结。写他做了什么、说了什么。",
        "patterns": [
            r"[他她](?:感到|觉得)(?:一阵|一股|一丝)?(?:愤怒|悲伤|恐惧|羞愧|委屈|无力|绝望)",
            r"[他她](?:感到|感觉到|意识到|明白了)",
            r"心中(?:五味杂陈|涌起|充满)",
            r"内心(?:充满|无比)",
        ],
    },
    {
        "code": "abstract-judgement",
        "label": "抽象大词",
        "level": "advisory",
        "hint": "命运／宿命／羁绊／救赎——抽象词让读者无法代入具体处境。",
        "patterns": [
            r"命运(?:的)?(?:安排|捉弄|齿轮|抉择)",
            r"宿命",
            r"羁绊",
            r"救赎",
            r"说不清道不明",
            r"无法言喻",
            r"难以言说",
            r"复杂的(?:情绪|心情|眼神)",
        ],
    },
    {
        "code": "atmosphere-cliche",
        "label": "气氛套话",
        "level": "advisory",
        "hint": "「空气凝固」不产生画面。写一个具体的声音或动作。",
        "patterns": [
            r"空气(?:仿佛|似乎)?(?:凝固|安静下来|瞬间安静)",
            r"时间(?:仿佛|似乎)?(?:静止|停滞)",
            r"气氛(?:变得|瞬间)?(?:凝重|尴尬|微妙)",
        ],
    },
    {
        "code": "summary-transition",
        "label": "总结式过渡",
        "level": "advisory",
        "hint": "「总之／由此可见」是文章腔，小说里直接推进下一件事。",
        "patterns": [r"^[　\s]*(?:总之|综上所述|由此可见|换句话说|至此)[，,、]", r"总而言之"],
    },
    {
        "code": "outline-leak",
        "label": "大纲词漏进正文",
        "level": "review",
        "hint": "正文里出现了「本章要写」「细纲」「钩子」这类工作词，是生成串台。",
        "patterns": [
            r"本章(?:要写|任务|内容)",
            r"细纲",
            r"结尾钩子",
            r"（待补）",
            r"\[待补\]",
        ],
    },
]

# 密度类规则：单个词不算问题，一多就是 AI 腔
DENSITY_RULES: List[Dict] = [
    {
        "code": "em-dash",
        "label": "破折号过密",
        "level": "advisory",
        "hint": "破折号一多，读起来像旁白在不停补充解释。",
        "patterns": [r"——"],
        "per_k": 3.0,
    },
    {
        "code": "cliche-tic",
        "label": "口癖词密度高",
        "level": "advisory",
        "hint": "仿佛／一丝／缓缓／微微／不禁——这些词本身没错，扎堆就是 AI 味。",
        "patterns": [
            r"仿佛",
            r"似乎",
            r"一丝",
            r"一抹",
            r"缓缓",
            r"微微",
            r"不禁",
            r"不由自主",
            r"若有所思",
            r"意味深长",
            r"不动声色",
            r"不易察觉",
            r"深吸一口气",
        ],
        "per_k": 6.0,
    },
]


def _clean_chars(text: str) -> int:
    """只数正文有效字符，空白与换行不计入密度分母。"""
    return len(re.sub(r"\s", "", text or ""))


def _snippet(line: str, start: int, end: int, pad: int = 9) -> str:
    left = max(0, start - pad)
    right = min(len(line), end + pad)
    return ("…" if left else "") + line[left:right].strip() + ("…" if right < len(line) else "")


def scan(text: str) -> Dict:
    """扫描一段正文，返回命中清单与干净度评分。

    score 是"干净度"：100 分完全干净，越低说明套话越密。按每千字密度折算，
    所以长章节不会因为篇幅大而被无端扣分。
    """
    text = (text or "").replace("\r\n", "\n")
    chars = _clean_chars(text)
    hits: List[Dict] = []
    by_rule: Dict[str, Dict] = {}

    if chars == 0:
        return {
            "chars": 0,
            "total": 0,
            "review": 0,
            "advisory": 0,
            "score": 100,
            "verdict": "空文本",
            "hits": [],
            "by_rule": [],
            "density": [],
        }

    lines = text.split("\n")
    for lineno, line in enumerate(lines, 1):
        if not line.strip():
            continue
        for rule in PATTERN_RULES:
            for pattern in rule["patterns"]:
                for m in re.finditer(pattern, line):
                    hits.append(
                        {
                            "line": lineno,
                            "rule": rule["code"],
                            "label": rule["label"],
                            "level": rule["level"],
                            "text": _snippet(line, m.start(), m.end()),
                            "hint": rule["hint"],
                        }
                    )
                    bucket = by_rule.setdefault(
                        rule["code"],
                        {"code": rule["code"], "label": rule["label"], "level": rule["level"], "count": 0},
                    )
                    bucket["count"] += 1

    # 密度类：整篇统计，超过每千字阈值才报一条
    density: List[Dict] = []
    for rule in DENSITY_RULES:
        count = sum(len(re.findall(p, text)) for p in rule["patterns"])
        if not count:
            continue
        rate = count / max(chars, 1) * 1000
        if rate <= rule["per_k"]:
            continue
        density.append(
            {
                "code": rule["code"],
                "label": rule["label"],
                "level": rule["level"],
                "count": count,
                "rate": round(rate, 1),
                "limit": rule["per_k"],
                "hint": rule["hint"],
            }
        )
        by_rule[rule["code"]] = {
            "code": rule["code"],
            "label": rule["label"],
            "level": rule["level"],
            "count": count,
        }

    review = sum(1 for h in hits if h["level"] == "review") + sum(
        1 for d in density if d["level"] == "review"
    )
    advisory = len(hits) + len(density) - review

    weighted = review * 1.0 + advisory * 0.55
    per_k = weighted / max(chars, 1) * 1000
    score = int(max(0, min(100, round(100 - per_k * 9))))

    if score >= 90:
        verdict = "干净"
    elif score >= 78:
        verdict = "轻微"
    elif score >= 62:
        verdict = "偏重"
    else:
        verdict = "严重"

    hits.sort(key=lambda h: (0 if h["level"] == "review" else 1, h["line"]))
    return {
        "chars": chars,
        "total": len(hits) + len(density),
        "review": review,
        "advisory": advisory,
        "score": score,
        "verdict": verdict,
        "hits": hits[:200],
        "by_rule": sorted(by_rule.values(), key=lambda x: -x["count"]),
        "density": density,
    }


def scan_chapters(chapters: List[Dict], limit: int = 100) -> Dict:
    """整本书扫一遍，按章给出评分，并汇总全书问题分布。"""
    rows: List[Dict] = []
    total_chars = 0
    weighted = 0.0
    by_rule: Dict[str, Dict] = {}

    for ch in chapters[:limit]:
        content = ch.get("content") or ""
        if not content.strip():
            continue
        result = scan(content)
        total_chars += result["chars"]
        weighted += (result["review"] * 1.0 + result["advisory"] * 0.55)
        for item in result["by_rule"]:
            bucket = by_rule.setdefault(
                item["code"], {"code": item["code"], "label": item["label"], "count": 0}
            )
            bucket["count"] += item["count"]
        rows.append(
            {
                "num": ch.get("num"),
                "title": ch.get("title") or "",
                "chars": result["chars"],
                "score": result["score"],
                "verdict": result["verdict"],
                "total": result["total"],
                "review": result["review"],
            }
        )

    per_k = (weighted / total_chars * 1000) if total_chars else 0
    overall = int(max(0, min(100, round(100 - per_k * 9)))) if total_chars else 100
    rows.sort(key=lambda r: r["score"])
    return {
        "chapters": rows,
        "total_chars": total_chars,
        "score": overall,
        "by_rule": sorted(by_rule.values(), key=lambda x: -x["count"]),
    }


def rewrite_hint(scan_result: Dict, top: int = 3) -> str:
    """把扫描结果压缩成一句能塞进 prompt 的修改指令。"""
    if not scan_result.get("total"):
        return ""
    parts = []
    for item in scan_result.get("by_rule", [])[:top]:
        parts.append(f"{item['label']}（{item['count']} 处）")
    return "；".join(parts)


def worst(scan_result: Optional[Dict]) -> bool:
    return bool(scan_result) and scan_result.get("score", 100) < 62
