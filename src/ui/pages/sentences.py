"""金句库 —— 拆书产出的好句子，攒起来当风格锚点。

做「已用在哪一章」这个字段，是因为金句的价值在于"用出去"，
只收藏不追踪，攒到 500 条也还是躺在库里。
"""

from __future__ import annotations

import streamlit as st

from src.database import repo
from src.ui import components as ui


def _export_markdown(rows: list) -> str:
    lines = ["# 金句库", ""]
    for row in rows:
        tag = f"（已用于第 {row['used_chapter']} 章）" if row.get("used_chapter") else ""
        lines.append(f"- {row.get('sentence') or ''}　—　{row.get('genre') or '未分类'}{tag}")
    return "\n".join(lines)


def render(novel: dict) -> None:
    nid = novel["id"]
    stats = repo.sentence_stats()

    ui.page_header(
        title="金句库",
        eyebrow="GOLDEN LINES",
        subtitle="拆书拆出来的好句子。写新章节时挑两条当风格锚点，比空喊「文笔好一点」有用。",
        stats=[
            ("总数", f"{stats['total']}"),
            ("已用", f"{stats['used']}"),
            ("未用", f"{stats['unused']}"),
        ],
    )

    c1, c2, c3 = st.columns([2, 1, 1])
    q = c1.text_input("搜索", placeholder="按句子内容搜索", label_visibility="collapsed", key="sent_q")
    genre_options = ["全部题材"] + sorted(
        {s.get("genre") for s in repo.list_sentences(limit=500) if s.get("genre")}
    )
    genre_pick = c2.selectbox("题材", genre_options, label_visibility="collapsed", key="sent_genre")
    only_unused = c3.checkbox("只看未用", value=False, key="sent_unused")

    rows = repo.list_sentences(
        genre=None if genre_pick == "全部题材" else genre_pick,
        q=q or None,
        only_unused=only_unused,
    )

    if not rows:
        ui.empty("💬", "还没有金句", "去「拆书 · 导入导出」拆一本，或者直接粘一句你觉得写得好的话进来。")
    else:
        st.caption(f"共 {len(rows)} 条")
        next_chapter = max([c["num"] for c in repo.list_chapters(nid) if c["word_count"]], default=0) + 1
        for row in rows:
            sid = row["id"]
            used = row.get("used_chapter")
            badge = ui.chip(f"已用于第 {used} 章", "jade") if used else ui.chip("未使用", "mute")
            cols = st.columns([6, 1.3, 0.9])
            cols[0].markdown(
                f'<div style="padding:.5rem .2rem .35rem">'
                f'<div style="font-family:var(--serif);font-size:1rem;line-height:1.85;color:var(--ink)">'
                f'{ui.esc(row.get("sentence"))}</div>'
                f'<div style="margin-top:.3rem;font-size:.74rem;color:var(--ink-3)">'
                f'{ui.esc(row.get("genre") or "未分类")} · {ui.esc(row.get("source") or "手写")}　{badge}</div></div>',
                unsafe_allow_html=True,
            )
            if used:
                if cols[1].button("取消标记", key=f"unuse_{sid}", width="stretch"):
                    repo.mark_sentence_used(sid, None)
                    st.rerun()
            else:
                if cols[1].button(f"用于第 {next_chapter} 章", key=f"use_sent_{sid}", width="stretch"):
                    repo.mark_sentence_used(sid, next_chapter)
                    st.rerun()
            if cols[2].button("删除", key=f"sdel_{sid}", width="stretch"):
                repo.delete_sentence(sid)
                st.rerun()

    ui.spacer(8)
    c4, c5 = st.columns([1, 1])
    with c4:
        with st.expander("＋ 手动添加金句"):
            with st.form("new_sentence"):
                text = st.text_area("句子", height=90)
                g1, g2 = st.columns(2)
                genre = g1.text_input("题材", value=novel.get("genre") or "")
                source = g2.text_input("来源", value="手写")
                if st.form_submit_button("添加", type="primary"):
                    if len(text.strip()) >= 6:
                        repo.add_golden_sentences(nid, genre.strip() or "未分类", [text], source=source.strip())
                        st.rerun()
                    else:
                        st.warning("太短了，至少 6 个字")
    with c5:
        if rows:
            st.download_button(
                "导出当前列表（Markdown）",
                data=_export_markdown(rows),
                file_name="金句库.md",
                mime="text/markdown",
                width="stretch",
            )
