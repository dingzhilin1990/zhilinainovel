"""智林书坊 —— AI 小说创作工作台（Streamlit 入口）。

这一层只做三件事：**搭外壳、管导航、分发页面**。
所有业务逻辑在 `src/core`，界面细节在 `src/ui`，入口文件保持薄。

导航用按钮而不是 `st.tabs`：一是标签页横向铺 6 个太挤，二是写作时
"我在哪一页"需要比标签页更明确的空间感。
"""

from __future__ import annotations

import streamlit as st

from src import config

st.set_page_config(
    page_title=f"{config.BRAND_NAME} · AI 小说工作台",
    page_icon="🖋",
    layout="wide",
    initial_sidebar_state="expanded",
)

from src.core import genres, llm  # noqa: E402
from src.database import repo  # noqa: E402
from src.ui import components as ui  # noqa: E402
from src.ui.pages import (
    bible,
    continuation,
    dashboard,
    genes,
    mumu_view,
    outline,
    ranking,
    review,
    sentences,
    studio,
    tasks,
    toolbox,
    write,
)
from src.ui.theme import inject  # noqa: E402

NAV = [
    ("desk", "🏠", "工作台"),
    ("write", "✍️", "写作台"),
    ("outline", "🧭", "大纲"),
    ("bible", "📋", "设定"),
    ("mumu", "🧩", "故事资产"),
    ("review", "🔍", "审校"),
    ("genes", "🧬", "基因库"),
    ("sentences", "💬", "金句库"),
    ("toolbox", "🧰", "工具箱"),
    ("ranking", "📈", "榜单"),
    ("cont", "🔁", "烂尾续写"),
    ("tasks", "⏱", "定时任务"),
    ("io", "📦", "拆书 · 导入导出"),
]

PAGES = {
    "desk": dashboard.render,
    "write": write.render,
    "outline": outline.render,
    "bible": bible.render,
    "mumu": mumu_view.render,
    "review": review.render,
    "genes": genes.render,
    "sentences": sentences.render,
    "toolbox": toolbox.render,
    "ranking": ranking.render,
    "cont": continuation.render,
    "tasks": tasks.render,
    "io": studio.render,
}


def _sidebar(novels: list) -> None:
    with st.sidebar:
        ui.brand()
        st.markdown("")

        if llm.is_configured():
            st.markdown(
                f'<div style="font-size:.72rem;color:#7FE3C8;background:var(--jade-soft);'
                f'border:1px solid rgba(72,201,169,.32);border-radius:999px;padding:.28rem .6rem;'
                f'display:inline-block">● 模型就绪 · {config.MODEL}</div>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div style="font-size:.72rem;color:#FF9CC3;background:var(--pink-soft);'
                'border:1px solid rgba(232,85,143,.34);border-radius:999px;padding:.28rem .6rem;'
                'display:inline-block">● 未配置 API Key</div>',
                unsafe_allow_html=True,
            )

        st.markdown('<div class="zin-navlabel">当前项目</div>', unsafe_allow_html=True)
        if novels:
            ids = [n["id"] for n in novels]
            current = st.session_state.get("novel_id")
            index = ids.index(current) if current in ids else 0
            picked = st.selectbox(
                "项目",
                ids,
                index=index,
                format_func=lambda i: next((n["title"] or "未命名" for n in novels if n["id"] == i), str(i)),
                label_visibility="collapsed",
            )
            st.session_state.novel_id = picked
        else:
            st.caption("还没有项目")

        st.markdown('<div class="zin-navlabel">功能</div>', unsafe_allow_html=True)
        active = st.session_state.get("nav", "desk")
        for key, icon, label in NAV:
            if st.button(
                f"{icon}　{label}",
                key=f"nav_{key}",
                type="primary" if key == active else "secondary",
                width="stretch",
            ):
                st.session_state.nav = key
                st.rerun()

        st.markdown('<div class="zin-navlabel">新项目</div>', unsafe_allow_html=True)
        if st.button("＋ 新建小说", key="new_novel_btn", width="stretch"):
            st.session_state["show_new"] = not st.session_state.get("show_new", False)
            st.rerun()

        st.markdown(
            f'<div class="zin-foot">v{config.APP_VERSION}　·　本地优先<br/>数据存于 NAS</div>',
            unsafe_allow_html=True,
        )


def _create_form(compact: bool = False) -> None:
    """新建项目表单。首次进入（compact=False）时铺满主区，否则嵌在页面里。"""
    with st.form("create_novel"):
        title = st.text_input("书名", placeholder="例如：我在县城当 AI 总监")
        c1, c2 = st.columns(2)
        genre = c1.selectbox("题材", list(genres.GENRE_GENES))
        length = c2.selectbox("篇幅", list(genres.LENGTH_RULES), index=1)
        theme = st.text_input("一句话卖点", placeholder="例如：体制内小职员靠 AI 逆袭")
        auto = st.checkbox("创建后立即让 AI 生成世界观、角色和章节细纲", value=not compact)
        if st.form_submit_button("创建项目", type="primary", width="stretch"):
            created = repo.create_novel(
                title=title.strip() or "未命名小说",
                genre=genre,
                theme=theme,
                length=length,
                target_chapters=genres.default_chapters(length),
                words_per_chapter=genres.default_words(length),
            )
            st.session_state.novel_id = created["id"]
            st.session_state["show_new"] = False
            if auto:
                with st.spinner("正在生成世界观与章节规划，约 1 分钟…"):
                    from src.core import pipeline

                    try:
                        pipeline.bootstrap(created["id"])
                    except Exception as exc:  # noqa: BLE001
                        ui.err(exc)
            st.rerun()


def main() -> None:
    inject()

    novels = repo.list_novels()
    _sidebar(novels)

    if not novels:
        ui.page_header(
            title="开始你的第一本书",
            eyebrow="WELCOME",
            subtitle="先定题材与卖点，AI 会把世界观、角色、伏笔和首批章节细纲一次搭好。",
        )
        left, right = st.columns([1.4, 1], gap="large")
        with left:
            _create_form(compact=False)
        with right:
            ui.card(
                "它能做什么",
                "· 按章规划细纲，写作时自动注入世界观、角色卡、未回收伏笔和前情<br/>"
                "· 流式出稿，边生成边看，写完自动落库<br/>"
                "· 定稿时自动提取摘要、角色变化与伏笔回收，下一章不会失忆<br/>"
                "· 每章覆盖前留快照，写废了能一键回滚<br/>"
                "· 导出 TXT / Markdown / EPUB，可直接进微信读书",
            )
            ui.spacer(10)
            ui.card(
                "建议",
                "第一次用先选「短篇」，10 章左右。跑通一整轮（设定 → 细纲 → 正文 → 定稿 → 导出）"
                "再开长篇，能少走很多弯路。",
            )
        return

    if st.session_state.get("show_new"):
        ui.page_header(title="新建小说", eyebrow="NEW PROJECT", subtitle="创建后可以随时切换回原有项目。")
        _create_form(compact=True)
        return

    novel_id = st.session_state.get("novel_id")
    novel = repo.get_novel(novel_id) if novel_id else None
    if not novel:
        st.session_state.pop("novel_id", None)
        st.rerun()

    nav = st.session_state.get("nav", "desk")
    render = PAGES.get(nav, dashboard.render)
    render(novel)


main()
