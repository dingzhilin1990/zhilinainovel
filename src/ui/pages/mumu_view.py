"""故事资产 —— 分级大纲 / 人物关系 / 组织势力 / 职业体系 / 故事记忆 / 情节曲线。

这些结构化资产既是导入项目带来的，也可以由后续沉淀产生。页面负责让人
看得见、搜得到；同时展示「本章写作上下文」让作者知道 AI 到底看到了什么。
数据读取统一走 src.core.assets，缺表/老项目自动降级为空。
"""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from src.core import assets as A
from src.core import context as ctx_mod
from src.ui import components as ui

MEM_LABELS = {
    "chapter_summary": "章节摘要", "character_event": "角色事件",
    "foreshadow": "伏笔", "hook": "钩子", "plot_point": "情节点",
}


def _table(rows: list, columns: dict, height: int = 420) -> None:
    if not rows:
        ui.empty("📭", "暂无数据", "这本书还没有这类故事资产。")
        return
    df = pd.DataFrame(rows)
    df = df[[c for c in columns if c in df.columns]].rename(columns=columns)
    st.dataframe(df, use_container_width=True, height=min(height, 40 + len(df) * 34))


def _curve_svg(points: list[dict]) -> str:
    """手绘 SVG 双折线：情绪强度(0-1) 与冲突强度(0-10)，不引图表库。"""
    pts = [p for p in points if (p.get("chapter_num") or 0) > 0]
    if len(pts) < 2:
        return ""
    w, h, pad = 640, 210, 26
    n = len(pts)

    def xy(i, v):
        x = pad + (w - 2 * pad) * i / max(1, n - 1)
        y = h - pad - (h - 2 * pad) * max(0.0, min(1.0, v))
        return round(x, 1), round(y, 1)

    emo = [xy(i, float(p.get("emotional_intensity") or 0)) for i, p in enumerate(pts)]
    cfl = [xy(i, float(p.get("conflict_level") or 0) / 10) for i, p in enumerate(pts)]
    line1 = " ".join(f"{x},{y}" for x, y in emo)
    line2 = " ".join(f"{x},{y}" for x, y in cfl)
    peak = max(range(n), key=lambda i: float(pts[i].get("emotional_intensity") or 0))
    px, py = emo[peak]
    grid = "".join(
        f'<line x1="{pad}" y1="{pad + (h-2*pad)*k/4}" x2="{w-pad}" '
        f'y2="{pad + (h-2*pad)*k/4}" stroke="rgba(255,255,255,.08)" stroke-width="1"/>'
        for k in range(5)
    )
    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%" style="max-width:{w}px">'
        f'{grid}'
        f'<polyline points="{line2}" fill="none" stroke="#E8558F" stroke-width="1.6" opacity=".75"/>'
        f'<polyline points="{line1}" fill="none" stroke="#7EB6F6" stroke-width="2.2"/>'
        f'<circle cx="{px}" cy="{py}" r="4" fill="#7EB6F6"/>'
        f'<text x="{px+7}" y="{py-7}" fill="#9FB6D4" font-size="11">'
        f'峰值 第{pts[peak]["chapter_num"]}章 · {pts[peak].get("emotional_tone") or ""}</text>'
        f'<text x="{pad}" y="{h-6}" fill="#7C8DA6" font-size="11">第{pts[0]["chapter_num"]}章</text>'
        f'<text x="{w-pad-60}" y="{h-6}" fill="#7C8DA6" font-size="11">第{pts[-1]["chapter_num"]}章</text>'
        f'</svg>'
    )


