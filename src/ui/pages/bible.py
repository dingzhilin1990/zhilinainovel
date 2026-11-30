"""设定与资料 —— 世界观、角色卡、伏笔台账、前情提要。

分四块而不是铺一页长表单，是因为这四样东西的"使用频率"完全不同：
基本设定一次定型，角色卡偶尔修订，伏笔台账每章都要翻，前情提要基本是只读的。
"""

from __future__ import annotations

import streamlit as st

from src.core import genres, pipeline
from src.database import repo
from src.ui import components as ui


def render(novel: dict) -> None:
    nid = novel["id"]
    characters = repo.list_characters(nid)
    foreshadows = repo.list_foreshadows(nid)
    state = repo.get_state(nid)
    open_fs = [f for f in foreshadows if f["status"] == "open"]

    ui.page_header(
        title="设定与资料",
        eyebrow="STORY BIBLE",
        subtitle="世界观、角色卡、伏笔台账 —— 这三样决定 AI 会不会把人物写崩。",
        stats=[("角色", f"{len(characters)}"), ("未收伏笔", f"{len(open_fs)}")],
    )

    tab_basic, tab_chars, tab_fs, tab_summary = st.tabs(["基本信息", "角色卡", "伏笔台账", "前情提要"])

    # ------------------------------------------------------------ 基本信息
    with tab_basic:
        with st.form("novel_basic"):
            c1, c2 = st.columns(2)
            new_title = c1.text_input("书名", value=novel["title"])
            genre_list = list(genres.GENRE_GENES)
            new_genre = c2.selectbox(
                "题材", genre_list, index=genre_list.index(novel["genre"]) if novel["genre"] in genre_list else 0
            )
            c3, c4, c5 = st.columns(3)
            length_list = list(genres.LENGTH_RULES)
            new_length = c3.selectbox(
                "篇幅", length_list, index=length_list.index(novel["length"]) if novel["length"] in length_list else 1
            )
            new_target = c4.number_input("计划章数", 1, 1000, int(novel["target_chapters"] or 30))
            new_words = c5.number_input("每章字数", 500, 8000, int(novel["words_per_chapter"] or 2500), step=100)
            new_theme = st.text_input("一句话卖点", value=novel["theme"] or "", placeholder="例如：体制内小职员靠 AI 逆袭")
            new_synopsis = st.text_area("简介", value=novel["synopsis"] or "", height=90)
            new_worldview = st.text_area("世界观设定", value=novel["worldview"] or "", height=200)
            new_style = st.text_area("文风要求", value=novel["style"] or "", height=80)

            if st.form_submit_button("保存设定", type="primary", width="stretch"):
                repo.update_novel(
                    nid,
                    title=new_title,
                    genre=new_genre,
                    length=new_length,
                    target_chapters=int(new_target),
                    words_per_chapter=int(new_words),
                    theme=new_theme,
                    synopsis=new_synopsis,
                    worldview=new_worldview,
                    style=new_style,
                )
                st.success("已保存")
                st.rerun()

        with st.expander("让 AI 重新规划整套设定"):
            st.caption("会重写简介、世界观、文风、角色卡、伏笔和首批细纲。已有正文不受影响，但角色卡会被整体替换。")
            batch = st.slider("首批生成多少章细纲", 3, 20, 12)
            if st.button("开始重新规划（约 1 分钟）", type="primary"):
                with st.spinner("生成中…"):
                    try:
                        pipeline.bootstrap(nid, batch=batch)
                        st.success("已更新")
                        st.rerun()
                    except Exception as exc:  # noqa: BLE001
                        ui.err(exc)

    # ------------------------------------------------------------ 角色卡
    with tab_chars:
        if not characters:
            ui.empty("👥", "还没有角色卡", "可以点下面的「新增角色」，或者让 AI 重新规划整套设定。")

        for row_start in range(0, len(characters), 2):
            cols = st.columns(2, gap="medium")
            for offset, ch in enumerate(characters[row_start : row_start + 2]):
                with cols[offset]:
                    detail = []
                    for label, key in (
                        ("性格", "personality"),
                        ("动机", "motivation"),
                        ("能力", "ability"),
                        ("说话", "speech_style"),
                        ("弧线", "arc"),
                    ):
                        if ch.get(key):
                            detail.append(
                                f'<div style="margin-top:.3rem"><span style="color:var(--ink-3)">{label}</span>　'
                                f'{ui.esc(ch[key])}</div>'
                            )
                    status_note = (
                        f'<div style="margin-top:.55rem;padding-top:.5rem;border-top:1px dashed var(--hair);color:var(--ink-2)">'
                        f"<span style=\"color:var(--ink-3)\">当前</span>　{ui.esc(ch['status_note'])}</div>"
                        if ch.get("status_note")
                        else ""
                    )
                    truth = ""
                    if (ch.get("secrets") or "").strip():
                        reveal = int(ch.get("reveal_chapter") or 0)
                        tag = f"第 {reveal} 章揭示" if reveal else "揭示章未定"
                        truth = (
                            '<div style="margin-top:.55rem;padding:.5rem .6rem;border-left:3px solid var(--seal);'
                            'background:rgba(232,85,143,.12);font-size:.8rem;color:#FFB3AC">'
                            f'<b>作者真相</b>　<span style="opacity:.75">{ui.esc(tag)}</span><br>'
                            f'{ui.esc(ch["secrets"])}</div>'
                        )
                    st.markdown(
                        f'<div class="zin-card" style="min-height:150px">'
                        f'<div style="display:flex;align-items:center;gap:.5rem;margin-bottom:.5rem">'
                        f'<b style="font-size:1rem;color:var(--ink)">{ui.esc(ch["name"])}</b>'
                        f'{ui.chip(ch.get("role") or "配角", "seal" if ch.get("role") in ("主角", "女主", "男主") else "mute")}'
                        f'<span style="color:var(--ink-3);font-size:.78rem">{ui.esc("·".join(x for x in (ch.get("gender"), ch.get("age")) if x))}</span>'
                        f"</div>"
                        f'<div style="font-size:.875rem;line-height:1.7;color:var(--ink-2)">{"".join(detail) or "（还没有细节）"}</div>'
                        f"{truth}{status_note}</div>",
                        unsafe_allow_html=True,
                    )
                    with st.expander("编辑 / 删除"):
                        with st.form(f"char_form_{ch['id']}"):
                            f1, f2 = st.columns(2)
                            name = f1.text_input("姓名", value=ch["name"], key=f"cn_{ch['id']}")
                            role = f2.text_input("定位", value=ch.get("role") or "配角", key=f"cr_{ch['id']}")
                            f3, f4 = st.columns(2)
                            gender = f3.text_input("性别", value=ch.get("gender") or "", key=f"cg_{ch['id']}")
                            age = f4.text_input("年龄", value=ch.get("age") or "", key=f"ca_{ch['id']}")
                            personality = st.text_area("性格", value=ch.get("personality") or "", height=60, key=f"cp_{ch['id']}")
                            motivation = st.text_area("动机", value=ch.get("motivation") or "", height=60, key=f"cm_{ch['id']}")
                            ability = st.text_area("能力", value=ch.get("ability") or "", height=60, key=f"cab_{ch['id']}")
                            speech = st.text_input("说话风格", value=ch.get("speech_style") or "", key=f"cs_{ch['id']}")
                            arc = st.text_input("成长弧线", value=ch.get("arc") or "", key=f"carc_{ch['id']}")
                            note = st.text_input("当前状态", value=ch.get("status_note") or "", key=f"cst_{ch['id']}")
                            secrets = st.text_area(
                                "作者真相（只有你知道；未到揭示章前正文不得写出）",
                                value=ch.get("secrets") or "",
                                height=70,
                                key=f"csec_{ch['id']}",
                                placeholder="例如：她的生父就是第一章被撞死的那个人",
                            )
                            reveal = st.number_input(
                                "计划揭示章（0 = 未定）",
                                0,
                                999,
                                int(ch.get("reveal_chapter") or 0),
                                key=f"crev_{ch['id']}",
                            )
                            if st.form_submit_button("保存角色", type="primary"):
                                repo.upsert_character(
                                    nid,
                                    {
                                        "id": ch["id"],
                                        "name": name,
                                        "role": role,
                                        "gender": gender,
                                        "age": age,
                                        "personality": personality,
                                        "motivation": motivation,
                                        "ability": ability,
                                        "speech_style": speech,
                                        "arc": arc,
                                        "status_note": note,
                                        "secrets": secrets,
                                        "reveal_chapter": int(reveal),
                                    },
                                )
                                st.rerun()
                        if st.button("删除这个角色", key=f"cdel_{ch['id']}"):
                            repo.delete_character(ch["id"])
                            st.rerun()

        with st.expander("＋ 新增角色"):
            with st.form("new_char"):
                g1, g2 = st.columns(2)
                nn = g1.text_input("姓名")
                rr = g2.selectbox("定位", ["主角", "女主", "男主", "反派", "配角"])
                pp = st.text_area("性格 / 动机 / 能力（一行一项）", height=90)
                if st.form_submit_button("添加", type="primary"):
                    if nn.strip():
                        repo.upsert_character(
                            nid, {"name": nn.strip(), "role": rr, "personality": pp.strip()}
                        )
                        st.rerun()
                    else:
                        st.warning("姓名不能为空")

    # ------------------------------------------------------------ 伏笔
    with tab_fs:
        last_written = max([c["num"] for c in repo.list_chapters(nid) if c["word_count"]], default=0)
        if not foreshadows:
            ui.empty("🧵", "还没有伏笔", "伏笔台账是长篇不崩的关键：埋了什么、该在哪章收、收了没有。")

        for f in foreshadows:
            overdue = f["status"] == "open" and f["payoff_chapter"] and f["payoff_chapter"] <= last_written
            kind = "paid" if f["status"] == "paid" else ("dropped" if f["status"] == "dropped" else ("warn" if overdue else "open"))
            badge = {"paid": ui.chip("已回收", "jade"), "dropped": ui.chip("已废弃", "mute"), "warn": ui.chip("已逾期", "seal"), "open": ui.chip("待回收", "amber")}[kind]
            cols = st.columns([5, 1.1, 1])
            cols[0].markdown(
                f'<div style="padding:.45rem 0"><b style="color:var(--ink)">{ui.esc(f["title"])}</b> {badge}'
                f'<div style="font-size:.8rem;color:var(--ink-3);margin-top:.15rem">'
                f'埋于第 {f["plant_chapter"] or "?"} 章 · 计划第 {f["payoff_chapter"] or "?"} 章回收'
                f'{" · " + ui.esc(f["detail"]) if f.get("detail") else ""}</div></div>',
                unsafe_allow_html=True,
            )
            if cols[1].button("标记回收", key=f"pay_{f['id']}", width="stretch", disabled=f["status"] == "paid"):
                repo.upsert_foreshadow(nid, {"id": f["id"], "status": "paid", "resolution": "手动标记回收"})
                st.rerun()
            if cols[2].button("删除", key=f"fdel_{f['id']}", width="stretch"):
                repo.delete_foreshadow(f["id"])
                st.rerun()

        with st.expander("＋ 新增伏笔"):
            with st.form("new_fs"):
                h1, h2, h3 = st.columns([2, 1, 1])
                ft = h1.text_input("伏笔名称")
                fp = h2.number_input("埋设章", 0, 2000, last_written or 1)
                fpay = h3.number_input("计划回收章", 0, 2000, (last_written or 1) + 5)
                fd = st.text_area("说明（读者应该记住什么）", height=80)
                if st.form_submit_button("添加", type="primary"):
                    if ft.strip():
                        repo.upsert_foreshadow(
                            nid,
                            {
                                "title": ft.strip(),
                                "detail": fd.strip(),
                                "plant_chapter": int(fp),
                                "payoff_chapter": int(fpay),
                                "status": "open",
                            },
                        )
                        st.rerun()
                    else:
                        st.warning("名称不能为空")

    # ------------------------------------------------------------ 前情提要
    with tab_summary:
        st.caption("定稿时自动累积、过长自动压缩。AI 写新章节时主要靠它记住全书脉络。")
        rolling = st.text_area(
            "滚动摘要",
            value=state.get("rolling_summary") or "",
            height=300,
            label_visibility="collapsed",
            key="rolling_edit",
        )
        c1, c2 = st.columns([1, 4])
        if c1.button("保存", type="primary", width="stretch"):
            repo.update_state(nid, rolling_summary=rolling)
            st.success("已保存")
        c2.caption(f"当前 {len(rolling)} 字，建议控制在 1600 字以内。")

        ui.spacer(10)
        ui.section("各章摘要")
        chapters = repo.list_chapters(nid)
        shown = [c for c in chapters if c.get("summary")]
        if not shown:
            st.caption("还没有章节摘要，定稿之后会自动生成。")
        for c in shown:
            st.markdown(
                f'<div class="zin-card" style="margin-bottom:.5rem">'
                f'<div class="zin-card-title">第 {c["num"]} 章 · {ui.esc(c["title"]) or "未命名"}</div>'
                f'<div class="zin-card-body">{ui.esc(c["summary"])}</div></div>',
                unsafe_allow_html=True,
            )
