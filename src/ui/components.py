"""可复用界面组件 —— 把 HTML 拼装集中在这里，页面代码只描述"放什么"。

Streamlit 原生控件的表达力有限，凡是要"看起来像产品"的地方（页头、指标条、
空状态、待办条、章节行）都用一小段 HTML 渲染；需要交互的地方仍然用原生控件，
保证 rerun / 状态管理不会失控。
"""

from __future__ import annotations

import html
from typing import Iterable, List, Optional, Sequence, Tuple

import streamlit as st

from src import config

STATUS_LABEL = {"planned": "待写", "draft": "草稿", "final": "已定稿"}
STATUS_CHIP = {"planned": "mute", "draft": "amber", "final": "jade"}


def fmt_words(n: int) -> str:
    n = int(n or 0)
    if n >= 10000:
        return f"{n / 10000:.2f} 万"
    return f"{n:,}"


def fmt_words_long(n: int) -> str:
    n = int(n or 0)
    return f"{n / 10000:.2f} 万字" if n >= 10000 else f"{n} 字"


def err(exc: Exception) -> None:
    """统一错误提示：把技术异常翻译成用户能看懂的话。"""
    from src.core import llm

    if isinstance(exc, llm.MissingKeyError):
        st.error("未配置 API Key：请设置环境变量 OPENAI_API_KEY 后重启容器。")
    elif isinstance(exc, llm.LLMError):
        st.error(f"模型调用失败：{exc}")
    elif isinstance(exc, ValueError):
        st.warning(str(exc))
    else:
        st.error(f"出错了：{type(exc).__name__}: {exc}")


def esc(text: Optional[str]) -> str:
    return html.escape(str(text or ""))


def chip(text: str, kind: str = "mute") -> str:
    return f'<span class="zin-chip zin-chip-{kind}">{esc(text)}</span>'


def status_chip(status: str) -> str:
    return chip(STATUS_LABEL.get(status, status or "未知"), STATUS_CHIP.get(status, "mute"))


def dot(status: str) -> str:
    return f'<span class="zin-dot zin-dot-{status if status in ("planned", "draft", "final") else "planned"}"></span>'


# ---------------------------------------------------------------- 页头


