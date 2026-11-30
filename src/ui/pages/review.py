"""审校 —— 两条线：模型一致性审校 + 本地 AI 味体检。

一致性审校要花 token（模型交叉比对），AI 味体检不花（纯规则扫描）。
所以默认先给体检结果，作者决定哪里值得动模型。
"""

from __future__ import annotations

import streamlit as st

from src.core import deslop, pipeline
from src.database import repo
from src.ui import components as ui


def _ring(score: int, label: str, color_hi: int = 85, color_mid: int = 70) -> str:
    color = "var(--jade)" if score >= color_hi else ("var(--amber)" if score >= color_mid else "var(--seal)")
    pct = max(0, min(100, score))
    return (
        f'<div class="zin-ring" style="--pct:{pct};'
        f'background:conic-gradient({color} calc({pct} * 1%), rgba(255,255,255,.10) 0)">'
        f'<div class="zin-ring-inner"><b>{score}</b><span>{label}</span></div></div>'
    )


def render(novel: dict) -> None:
    nid = novel["id"]
    chapters = [c for c in repo.list_chapters(nid, with_content=True) if (c.get("content") or "").strip()]

    ui.page_header(
        title="审校",
        eyebrow="REVIEW",
        subtitle="AI 味体检（本地规则，不花 token）先扫一遍，再用模型做一致性交叉检查。",
        stats=[("可审章节", f"{len(chapters)} 章")],
    )

    if not chapters:
        ui.empty("🔍", "还没有正文可审", "先写一两章，再回来做检查。")
        return

    tab_slop, tab_logic = st.tabs(["AI 味体检", "一致性审校"])
    with tab_slop:
        _deslop_tab(nid, chapters)
    with tab_logic:
        _consistency_tab(nid, chapters)


# ---------------------------------------------------------------- AI 味体检


def _deslop_tab(nid: int, chapters: list) -> None:
    result = deslop.scan_chapters(chapters)
    rows = result["chapters"]

    left, right = st.columns([1, 3.4], gap="large")
    with left:
        st.markdown(
            f'<div style="display:flex;flex-direction:column;align-items:center;gap:.6rem;padding:.6rem 0">'
            f'{_ring(int(result["score"]), "干净度")}'
            f'<div style="font-size:.78rem;color:var(--ink-3)">{result["total_chars"]} 字 · {len(rows)} 章</div>'
            f"</div>",
            unsafe_allow_html=True,
        )

    with right:
        if result["by_rule"]:
            chips = "".join(
                ui.chip(f"{item['label']} ×{item['count']}", "seal" if item["count"] > 8 else "mute")
                for item in result["by_rule"][:8]
            )
            st.markdown(f"<div>{chips}</div>", unsafe_allow_html=True)
        else:
            st.success("全书没有命中任何套话规则。")

        st.markdown('<div class="zin-navlabel">最需要处理的章节</div>', unsafe_allow_html=True)
        for row in rows[:6]:
            tone = "var(--jade)" if row["score"] >= 90 else ("var(--amber)" if row["score"] >= 62 else "var(--seal)")
            st.markdown(
                f'<div style="display:flex;gap:.6rem;align-items:baseline;padding:.2rem 0">'
                f'<b style="color:{tone};min-width:2.2rem">{row["score"]}</b>'
                f'<span style="flex:1">第 {row["num"]} 章 · {ui.esc(row["title"]) or "未命名"}</span>'
                f'<span style="color:var(--ink-3);font-size:.76rem">{row["total"]} 处 · {row["chars"]} 字</span>'
                f"</div>",
                unsafe_allow_html=True,
            )

    st.divider()
    nums = [c["num"] for c in chapters]
    c1, c2 = st.columns([1, 3])
    target = c1.selectbox("逐处查看", nums, index=len(nums) - 1, key="ds_num", format_func=lambda n: f"第 {n} 章")
    chapter = next((c for c in chapters if c["num"] == target), None)
    scan = deslop.scan(chapter.get("content") or "")
    c2.caption(
        f"第 {target} 章 {scan['chars']} 字 · {scan['total']} 处命中 · {scan['score']} 分（{scan['verdict']}）"
    )

    if scan["hits"]:
        for hit in scan["hits"][:40]:
            badge = "⛔" if hit["level"] == "review" else "·"
            with st.expander(f"{badge} 第 {hit['line']} 行｜{hit['label']}｜{hit['text'][:40]}"):
                st.markdown(f"**原文**：{hit['text']}")
                st.markdown(f"**为什么**：{hit['hint']}")
    else:
        st.success("这一章没有命中逐处规则。")

    for item in scan["density"]:
        st.markdown(
            f"**⚠️ {item['label']}**　{item['count']} 处，每千字 {item['rate']}（阈值 {item['limit']}）　{item['hint']}"
        )

    if scan["hits"] or scan["density"]:
        st.divider()
        hint = deslop.rewrite_hint(scan, top=4)
        st.caption(f"可以把这句话直接给「按意见重写」：去掉这些套话，用具体动作和对白替代——{hint}")
        cc1, cc2 = st.columns([2, 1])
        cc1.text_input(
            "重写意见（复制到写作台用）",
            value=f"去掉套话（{hint}），把这些地方改成具体的动作、对白或细节，情节不变。",
            key=f"ds_hint_{target}",
            label_visibility="collapsed",
        )
        if cc2.button("在写作台打开本章", width="stretch", key="ds_goto"):
            st.session_state["nav"] = "write"
            st.session_state[f"write_num_{nid}"] = target
            st.rerun()


