"""选题素材模块 —— 榜单文本解析与对比。

关于"自动抓取起点/番茄排行榜"：本项目**不做**。原因是它需要长期对抗反爬、随时失效，
且抓取正文有明显合规风险。替代方案见下：
- 榜单：用本模块的 `parse_ranking_text()` 解析你自己复制/导出的榜单文本；
- 正文：用 `src.crawler.importer` 导入你拥有或已获授权的 TXT。

粘贴来的榜单格式千奇百怪（带序号、带分隔符、只有书名、带 VIP 标记），
所以解析采用**逐 token 归类**而不是一条死正则：能认出题材/状态/字数的 token 归位，
剩下的第一个当书名、第二个当作者。
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

GENRE_NAMES = (
    "玄幻", "奇幻", "仙侠", "武侠", "都市", "现实", "悬疑", "灵异",
    "科幻", "末世", "言情", "古言", "幻言", "历史", "军事", "体育",
    "游戏", "竞技", "无限流", "轻小说", "二次元", "同人",
)

GENRE_ALIAS = {
    "仙侠": "玄幻",
    "武侠": "玄幻",
    "奇幻": "玄幻",
    "灵异": "悬疑",
    "末世": "科幻",
    "轻小说": "言情",
    "古言": "言情",
    "幻言": "言情",
    "二次元": "游戏",
    "竞技": "游戏",
    "军事": "历史",
    "体育": "都市",
    "现实": "都市",
}

STATUS_WORDS = ("连载", "完结", "已完结", "断更", "新书")

# 表头/说明行：这些行不是榜单条目，直接跳过
SKIP_HINTS = ("排名", "书名", "作者", "更新时间", "推荐票", "月票", "点击", "收藏", "字数", "状态", "题材")

RANK_PREFIX = re.compile(r"^\s*(\d{1,3})\s*[.、)）:：\-\s]\s*")
WORDS_TOKEN = re.compile(r"^\d+(?:\.\d+)?\s*万?字?$")
TITLE_CLEAN = re.compile(r"[《》〈〉\"'“”]")


def _norm_genre(token: str) -> str:
    token = (token or "").strip()
    if token in GENRE_NAMES or token in GENRE_ALIAS:
        return GENRE_ALIAS.get(token, token)
    return ""


def _split_tokens(rest: str) -> List[str]:
    """按制表符、竖线、空格切分；中文书名不会带空格。"""
    rest = rest.replace("｜", "|").replace("／", "/")
    parts = re.split(r"[\t|]+|\s{2,}|\s+", rest)
    return [p.strip(" \u3000·-—") for p in parts if p.strip(" \u3000·-—")]


def parse_ranking_text(text: str) -> List[Dict]:
    """把粘贴的榜单文本解析成结构化条目。解析不出的行会被跳过。"""
    items: List[Dict] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        # 纯分隔线 / 表头
        if set(line) <= set("-=_—· "):
            continue
        if any(hint in line for hint in SKIP_HINTS) and not re.match(r"^\s*\d", line):
            continue

        rank: Optional[int] = None
        match = RANK_PREFIX.match(line)
        if match:
            rank = int(match.group(1))
            line = line[match.end():].strip()
        line = TITLE_CLEAN.sub("", line).strip()
        if len(line) < 2:
            continue

        tokens = _split_tokens(line)
        if not tokens:
            continue

        title = ""
        author = ""
        genre = ""
        status = ""
        words = ""

        for token in tokens:
            genre_hit = _norm_genre(token)
            if genre_hit and not genre:
                genre = genre_hit
                continue
            if token in STATUS_WORDS and not status:
                status = token
                continue
            if WORDS_TOKEN.match(token) and not words:
                words = token.replace(" ", "")
                continue
            if token.startswith(("作者", "by")):
                author = token[2:].strip() or author
                continue
            if not title:
                title = token
            elif not author and len(token) <= 12:
                author = token
        if not title or len(title) > 40:
            continue

        items.append(
            {
                "rank": rank or len(items) + 1,
                "title": title,
                "author": author,
                "genre": genre,
                "status": status,
                "words": words,
            }
        )
    return items


def genre_distribution(items: List[Dict]) -> Dict[str, int]:
    """统计榜单题材分布 —— 用来判断现在什么题材在涨。"""
    dist: Dict[str, int] = {}
    for item in items:
        genre = item.get("genre") or "未标注"
        dist[genre] = dist.get(genre, 0) + 1
    return dict(sorted(dist.items(), key=lambda kv: kv[1], reverse=True))


def hot_keywords(items: List[Dict], top: int = 20) -> List[str]:
    """从书名里抽高频词，做一个粗糙但有效的热点词表。

    整本书名本身不算热词（"深海余烬"出现只是一种书名，不是题材信号）。
    """
    stop = set("的了和与之我他她你上下大小新旧")
    counter: Dict[str, int] = {}
    for item in items:
        title = item.get("title") or ""
        for token in re.findall(r"[\u4e00-\u9fa5]{2,4}", title):
            if any(ch in stop for ch in token):
                continue
            if token == title.replace(" ", ""):
                continue
            counter[token] = counter.get(token, 0) + 1
    ranked = sorted(counter.items(), key=lambda kv: (-kv[1], -len(kv[0])))
    return [word for word, count in ranked if count > 1][:top] or [w for w, _ in ranked[:top]]


def _key(title: str) -> str:
    return TITLE_CLEAN.sub("", str(title or "")).replace(" ", "").strip()


def diff_snapshots(old_items: List[Dict], new_items: List[Dict]) -> Dict[str, List[Dict]]:
    """对比两次榜单：新上榜 / 掉榜 / 名次大幅升降。

    只在「两次都在榜」的条目上算名次变化，阈值 3 名，避免噪声。
    """
    old_map = {_key(i.get("title")): i for i in old_items if _key(i.get("title"))}
    new_map = {_key(i.get("title")): i for i in new_items if _key(i.get("title"))}

    entered = [i for k, i in new_map.items() if k not in old_map]
    dropped = [i for k, i in old_map.items() if k not in new_map]

    rise, fall = [], []
    for key, item in new_map.items():
        base = old_map.get(key)
        if not base:
            continue
        try:
            delta = int(base.get("rank") or 0) - int(item.get("rank") or 0)
        except (TypeError, ValueError):
            continue
        if delta >= 3:
            rise.append({**item, "delta": delta, "old_rank": base.get("rank")})
        elif delta <= -3:
            fall.append({**item, "delta": delta, "old_rank": base.get("rank")})

    rise.sort(key=lambda x: -x["delta"])
    fall.sort(key=lambda x: x["delta"])
    entered.sort(key=lambda x: int(x.get("rank") or 999))
    dropped.sort(key=lambda x: int(x.get("rank") or 999))
    return {"entered": entered, "dropped": dropped, "rise": rise, "fall": fall}


def summarize(items: List[Dict]) -> Dict:
    """一次解析后的整体画像，页面直接拿来展示。"""
    return {
        "count": len(items),
        "genres": genre_distribution(items),
        "keywords": hot_keywords(items),
        "avg_words": _avg_words(items),
    }


def _avg_words(items: List[Dict]) -> str:
    """把「320万字」这类文本折算成万字均值，认不出就返回空串。"""
    values = []
    for item in items:
        raw = str(item.get("words") or "")
        num = re.match(r"(\d+(?:\.\d+)?)", raw)
        if not num:
            continue
        value = float(num.group(1))
        if "千" in raw:
            value /= 10
        values.append(value)
    if not values:
        return ""
    return f"{sum(values) / len(values):.0f} 万字"


if __name__ == "__main__":  # pragma: no cover
    demo = """1. 我在县城当AI总监 张三 都市 连载 120万字
2. 深海回声 李四 悬疑 连载 89万字
3. 剑起苍澜 王五 仙侠 完结 300万字"""
    parsed = parse_ranking_text(demo)
    print(parsed)
    print(genre_distribution(parsed))
