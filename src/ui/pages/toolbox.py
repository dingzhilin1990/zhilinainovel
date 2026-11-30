"""工具箱 —— 把已经写好的能力放出来：对话、场景、润色、起名。

这四样在 v0.4 之前只存在于 `pipeline` / `NovelGenerator` 里，只能靠写代码调用。
它们的共同点是「短、快、不用整章跑」——写作卡住时，要的是五分钟拿到一个可用的段落。
"""

from __future__ import annotations

import streamlit as st

from src.core import genres, pipeline
from src.database import repo
from src.ui import components as ui

TONE = {"normal": "平静", "tense": "紧张", "sad": "低落", "angry": "愤怒", "sweet": "暧昧"}
LEVEL = {"light": "轻度（只修病句与重复）", "medium": "中度（改句式、加细节）", "heavy": "重度（重写表达、保留情节）"}
CLASSIC_MODE = {"to_modern": "文言 → 白话", "to_classical": "白话 → 文言", "appreciate": "赏析与化用"}
CLASSIC_ERA = ["先秦", "汉魏六朝", "唐宋", "明清"]


def _target_chapter(novel: dict, key: str) -> int:
    chapters = repo.list_chapters(novel["id"])
    last = max([c["num"] for c in chapters], default=0) or 1
    return int(
        st.number_input("插入到第几章末尾", 1, max(2, last + 1), last, key=key)
    )


def _insert(novel: dict, num: int, text: str, tag: str) -> None:
    """把生成的段落追加到指定章末尾，覆盖前先存快照。"""
    if not text.strip():
        st.warning("没有内容可插入。")
        return
    chapter = repo.get_chapter(novel["id"], num) or {}
    old = chapter.get("content") or ""
    if old.strip():
        repo.snapshot_chapter(novel["id"], num, source=tag)
    new_content = (old.rstrip() + "\n\n" + text.strip()) if old.strip() else text.strip()
    repo.upsert_chapter(novel["id"], num, content=new_content, word_count=len(new_content))
    st.success(f"已插入第 {num} 章末尾（{len(text)} 字）。原内容已存快照，可在写作台回滚。")


