"""烂尾续写 —— 把一本没写完的书读透，再接着写。

三步走，每步都能停：

1. **读**：粘贴/上传原文 → 模型只吃「开头 + 结尾」，产出主线、断点、角色现状、未回收线索；
2. **立**：把原文导成项目，原作章节标为已定稿（既成事实），设定/伏笔/前情一并写进库；
3. **续**：按报告规划后续章节细纲 → 去写作台逐章写。

为什么不做「一键续写到底」：作者的判断力才是价值所在。报告先给出来，
方向由人挑，AI 只负责把它写顺、写像。
"""

from __future__ import annotations

import streamlit as st

from src.core import genres, pipeline
from src.crawler import importer
from src.database import repo
from src.ui import components as ui

FLOW_HINT = "原文只读一次：先出报告，再决定要不要立项目。"


def _read_upload(uploaded) -> str:
    if uploaded is None:
        return ""
    for enc in ("utf-8", "gbk", "gb18030"):
        try:
            return uploaded.read().decode(enc)
        except UnicodeDecodeError:
            uploaded.seek(0)
    return ""


def _report_view(report: dict) -> None:
    ui.stat_strip(
        [
            ("原文", f"{report.get('chars_analyzed', 0):,}", "字"),
            ("章节", f"{report.get('chapters', 0)}", "章"),
            ("线索", f"{len(report.get('threads') or [])}", "条"),
            ("角色", f"{len(report.get('characters') or [])}", "个"),
        ]
    )

    left, right = st.columns([1.25, 1], gap="large")
    with left:
        ui.card("原作主线", ui.esc(report.get("summary")))
        ui.card("断点", ui.esc(report.get("breakpoint_note")) or "（模型没给出断点，续写时请自行补一句）")
        if report.get("style"):
            ui.card("文风", ui.esc(report.get("style")))
    with right:
        threads = report.get("threads") or []
        ui.section("未回收线索", f"{len(threads)} 条")
        if not threads:
            st.caption("没有识别出明确线索。可以手动在「设定 → 伏笔」里补。")
        for item in threads[:8]:
            ui.todo(item.get("title") or "", item.get("detail") or "", "info")

        ui.spacer(10)
        chars = report.get("characters") or []
        if chars:
            with st.expander(f"角色现状 · {len(chars)} 个", expanded=False):
                for ch in chars:
                    st.markdown(
                        f"**{ui.esc(ch.get('name'))}**　"
                        f"{ui.esc(ch.get('role') or '')}　"
                        f"{ui.esc(ch.get('status_note') or '')}"
                    )

    directions = report.get("directions") or []
    if directions:
        ui.section("续写方向", "挑一个方向，或直接在下面写补充要求")
        cols = st.columns(len(directions), gap="medium")
        for col, item in zip(cols, directions):
            with col:
                st.markdown(
                    f'<div class="zin-card" style="min-height:150px">'
                    f'<div class="zin-card-title">{ui.esc(item.get("title"))}</div>'
                    f'<div class="zin-card-body">{ui.esc(item.get("desc"))}</div>'
                    f'<div style="margin-top:.4rem;font-size:.72rem;color:var(--ink-3)">'
                    f'风险：{ui.esc(item.get("risk") or "—")}</div></div>',
                    unsafe_allow_html=True,
                )