def render(novel: dict) -> None:
    nid = novel["id"]
    counts = A.summary(nid)
    total_mem = counts.get("story_memories", 0)

    ui.page_header(
        title="故事资产",
        eyebrow="STORY ASSETS",
        subtitle="分级大纲、人物关系、势力与职业、逐章故事记忆和情节曲线；"
                 "写下一章时，与本章相关的资产会自动注入提示词。",
        stats=[
            ("分级大纲", str(counts.get("outlines", 0))),
            ("人物关系", str(counts.get("relationships", 0))),
            ("故事记忆", f"{total_mem:,}"),
            ("情节分析", str(counts.get("plot_analyses", 0))),
        ],
    )

    tab_mem, tab_rel, tab_org, tab_outline, tab_curve, tab_style, tab_ctx = st.tabs(
        ["🧠 故事记忆", "🔗 人物关系", "🏛 组织与职业",
         "🧭 分级大纲", "📈 情节曲线", "🎨 文风预设", "⚙️ 写作上下文"]
    )

    # ---------------------------------------------------------- 故事记忆
    with tab_mem:
        c1, c2, c3 = st.columns([2, 1, 1])
        keyword = c1.text_input("搜索记忆内容", key="asset_mem_kw", placeholder="角色名 / 道具 / 事件关键词")
        chapter = c2.number_input("只看第 N 章附近", min_value=0, max_value=9999, value=0, step=1, key="asset_mem_ch")
        limit = c3.selectbox("最多显示", [40, 80, 150, 300], index=0, key="asset_mem_limit")
        mems = A.memories(nid, int(chapter or 0), keyword.strip(), int(limit))
        st.caption(f"命中 {len(mems)} 条 / 全书 {total_mem:,} 条" +
                   ("（关键词模式：全书检索）" if keyword.strip() else
                    "（默认显示当前章前后 5 章）" if chapter else "（默认按重要度取前若干条）"))
        for m in mems[:80]:
            label = (f"第{m.get('timeline') or 0}章 · "
                     f"{MEM_LABELS.get(m.get('memory_type') or '', m.get('memory_type') or '记忆')} · "
                     f"{m.get('title') or ''}")
            with st.expander(label):
                st.markdown(m.get("content") or "（无内容）")
                full = m.get("full_context") or ""
                if full and full != m.get("content"):
                    st.caption("完整上下文")
                    st.markdown(full[:2000])
                tags = m.get("related_characters") or m.get("tags")
                if tags:
                    st.caption(f"关联：{str(tags)[:300]}")
        if not mems:
            ui.empty("🧠", "没有匹配的记忆", "换个关键词，或清空章节限制。")

    # ---------------------------------------------------------- 人物关系
    with tab_rel:
        rels = A.relationships(nid)
        names = sorted({r.get("source_name") or "" for r in rels} |
                       {r.get("target_name") or "" for r in rels})
        picked = st.selectbox("按角色筛选", ["全部"] + [n for n in names if n], key="asset_rel_name")
        shown = [r for r in rels
                 if picked == "全部" or picked in (r.get("source_name"), r.get("target_name"))]
        _table(shown, {"source_name": "角色A", "target_name": "角色B", "name": "关系",
                       "intimacy": "亲密度", "status": "状态", "description": "说明"})
        if shown:
            chips = " ".join(
                ui.chip(f"{r['source_name']} —{r.get('name') or '关联'}→ {r['target_name']}", "mute")
                for r in shown[:40]
            )
            st.markdown(chips, unsafe_allow_html=True)

    # ---------------------------------------------------------- 组织与职业
    with tab_org:
        orgs, members = A.organizations(nid), A.org_members(nid)
        _table(orgs, {"name": "组织", "parent_name": "上级", "power_level": "势力值",
                      "member_count": "成员数", "location": "所在地", "motto": "信条", "purpose": "宗旨"})
        if members:
            st.markdown("**组织成员**")
            _table(members, {"org_name": "组织", "character_name": "角色", "position": "职位",
                             "rank": "等级", "loyalty": "忠诚", "contribution": "贡献"})
        careers, ccs = A.careers(nid), A.character_careers(nid)
        if careers:
            st.markdown("**职业体系**")
            _table(careers, {"name": "职业", "career_type": "类型", "category": "分类",
                             "max_stage": "最高阶", "description": "说明"})
        if ccs:
            st.markdown("**角色职业**")
            _table(ccs, {"character_name": "角色", "career_name": "职业",
                         "career_type": "类型", "stage": "当前阶", "notes": "备注"})

    # ---------------------------------------------------------- 分级大纲
    with tab_outline:
        items = A.outlines(nid)
        if not items:
            ui.empty("🧭", "暂无分级大纲", "这本书还没有细纲级的大纲资产。")
        for o in items:
            st_key = o.get("structure") or "{}"
            try:
                stt = json.loads(st_key) if isinstance(st_key, str) else (st_key or {})
            except Exception:
                stt = {}
            with st.expander(f"[{o.get('order_index') or 0}] {o.get('title') or '未命名'}"):
                if o.get("content"):
                    st.markdown(o["content"])
                bits = []
                for label, key in (("出场", "characters"), ("要点", "key_points"),
                                   ("场景", "scenes")):
                    if stt.get(key):
                        bits.append(f"**{label}**：" + "、".join(str(x) for x in stt[key][:8]))
                if stt.get("emotion"):
                    bits.append(f"**情绪基调**：{stt['emotion']}")
                if stt.get("goal"):
                    bits.append(f"**叙事目标**：{stt['goal']}")
                if bits:
                    st.markdown("　\n".join(bits))

    # ---------------------------------------------------------- 情节曲线
    with tab_curve:
        curve = A.emotion_curve(nid)
        if curve:
            svg = _curve_svg(curve)
            if svg:
                st.markdown(svg, unsafe_allow_html=True)
                st.caption("蓝线＝情绪强度（0–1），粉线＝冲突强度（0–10 归一化）")
            peaks = sorted(curve, key=lambda p: float(p.get("emotional_intensity") or 0), reverse=True)[:8]
            st.markdown("**情绪峰值章**")
            _table(peaks, {"chapter_num": "章", "plot_stage": "阶段",
                           "emotional_tone": "情绪", "emotional_intensity": "强度",
                           "conflict_level": "冲突"}, height=300)
        else:
            ui.empty("📈", "暂无情节分析", "导入或运行章节分析后，这里会出现逐章曲线。")

    # ---------------------------------------------------------- 文风预设
    with tab_style:
        styles = A.writing_styles(nid)
        if not styles:
            ui.empty("🎨", "暂无文风预设", "导入项目或在后续版本中沉淀文风契约后，这里会出现。")
        else:
            own = [s for s in styles if s.get("novel_id") == nid]
            common = [s for s in styles if s.get("novel_id") == 0]
            st.caption(f"本书专属 {len(own)} 套 · 通用预设 {len(common)} 套；"
                       "专属预设会作为「文风契约」注入写作上下文。")
            for s in styles:
                mark = "★ 本书" if s.get("novel_id") == nid else "通用"
                with st.expander(f"[{mark}] {s.get('name') or ''} · {s.get('style_type') or ''}"):
                    if s.get("description"):
                        st.markdown(s["description"])
                    st.code((s.get("prompt") or "")[:3000], language="text")

    # ---------------------------------------------------------- 写作上下文
    with tab_ctx:
        st.caption("这一章生成正文时，模型实际会读到的资产（与写作台同一套装配逻辑）。")
        num = st.number_input("章号", min_value=1, max_value=9999,
                              value=max(1, int(novel.get("target_chapters") or 1)),
                              step=1, key="asset_ctx_num")
        try:
            story = ctx_mod.build_context(nid, int(num))
            stats = story.stats()
            cols = st.columns(4)
            for col, (label, key) in zip(cols, (("故事资产", "assets"), ("角色卡", "characters"),
                                                ("未收伏笔", "foreshadows"), ("合计", "total"))):
                col.metric(label, f"{stats.get(key, 0):,} 字")
            st.markdown("**本章资产块**")
            block = story.asset_block()
            st.code(block or "（这一章没有可用资产）", language="text")
            if story.due_foreshadows:
                st.markdown("**本章该收的伏笔**")
                for f in story.due_foreshadows:
                    ui.todo(f["title"], f"计划第 {f['payoff_chapter']} 章回收", "warn")
        except Exception as exc:  # noqa: BLE001
            st.warning(f"上下文装配失败：{exc}")