# ---------------------------------------------------------------- 一致性审校


def _consistency_tab(nid: int, chapters: list) -> None:
    last = chapters[-1]["num"]
    max_span = min(10, len(chapters))
    with st.container(border=True):
        c1, c2, c3 = st.columns([1.4, 1.6, 1.4])
        from_num = c1.number_input("从第几章开始", 1, max(2, last), max(1, last - 4), key="rv_from")
        if max_span > 1:
            span = c2.slider("检查章数", 1, max_span, min(5, max_span), key="rv_span")
        else:
            span = 1
            c2.caption("目前只有 1 章可审")
        c3.caption("模型会交叉比对这几章的正文、角色卡和伏笔台账。")
        if c3.button("开始审校", type="primary", width="stretch"):
            with st.spinner("审校中，约 30–60 秒…"):
                try:
                    st.session_state[f"review_{nid}"] = pipeline.review(nid, int(from_num), 0, int(span))
                except Exception as exc:  # noqa: BLE001
                    ui.err(exc)

    result = st.session_state.get(f"review_{nid}")
    if not result:
        ui.empty(
            "🔍",
            "还没有审校结果",
            "设定范围后点「开始审校」。它会比对章节正文、角色卡和伏笔台账，找出设定冲突与角色走形。",
        )
        return

    left, right = st.columns([1, 3.4], gap="large")
    with left:
        st.markdown(
            f'<div style="display:flex;flex-direction:column;align-items:center;gap:.6rem;padding:1rem 0">'
            f'{_ring(int(result.get("score") or 0), "一致性")}'
            f'<div style="font-size:.78rem;color:var(--ink-3)">检查了第 {"、".join(str(n) for n in result.get("chapters", []))} 章</div>'
            f"</div>",
            unsafe_allow_html=True,
        )

    with right:
        if result.get("summary"):
            st.info(result["summary"])
        issues = result.get("issues") or []
        if not issues:
            st.success("没有发现明显问题。")
        for item in issues:
            chapter_no = item.get("chapter") or item.get("chapter_num") or "?"
            kind = item.get("type") or "问题"
            ui.todo(f"第 {chapter_no} 章 · {kind}", item.get("detail") or "", "warn")
            if item.get("suggestion"):
                st.caption(f"↳ 建议：{item['suggestion']}")

    if st.button("清空结果"):
        st.session_state.pop(f"review_{nid}", None)
        st.rerun()