def render(novel: dict) -> None:
    ui.page_header(
        title="烂尾续写",
        eyebrow="CONTINUE",
        subtitle="上传没写完的书，先把主线、断点、伏笔读清楚，再接着往下写。",
    )

    current = repo.get_continuation_report(novel["id"])
    if current:
        st.markdown(
            f'<div class="zin-card"><div class="zin-card-title">当前项目已有续写报告</div>'
            f'<div class="zin-card-body">{ui.esc((current.get("summary") or "")[:220])}…</div></div>',
            unsafe_allow_html=True,
        )

    tab_read, tab_build, tab_continue = st.tabs(["① 读原文", "② 立项目", "③ 续写"])

    # ------------------------------------------------------------ ① 读
    with tab_read:
        st.caption(FLOW_HINT)
        uploaded = st.file_uploader("上传 TXT（未完结的稿子）", type=["txt"], key="cont_file")
        raw = _read_upload(uploaded)
        pasted = st.text_area("或者直接粘贴原文", height=180, key="cont_paste")
        text = pasted.strip() or raw

        c1, c2, c3 = st.columns([2, 1, 1])
        title = c1.text_input("书名（留空则用「续写·未命名」）", key="cont_title")
        genre_list = ["自动判断"] + list(genres.GENRE_GENES)
        genre = c2.selectbox("题材", genre_list, key="cont_genre")
        c3.caption(f"已读取 {len(text):,} 字")

        if text:
            preview = importer.preview(text)
            st.caption(
                f"识别到 **{preview['count']}** 章、约 {ui.fmt_words_long(preview['words'])}。"
                "（切章只用本地规则，不会调模型）"
            )

        if st.button("开始读这本书", type="primary", key="cont_analyze"):
            if len(text) < 1000:
                st.warning("原文太短，至少 1000 字。")
            else:
                with st.spinner("正在读原文：主线、断点、角色、线索…"):
                    try:
                        st.session_state["cont_report"] = pipeline.analyze_unfinished(
                            text,
                            title=title.strip(),
                            genre="" if genre == "自动判断" else genre,
                        )
                        st.session_state["cont_text"] = text
                    except Exception as exc:  # noqa: BLE001
                        ui.err(exc)

        report = st.session_state.get("cont_report")
        if report:
            ui.spacer(8)
            ui.section("读完了", "确认无误就去「② 立项目」")
            _report_view(report)

    # ------------------------------------------------------------ ② 立
    with tab_build:
        report = st.session_state.get("cont_report") or (current or None)
        if not report:
            ui.empty("📖", "还没有读到报告", "先在「① 读原文」里跑一次分析。")
            return

        text = st.session_state.get("cont_text") or ""
        if not text:
            st.warning("这一轮还没有原文正文。重新上传/粘贴一次原文并跑「读原文」，才能导入。")
            if report.get("summary"):
                st.caption("已有报告：" + (report.get("summary") or "")[:200] + "…")
        else:
            st.caption("会把原作章节原样导入并标为「已定稿」，人物与线索写进设定台账，前情摘要直接取报告。")
            c1, c2, c3 = st.columns(3)
            title_in = c1.text_input("项目书名", value=st.session_state.get("cont_title") or "续写·未命名", key="cont_build_title")
            genre_list = list(genres.GENRE_GENES)
            default_genre = report.get("genre") if report.get("genre") in genre_list else novel.get("genre", "都市")
            genre_in = c2.selectbox(
                "题材", genre_list, index=genre_list.index(default_genre) if default_genre in genre_list else 0,
                key="cont_build_genre",
            )
            words_in = c3.number_input("每章目标字数", 1500, 5000, 2500, step=100, key="cont_build_words")

            c4, c5 = st.columns(2)
            extra_n = c4.number_input("顺手规划几章续写细纲（0 = 先不规划）", 0, 20, 5, key="cont_build_extra")
            length = c5.selectbox("篇幅", list(genres.LENGTH_RULES), index=2, key="cont_build_length")

            if st.button("导入并建立项目", type="primary", key="cont_build"):
                with st.spinner("正在导入章节、写入设定与伏笔…"):
                    try:
                        res = pipeline.import_unfinished(
                            text,
                            report,
                            title=title_in,
                            genre=genre_in,
                            length=length,
                            words_per_chapter=int(words_in),
                            extra_chapters=int(extra_n),
                        )
                    except Exception as exc:  # noqa: BLE001
                        ui.err(exc)
                        res = None
                if res:
                    st.session_state["novel_id"] = res["novel"]["id"]
                    st.session_state["cont_built"] = res
                    st.success(
                        f"已建立《{res['novel']['title']}》：导入 {res['imported_chapters']} 章，"
                        f"续写从第 {res['next_num']} 章开始。"
                    )
                    st.rerun()

        built = st.session_state.get("cont_built")
        if built:
            ui.stat_strip(
                [
                    ("导入章节", f"{built['imported_chapters']}", "章"),
                    ("续写起点", f"第 {built['next_num']} 章", ""),
                    ("每章字数", f"{built['novel'].get('words_per_chapter')}", "字"),
                ]
            )
            st.info("项目已就绪。去「③ 续写」规划细纲，或直接去写作台开始写。")

    # ------------------------------------------------------------ ③ 续
    with tab_continue:
        report = current or st.session_state.get("cont_report")
        if not report:
            ui.empty("🚧", "还没有续写报告", "先跑一次「读原文」。")
            return

        chapters = repo.list_chapters(novel["id"], with_content=True)
        written = [c for c in chapters if (c.get("content") or "").strip()]
        next_num = max([c["num"] for c in written], default=0) + 1
        ui.stat_strip(
            [
                ("原作", f"{len(written)}", "章"),
                ("续写起点", f"第 {next_num} 章", ""),
                ("现有细纲", f"{len([c for c in chapters if not (c.get('content') or '').strip()])}", "章"),
            ]
        )

        c1, c2 = st.columns([1, 3])
        start = c1.number_input("从第几章开始", 1, 999, next_num, key="cont_start")
        count = c2.slider("规划几章", 1, 12, 5, key="cont_count")
        extra = st.text_area(
            "续写补充要求（可选）",
            height=80,
            placeholder="例如：先让失踪的师父露面；别急着揭穿身世；保持双线叙事",
            key="cont_extra",
        )

        if st.button("生成续写细纲", type="primary", key="cont_plan"):
            with st.spinner("按原作线索规划中…"):
                try:
                    res = pipeline.plan_continuation(novel["id"], int(start), int(count), extra)
                    st.toast(f"规划了 {len(res['planned'])} 章")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    ui.err(exc)

        planned = [c for c in repo.list_chapters(novel["id"]) if c["num"] >= next_num]
        if planned:
            ui.section("待写章节", "点章节去写作台")
            for ch in planned[:12]:
                st.markdown(
                    f'<div class="zin-card" style="min-height:0">'
                    f'<div class="zin-card-title">第 {ch["num"]} 章 · {ui.esc(ch["title"]) or "未命名"}</div>'
                    f'<div class="zin-card-body">{ui.esc(ch.get("beat") or "（还没有细纲）")}</div></div>',
                    unsafe_allow_html=True,
                )
        if st.button("去写作台续写", key="cont_go_write"):
            st.session_state["write_num_" + str(novel["id"])] = next_num
            st.session_state["nav"] = "write"
            st.rerun()
