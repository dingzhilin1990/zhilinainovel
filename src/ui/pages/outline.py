"""大纲 —— 章节细纲的规划、编辑与"AI 到底看到了什么"的透视。"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.core import context as ctx_mod
from src.core import pipeline
from src.database import repo
from src.ui import components as ui


def render(novel: dict) -> None:
    nid = novel["id"]
    chapters = repo.list_chapters(nid)
    stats = novel["stats"]

    ui.page_header(
        title="大纲与细纲",
        eyebrow="OUTLINE",
        subtitle="先把每一章写什么钉死，正文才不会跑偏；细纲越具体，AI 越少自由发挥。",
        stats=[("已规划", f"{len(chapters)} 章"), ("已写", f"{stats['written_chapters']} 章")],
    )

    with st.container(border=True):
        c1, c2, c3, c4 = st.columns([1.2, 1.2, 2, 1.4])
        next_start = max([c["num"] for c in chapters], default=0) + 1
        start = c1.number_input("起始章", 1, 2000, next_start, key="plan_start")
        count = c2.number_input("生成章数", 1, 20, 8, key="plan_count")
        c3.caption("续规划会自动避开已有正文的章节，不会覆盖你写过的内容。")
        if c4.button("生成细纲", type="primary", width="stretch"):
            with st.spinner(f"正在规划第 {start}–{start + count - 1} 章…"):
                try:
                    res = pipeline.plan_chapters(nid, int(start), int(count))
                    st.success(f"完成，新增 {len(res['planned'])} 章")
                    if res["skipped"]:
                        st.caption(f"跳过 {len(res['skipped'])} 章（已有正文）")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    ui.err(exc)

    if not chapters:
        ui.empty("🧭", "还没有章节", "点上面的「生成细纲」，让 AI 先把整本书的骨架搭出来。")
        return

    table = pd.DataFrame(
        [
            {
                "章": c["num"],
                "标题": c["title"] or "",
                "细纲": c["beat"] or "",
                "钩子": c["hook"] or "",
                "状态": ui.STATUS_LABEL.get(c["status"], c["status"]),
                "字数": c["word_count"],
            }
            for c in chapters
        ]
    )
    st.dataframe(
        table,
        hide_index=True,
        height=360,
        width="stretch",
        column_config={
            "章": st.column_config.NumberColumn("章", width="small"),
            "标题": st.column_config.TextColumn("标题", width="medium"),
            "细纲": st.column_config.TextColumn("细纲", width="large"),
            "钩子": st.column_config.TextColumn("钩子", width="medium"),
            "状态": st.column_config.TextColumn("状态", width="small"),
            "字数": st.column_config.NumberColumn("字数", width="small"),
        },
    )

    left, right = st.columns([1.25, 1], gap="large")

    with left:
        ui.section("编辑细纲")
        pick = st.selectbox(
            "选择章节",
            [c["num"] for c in chapters],
            format_func=lambda n: f"第 {n} 章 · {next((c['title'] for c in chapters if c['num'] == n), '') or '未命名'}",
            key="outline_pick",
            label_visibility="collapsed",
        )
        target = next(c for c in chapters if c["num"] == pick)
        with st.form("edit_beat"):
            t = st.text_input("标题", value=target["title"] or "")
            b = st.text_area("本章要写什么", value=target["beat"] or "", height=130)
            h = st.text_input("结尾钩子", value=target["hook"] or "")
            if st.form_submit_button("保存细纲", type="primary"):
                repo.upsert_chapter(nid, pick, title=t.strip(), beat=b, hook=h)
                st.success("已保存")
                st.rerun()

    with right:
        ui.section("上下文透视", "AI 写这一章时真正看到的内容")
        ctx_num = st.selectbox(
            "章节",
            [c["num"] for c in chapters],
            index=len(chapters) - 1,
            key="ctx_num",
            label_visibility="collapsed",
        )
        story = ctx_mod.build_context(nid, ctx_num)
        s = story.stats()
        ui.stat_strip(
            [
                ("档案", f"{s['bible']}", "字"),
                ("到期伏笔", f"{s['due']}", "字"),
                ("前情", f"{s['summary']}", "字"),
                ("前章原文", f"{s['prev_chapters']}", "字"),
            ],
            tight=True,
        )
        with st.expander(f"展开完整提示词（{s['total']} 字）"):
            st.code(story.render(), language="text")

        if s["total"] > 9000:
            st.warning("注入内容偏多，可能挤压正文额度。可以调低「最近章节原文」或压缩前情。")

    st.divider()
    _fork_panel(nid, chapters)


# ---------------------------------------------------------------- 多线推演


def _fork_panel(nid: int, chapters: list) -> None:
    """推演几条互斥走向，作者挑一条落成细纲。

    关键取舍：推演只写候选计划，不碰正文。AI 可以提建议，但不能替作者决定故事走向。
    """
    ui.section("剧情推演", "动笔前先看几条互斥走向，挑一条落成细纲")
    nums = [c["num"] for c in chapters]
    planned = next((c["num"] for c in chapters if not c["word_count"]), nums[-1])

    f1, f2, f3 = st.columns([1.4, 1.1, 1.6])
    fork_num = f1.selectbox(
        "为哪一章推演",
        nums,
        index=nums.index(planned) if planned in nums else len(nums) - 1,
        key="fork_num",
        format_func=lambda n: f"第 {n} 章",
    )
    fork_n = f2.slider("走向数", 2, 4, 3, key="fork_n")
    f3.caption("推演不改正文，只留候选计划；采用后写进本章细纲。")
    if f3.button("开始推演", type="primary", width="stretch", key="fork_run"):
        with st.spinner("正在推演走向，约 30–60 秒…"):
            try:
                res = pipeline.fork_branches(nid, fork_num, int(fork_n))
                if not res["branches"]:
                    st.warning("模型没有给出可用走向，换个章节再试。")
                else:
                    st.session_state.pop(f"fork_pick_{nid}_{fork_num}", None)
            except Exception as exc:  # noqa: BLE001
                ui.err(exc)

    rows = repo.list_branches(nid, fork_num)
    if not rows:
        return

    cols = st.columns(min(len(rows), 3), gap="medium")
    for i, row in enumerate(rows):
        payload = row["payload"] or {}
        col = cols[i % len(cols)]
        with col:
            adopted = "　" + ui.chip("已采用", "jade") if row.get("adopted") else ""
            beats = "".join(
                f'<div style="margin-top:.3rem">· {ui.esc(b)}</div>' for b in (payload.get("beats") or [])
            )
            fit = payload.get("fit") or 0
            st.markdown(
                f'<div class="zin-card" style="min-height:210px">'
                f'<div class="zin-card-title">{ui.esc(payload.get("title"))}{adopted}</div>'
                f'<div class="zin-card-body">{ui.esc(payload.get("summary"))}'
                f'<div style="margin-top:.4rem;font-size:.78rem;color:var(--ink-3)">匹配度 {fit}</div>'
                f"{beats}</div></div>",
                unsafe_allow_html=True,
            )
            if payload.get("choice"):
                st.caption(f"关键选择：{payload['choice']}")
            if payload.get("risk"):
                st.caption(f"风险：{payload['risk']}")
            if st.button("采用这条", key=f"adopt_{row['id']}", width="stretch"):
                try:
                    pipeline.adopt_branch(nid, fork_num, row["id"])
                    st.success(f"已写入第 {fork_num} 章细纲")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    ui.err(exc)