def render(novel: dict) -> None:
    nid = novel["id"]
    characters = repo.list_characters(nid)

    ui.page_header(
        title="工具箱",
        eyebrow="TOOLBOX",
        subtitle="卡住的时候用：写一段对话、铺一个场景、把糙句子润一遍、起一批名字。",
        stats=[("角色可用", f"{len(characters)}")],
    )

    tab_dlg, tab_scene, tab_polish, tab_name, tab_idea, tab_classic = st.tabs(
        ["对话", "场景", "润色", "起名", "灵感", "文言"]
    )

    # ------------------------------------------------------------ 对话
    with tab_dlg:
        names = [c["name"] for c in characters]
        if len(names) < 2:
            st.caption("角色卡不足两个，先去「设定」页补角色，或直接在下面手填名字。")
        c1, c2 = st.columns(2)
        a = c1.text_input("角色 A", value=names[0] if names else "", key="dlg_a")
        b = c2.text_input("角色 B", value=names[1] if len(names) > 1 else "", key="dlg_b")
        context = st.text_area("场景与处境", height=90, key="dlg_ctx", placeholder="例如：两人在停职通知下来后第一次见面，谁都不先开口")
        c3, c4 = st.columns([1, 1])
        emotion = c3.selectbox("情绪基调", list(TONE), format_func=lambda k: TONE[k], key="dlg_tone")
        chapter_num = _target_chapter(novel, "dlg_ch")

        if st.button("写这段对话", type="primary", key="dlg_run"):
            if not a.strip() or not b.strip():
                st.warning("两个角色名都要填。")
            else:
                with st.spinner("写对话中…"):
                    try:
                        st.session_state["dlg_result"] = pipeline.dialogue(a.strip(), b.strip(), context, emotion)
                    except Exception as exc:  # noqa: BLE001
                        ui.err(exc)

        result = st.session_state.get("dlg_result")
        if result:
            with st.container(border=True):
                st.markdown(result)
            if st.button("插入到正文", key="dlg_insert", type="primary"):
                _insert(novel, chapter_num, result, "toolbox-dialogue")

    # ------------------------------------------------------------ 场景
    with tab_scene:
        s1, s2, s3 = st.columns(3)
        location = s1.text_input("地点", placeholder="县局三楼会议室", key="sc_loc")
        when = s2.text_input("时间", placeholder="凌晨两点", key="sc_time")
        mood = s3.text_input("氛围", placeholder="压抑、有火药味", key="sc_mood")
        events_raw = st.text_area("必须发生的事件（一行一件）", height=80, key="sc_events")
        c5, c6 = st.columns(2)
        words = c5.slider("目标字数", 200, 1200, 400, step=100, key="sc_words")
        scene_ch = _target_chapter(novel, "sc_ch")

        if st.button("写这个场景", type="primary", key="sc_run"):
            if not location.strip():
                st.warning("地点至少填一个。")
            else:
                events = [line.strip() for line in events_raw.splitlines() if line.strip()]
                with st.spinner("写场景中…"):
                    try:
                        st.session_state["scene_result"] = pipeline.scene(
                            location.strip(), when.strip() or "未指定", mood.strip() or "自然", events, words
                        )
                    except Exception as exc:  # noqa: BLE001
                        ui.err(exc)

        scene_text = st.session_state.get("scene_result")
        if scene_text:
            with st.container(border=True):
                st.markdown(scene_text)
            if st.button("插入到正文", key="sc_insert", type="primary"):
                _insert(novel, scene_ch, scene_text, "toolbox-scene")

    # ------------------------------------------------------------ 润色
    with tab_polish:
        source = st.text_area("要润色的段落", height=200, key="pol_ctx")
        p1, p2 = st.columns([1, 1])
        level = p1.selectbox("力度", list(LEVEL), format_func=lambda k: LEVEL[k], index=1, key="pol_level")
        pol_ch = _target_chapter(novel, "pol_ch")

        if st.button("开始润色", type="primary", key="pol_run"):
            if len(source.strip()) < 20:
                st.warning("太短了，至少 20 字。")
            else:
                with st.spinner("润色中…"):
                    try:
                        st.session_state["polish_result"] = pipeline.polish(source, level)
                    except Exception as exc:  # noqa: BLE001
                        ui.err(exc)

        polished = st.session_state.get("polish_result")
        if polished:
            left, right = st.columns(2, gap="medium")
            left.caption("原稿")
            left.text_area("原稿", value=source, height=260, label_visibility="collapsed", disabled=True, key="pol_left")
            right.caption("润色后")
            right.text_area("润色后", value=polished, height=260, label_visibility="collapsed", key="pol_right")
            st.caption(f"原 {len(source)} 字 → 润色后 {len(polished)} 字")
            if st.button("整段追加到章节末尾", key="pol_insert"):
                _insert(novel, pol_ch, polished, "toolbox-polish")

    # ------------------------------------------------------------ 起名
    with tab_name:
        n1, n2, n3 = st.columns([1, 1, 1])
        from src.core import genres

        genre_list = list(genres.GENRE_GENES)
        genre = n1.selectbox(
            "题材", genre_list, index=genre_list.index(novel["genre"]) if novel.get("genre") in genre_list else 0,
            key="nm_genre",
        )
        kind = n2.selectbox("起什么名", ["人名", "地名", "功法/技能", "组织/门派", "书名"], key="nm_kind")
        count = n3.slider("数量", 5, 20, 10, key="nm_count")
        hint = st.text_input("风格偏好（可选）", placeholder="例如：偏古风、带点江湖气", key="nm_hint")

        if st.button("开始起名", type="primary", key="nm_run"):
            with st.spinner("起名中…"):
                try:
                    st.session_state["names_result"] = pipeline.names(genre, kind, count, hint)
                except Exception as exc:  # noqa: BLE001
                    ui.err(exc)

        rows = st.session_state.get("names_result")
        if rows:
            st.dataframe(rows, width="stretch", hide_index=True)
            st.caption("点表格可复制单格；也可以整列导出。")

    # ------------------------------------------------------------ 灵感
    with tab_idea:
        st.caption("一个点子最容易死在“想不出怎么开头”。这里一次给几个能直接下笔的切入点。")
        i1, i2 = st.columns([3, 1])
        seed = i1.text_input(
            "一句话卖点",
            key="idea_seed",
            placeholder="例如：县公司的小职员发现全公司的 AI 都在偷偷帮他写材料",
        )
        cnt = i2.number_input("条数", 3, 8, 5, key="idea_cnt")
        i3, i4 = st.columns([1, 1])
        genre = i3.selectbox("题材", list(genres.GENRE_GENES), index=0, key="idea_genre")
        platform = i4.text_input("目标平台（选填）", placeholder="番茄 / 起点 / 晋江", key="idea_plat")

        if st.button("来几个切入点", type="primary", key="idea_run"):
            if not seed.strip():
                st.warning("先写一句卖点。")
            else:
                with st.spinner("构思中…"):
                    try:
                        st.session_state["idea_result"] = pipeline.ideas(
                            seed.strip(), genre, int(cnt), platform.strip()
                        )
                    except Exception as exc:  # noqa: BLE001
                        ui.err(exc)

        for item in st.session_state.get("idea_result") or []:
            with st.container(border=True):
                head = f"**{item['title']}**"
                if item.get("cost"):
                    head += f"　`成本 {item['cost']}`"
                st.markdown(head)
                if item.get("opening"):
                    st.markdown(f"**开场**：{item['opening']}")
                if item.get("twist"):
                    st.markdown(f"**反常**：{item['twist']}")
                if item.get("why"):
                    st.caption(f"追读理由：{item['why']}")
                if st.button("用这句当本书卖点", key=f"idea_use_{item['title']}"):
                    repo.update_novel(nid, theme=item["title"] + "｜" + item.get("opening", "")[:80])
                    st.success("已写入「设定 → 一句话卖点」")

    # ------------------------------------------------------------ 文言
    with tab_classic:
        st.caption("读不懂就译，想写得古就改，想学句法就拆。对译字字有着落，不为通顺漏字。")

        m1, m2 = st.columns([2, 1])
        mode = m1.radio(
            "模式",
            list(CLASSIC_MODE),
            format_func=lambda k: CLASSIC_MODE[k],
            horizontal=True,
            label_visibility="collapsed",
            key="cls_mode",
        )
        era = m2.selectbox(
            "目标文体",
            CLASSIC_ERA,
            index=3,
            key="cls_era",
            disabled=mode != "to_classical",
            help="只在「白话 → 文言」时生效：先秦尚简，明清近话本。",
        )
        source = st.text_area(
            "原文",
            height=180,
            key="cls_text",
            placeholder="文言：粘贴一段古文（可整篇，也可只一段）\n白话：粘贴要改写成文言的内容",
        )
        if st.button("开始", type="primary", key="cls_run"):
            if len(source.strip()) < 8:
                st.warning("文本太短，至少一句。")
            else:
                with st.spinner("逐句处理中…"):
                    try:
                        st.session_state["cls_result"] = pipeline.classical(source, mode, era)
                    except Exception as exc:  # noqa: BLE001
                        ui.err(exc)

        res = st.session_state.get("cls_result")
        if res:
            if res.get("summary"):
                st.markdown(f"**这段在讲**：{res['summary']}")
            if res.get("style_note"):
                st.caption(f"文体判断：{res['style_note']}")

            if res.get("lines"):
                rows = [
                    {"原句": item.get("src", ""), "译文 / 改写": item.get("dst", ""), "说明": item.get("note", "")}
                    for item in res["lines"]
                ]
                st.dataframe(rows, width="stretch", hide_index=True)

            if res.get("glossary"):
                with st.expander(f"难词（{len(res['glossary'])}）"):
                    for item in res["glossary"]:
                        st.markdown(f"- **{item.get('word', '')}**　{item.get('mean', '')}")
            if res.get("allusions"):
                with st.expander(f"典故（{len(res['allusions'])}）"):
                    for item in res["allusions"]:
                        st.markdown(
                            f"- **{item.get('name', '')}**　出自{item.get('from', '')}　用法：{item.get('use', '')}"
                        )
            if res.get("reusable"):
                st.markdown("**可化用的句式**")
                for line in res["reusable"]:
                    st.markdown(f"- {line}")

            if res.get("polished"):
                st.markdown('<div class="zin-navlabel">整段成稿</div>', unsafe_allow_html=True)
                with st.container(border=True):
                    st.markdown(res["polished"])
                cl_ch = _target_chapter(novel, "cls_ch")
                if st.button("整段追加到章节末尾", key="cls_insert"):
                    _insert(novel, cl_ch, res["polished"], "toolbox-classical")