def page_header(
    title: str,
    eyebrow: str,
    subtitle: str = "",
    stats: Sequence[Tuple[str, str]] = (),
    pct: Optional[int] = None,
) -> None:
    """页面顶部：左侧标题信息，右侧关键数字 + 可选进度环。"""
    side = ""
    if stats or pct is not None:
        parts: List[str] = []
        for label, value in stats:
            parts.append(f'<div class="zin-hero-stat"><b>{esc(value)}</b><span>{esc(label)}</span></div>')
        if pct is not None:
            parts.append(
                f'<div class="zin-ring" style="--pct:{max(0, min(100, int(pct)))}">'
                f'<div class="zin-ring-inner"><b>{int(pct)}%</b><span>进度</span></div></div>'
            )
        side = f'<div class="zin-hero-side">{"".join(parts)}</div>'

    st.markdown(
        f"""
<div class="zin-hero">
  <div>
    <div class="zin-eyebrow">{esc(eyebrow)}</div>
    <div class="zin-title">{esc(title)}</div>
    {f'<div class="zin-sub">{esc(subtitle)}</div>' if subtitle else ''}
  </div>
  {side}
</div>""",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------- 指标条


def stat_strip(items: Iterable[Tuple[str, str, str]], tight: bool = False) -> None:
    """一行小指标卡。items = [(标签, 主数字, 说明)]，说明可为空。

    tight=True 时排成两列网格，适合窄栏（侧栏/右面板）。
    """
    cells = []
    for label, value, hint in items:
        # 注意：不要写成 f'{f"..."}' 里再塞转义引号 —— 容器是 Python 3.11，
        # f-string 表达式内出现反斜杠会直接 SyntaxError（3.12+ 才允许）。
        hint_html = f'<div class="zin-stat-hint">{esc(hint)}</div>' if hint else ""
        cells.append(
            f'<div class="zin-stat"><div class="zin-stat-label">{esc(label)}</div>'
            f'<div class="zin-stat-value">{value}</div>'
            f"{hint_html}</div>"
        )
    cls = "zin-stats zin-stats-tight" if tight else "zin-stats"
    st.markdown(f'<div class="{cls}">{"".join(cells)}</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------- 区块与卡片


def section(title: str, hint: str = "") -> None:
    st.markdown(
        f'<div class="zin-section"><h3>{esc(title)}</h3>'
        f'{f"<span>{esc(hint)}</span>" if hint else ""}</div>',
        unsafe_allow_html=True,
    )


def card(title: str, body: str) -> None:
    st.markdown(
        f'<div class="zin-card"><div class="zin-card-title">{esc(title)}</div>'
        f'<div class="zin-card-body">{body}</div></div>',
        unsafe_allow_html=True,
    )


def empty(icon: str, title: str, desc: str) -> None:
    st.markdown(
        f'<div class="zin-empty"><div class="zin-empty-icon">{icon}</div>'
        f"<b>{esc(title)}</b><p>{esc(desc)}</p></div>",
        unsafe_allow_html=True,
    )


def todo(title: str, desc: str, level: str = "info") -> None:
    """待办条：level = warn / info / ok。"""
    st.markdown(
        f'<div class="zin-todo zin-todo-{level}"><div class="zin-todo-bar"></div>'
        f'<div class="zin-todo-body"><b>{esc(title)}</b><span>{esc(desc)}</span></div></div>',
        unsafe_allow_html=True,
    )


def chapter_line(num: int, title: str, words: int, status: str, active: bool = False) -> str:
    cls = "zin-chapter zin-chapter-active" if active else "zin-chapter"
    return (
        f'<div class="{cls}">{dot(status)}'
        f'<span class="zin-chapter-num">{num:02d}</span>'
        f'<span class="zin-chapter-title">{esc(title) or f"第{num}章"}</span>'
        f'<span class="zin-chapter-words">{fmt_words(words) if words else "—"}</span></div>'
    )


def manuscript(text: str, height: str = "62vh") -> None:
    """只读的正文纸面（用于对照阅读）。"""
    st.markdown(
        f'<div class="zin-paper" style="max-height:{height}">{esc(text)}</div>',
        unsafe_allow_html=True,
    )


def word_bars(series: Sequence[dict], height: int = 118) -> None:
    """每章字数柱状图。

    不用 st.bar_chart 是因为 altair 在这个宽度下会把轴标签转 45 度并截断，
    看起来像坏了。自己画两行 div（柱 + 轴），反而干净、可控。
    """
    if not series:
        return
    peak = max([int(item.get("words") or 0) for item in series] + [1])
    peak = max(1, round(peak * 1.08))  # 留一点顶部余量，柱子不要顶到天花板
    many = len(series) > 40
    bars, labels = [], []
    for item in series:
        words = int(item.get("words") or 0)
        h = max(2, round(words / peak * 100))
        zero = " zero" if words == 0 else ""
        title = f"第 {item.get('num')} 章 · {fmt_words_long(words)}"
        bars.append(f'<div class="zin-bar{zero}" title="{esc(title)}"><i style="height:{h}%"></i></div>')
        labels.append(f"<span>{item.get('num')}</span>")
    st.markdown(
        f'<div class="zin-bars{" many" if many else ""}" style="height:{height}px">{"".join(bars)}</div>'
        f'<div class="zin-axis{" many" if many else ""}">{"".join(labels)}</div>',
        unsafe_allow_html=True,
    )


def emotion_curve(points: Sequence[dict], height: int = 150) -> None:
    """情绪曲线：拆书出来的逐段张力折线。

    手写 SVG 而不是 st.line_chart，原因同 word_bars —— altair 在这个宽度下轴标签会转角度被截断。
    没有采样点时不画假数据，退回调用方展示文字描述。
    """
    pts = [p for p in points if isinstance(p, dict)]
    if len(pts) < 2:
        return

    left, right, top, bottom = 14.0, 646.0, 14.0, 116.0
    span = right - left
    high = bottom - top

    def xy(item: dict) -> tuple:
        pos = max(0.0, min(100.0, float(item.get("pos") or 0)))
        tension = max(0.0, min(100.0, float(item.get("tension") or 0)))
        return left + pos / 100 * span, bottom - tension / 100 * high

    coords = [xy(p) for p in pts]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    area = f"{coords[0][0]:.1f},{bottom:.1f} " + line + f" {coords[-1][0]:.1f},{bottom:.1f}"

    peak_index = max(range(len(pts)), key=lambda i: float(pts[i].get("tension") or 0))
    px, py = coords[peak_index]
    peak_label = (pts[peak_index].get("label") or "峰值").replace("<", "")

    ticks = []
    for frac, name in ((0, "开篇"), (0.5, "中段"), (1, "章末")):
        tx = left + frac * span
        ticks.append(
            f'<line x1="{tx:.1f}" y1="{bottom}" x2="{tx:.1f}" y2="{bottom + 4}" stroke="var(--line)" stroke-width="1"/>'
            f'<text x="{tx:.1f}" y="{bottom + 16}" font-size="11" text-anchor="middle" fill="var(--ink-3)">{name}</text>'
        )

    st.markdown(
        f'<svg viewBox="0 0 660 132" width="100%" style="height:{height}px" preserveAspectRatio="none">'
        f'<polygon points="{area}" fill="var(--seal-soft)" opacity=".55"/>'
        f'<polyline points="{line}" fill="none" stroke="var(--seal)" stroke-width="1.6" stroke-linejoin="round"/>'
        f'<line x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}" stroke="var(--line)" stroke-width="1"/>'
        f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.4" fill="var(--seal)"/>'
        f'<text x="{px:.1f}" y="{max(11, py - 8):.1f}" font-size="11" text-anchor="middle" fill="var(--ink)">{esc(peak_label)}</text>'
        f'{"".join(ticks)}</svg>',
        unsafe_allow_html=True,
    )


def spacer(height: int = 8) -> None:
    st.markdown(f'<div style="height:{height}px"></div>', unsafe_allow_html=True)


def container(key: str = "", **kwargs):
    """带 key 的容器：会给 DOM 加 `st-key-<key>` 类，便于写作用域样式。

    `key` 参数是较新版本才有的，旧版本降级为普通容器（样式退化，不影响功能）。
    """
    if key:
        try:
            return st.container(key=key, **kwargs)
        except TypeError:
            pass
    return st.container(**kwargs)


def brand() -> None:
    name = config.BRAND_NAME
    mark = name[0] if name else "纸"
    st.markdown(
        '<div class="zin-brand">'
        f'<div class="zin-brand-mark">{esc(mark)}</div>'
        f'<div class="zin-brand-text"><b>{esc(name)}</b>'
        f'<span>{esc(config.BRAND_SUB)}</span></div>'
        "</div>",
        unsafe_allow_html=True,
    )
