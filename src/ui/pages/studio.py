"""拆书 / 导入 / 导出 —— 跟"手上已有文本"打交道的地方。"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.core import export as exporter
from src.core import genres, pipeline
from src.crawler import importer
from src.database import repo
from src.ui import components as ui


def render(novel: dict) -> None:
    nid = novel["id"]
    chapters = repo.list_chapters(nid)
    written = [c for c in chapters if c["word_count"]]

    ui.page_header(
        title="拆书 · 导入 · 导出",
        eyebrow="STUDIO",
        subtitle="把别人的结构拆出来学，把自己的稿子导进来，把成品导出去。",
        stats=[("可导出", f"{len(written)} 章")],
    )

    tab_split, tab_gene, tab_import, tab_export = st.tabs(
        ["拆结构", "拆基因", "导入稿子", "导出成书"]
    )

    # ------------------------------------------------------------ 拆书
    with tab_split:
        st.caption("粘贴一段别人的正文（自己写的或已获授权的文本），反推出它的设定、角色与章节结构。")
        text = st.text_area("正文", height=220, placeholder="粘贴 1000 字以上效果更好…", key="decompose_text")
        c1, c2 = st.columns(2)
        make_novel = c1.checkbox("顺便建成一个新项目", value=True)
        new_title = c2.text_input("新项目书名", placeholder="留空自动命名")

        if st.button("开始拆解", type="primary"):
            if len(text.strip()) < 200:
                st.warning("文本太短，至少 200 字。")
            else:
                with st.spinner("拆解中…"):
                    try:
                        data = pipeline.decompose(text)
                        st.session_state["decompose_result"] = data
                        if make_novel:
                            created = repo.create_novel(
                                title=new_title.strip() or f"拆书·{data.get('genre') or '未命名'}",
                                genre=data.get("genre") or genres.DEFAULT_GENRE,
                                synopsis=data.get("synopsis") or "",
                                worldview=data.get("worldview") or "",
                                style=data.get("style") or "",
                            )
                            pipeline.import_decomposed(created["id"], data)
                            st.success(f"已创建项目「{created['title']}」，可在左侧切换过去。")
                    except Exception as exc:  # noqa: BLE001
                        ui.err(exc)

        result = st.session_state.get("decompose_result")
        if result:
            ui.stat_strip(
                [
                    ("题材", result.get("genre") or "未知", ""),
                    ("角色", f"{len(result.get('characters') or [])}", "个"),
                    ("章节", f"{len(result.get('chapters') or [])}", "段"),
                ]
            )
            if result.get("synopsis"):
                ui.card("简介", ui.esc(result["synopsis"]))
            if result.get("style"):
                ui.card("文风", ui.esc(result["style"]))
            with st.expander("世界观"):
                st.write(result.get("worldview") or "（未提取）")
            if result.get("characters"):
                with st.expander("角色", expanded=True):
                    st.dataframe(pd.DataFrame(result["characters"]), width="stretch", hide_index=True)
            if result.get("chapters"):
                with st.expander("章节切分", expanded=True):
                    st.dataframe(pd.DataFrame(result["chapters"]), width="stretch", hide_index=True)

    # ------------------------------------------------------------ 拆基因
    with tab_gene:
        st.caption(
            "拆结构与拆基因是两件事：结构给的是「这本书怎么排章」，基因给的是「它为什么好看」。"
            "分析结果会自动进基因库和金句库，不用再复制粘贴。"
        )
        gene_text = st.text_area("正文", height=200, placeholder="粘贴 3000 字以上，情绪曲线才有意义…", key="gene_text")
        g1, g2 = st.columns([1, 2])
        genre_list = list(genres.GENRE_GENES)
        gene_genre = g1.selectbox("题材（可留空让模型判断）", ["自动判断"] + genre_list, key="gene_genre")
        g2.caption("分析约 20-40 秒。会产出：题材判断、人设、爽点、情绪曲线、金句。")

        if st.button("分析并入库", type="primary", key="gene_run"):
            if len(gene_text.strip()) < 500:
                st.warning("文本太短，至少 500 字。")
            else:
                with st.spinner("拆解中…"):
                    try:
                        report = pipeline.analyze(
                            gene_text, None if gene_genre == "自动判断" else gene_genre
                        )
                        st.session_state["gene_report"] = report
                        saved = repo.save_analysis_genes(report, novel_id=None, source="拆书")
                        st.session_state["gene_saved"] = saved
                        if saved.get("genes") or saved.get("sentences"):
                            st.toast(f"已入库：{saved['genes']} 条基因、{saved['sentences']} 条金句")
                    except Exception as exc:  # noqa: BLE001
                        ui.err(exc)

        report = st.session_state.get("gene_report")
        if report:
            persona = report.get("personality") or {}
            ui.stat_strip(
                [
                    ("题材", report.get("genre") or "未判断", ""),
                    ("爽点", f"{len(report.get('excitement') or [])}", "类"),
                    ("金句", f"{len(report.get('golden_sentences') or [])}", "条"),
                ]
            )
            if report.get("genre_reason"):
                st.caption(report["genre_reason"])

            points = report.get("emotion_points") or []
            if len(points) >= 2:
                ui.section("情绪曲线", "横轴是全文进度，纵轴是张力")
                ui.emotion_curve(points)
            elif report.get("emotion_curve"):
                curve = report["emotion_curve"] or {}
                ui.section("情绪节奏", "模型没给采样点，这里是文字描述")
                st.markdown(
                    f"**开篇**　{ui.esc(curve.get('opening'))}<br/>"
                    f"**中段**　{ui.esc(curve.get('middle'))}<br/>"
                    f"**高潮**　{ui.esc(curve.get('climax'))}",
                    unsafe_allow_html=True,
                )

            if persona:
                ui.card(
                    "人设基因",
                    f"性格：{ui.esc(persona.get('traits'))}<br/>"
                    f"成长线：{ui.esc(persona.get('growth'))}<br/>"
                    f"金手指：{ui.esc(persona.get('cheat'))}",
                )
            if report.get("excitement"):
                with st.expander("爽点拆解", expanded=True):
                    st.dataframe(report["excitement"], width="stretch", hide_index=True)
            if report.get("golden_sentences"):
                with st.expander("金句", expanded=True):
                    for sentence in report["golden_sentences"]:
                        st.markdown(f"> {ui.esc(sentence)}", unsafe_allow_html=False)
            if report.get("techniques"):
                with st.expander("可复用套路"):
                    for i, item in enumerate(report["techniques"], 1):
                        st.markdown(f"{i}. {ui.esc(item)}")

            saved = st.session_state.get("gene_saved") or {}
            if saved:
                st.info(
                    f"已写入基因库：{saved.get('genes', 0)} 条基因 / {saved.get('sentences', 0)} 条金句。"
                    "去左侧「基因库」「金句库」可以套用。"
                )

    # ------------------------------------------------------------ 导入
    with tab_import:
        st.caption("导入已有的稿子，按章节标题自动切分。不做任何站点抓取。")
        uploaded = st.file_uploader("上传 TXT", type=["txt"])
        raw = ""
        if uploaded is not None:
            for enc in ("utf-8", "gbk", "gb18030"):
                try:
                    raw = uploaded.read().decode(enc)
                    break
                except UnicodeDecodeError:
                    uploaded.seek(0)
            if not raw:
                st.warning("无法识别文件编码，请另存为 UTF-8 后重试。")
        manual = st.text_area("或者直接粘贴", height=180, key="import_paste")
        content = manual or raw

        if content:
            preview = importer.preview(content)
            st.write(f"识别到 **{preview['count']}** 章，共 {ui.fmt_words_long(preview['words'])}")
            st.dataframe(pd.DataFrame(preview["chapters"]), width="stretch", hide_index=True, height=220)
            overwrite = st.checkbox("覆盖已有同号章节", value=False)
            if st.button("导入到当前项目", type="primary"):
                try:
                    res = importer.import_txt(nid, content, overwrite=overwrite)
                    st.success(f"导入 {res['imported']} 章，跳过 {res['skipped']} 章")
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    ui.err(exc)

    # ------------------------------------------------------------ 导出
    with tab_export:
        if not written:
            ui.empty("📤", "还没有正文", "写几章之后再回来导出。")
        else:
            total = sum(c["word_count"] for c in written)
            ui.stat_strip(
                [
                    ("章节", f"{len(written)}", "章"),
                    ("字数", ui.fmt_words(total), "字"),
                    ("格式", "3", "TXT / MD / EPUB"),
                ]
            )
            c1, c2, c3 = st.columns(3)
            safe_title = "".join(ch for ch in (novel["title"] or "未命名") if ch not in '\\/:*?"<>|')
            c1.download_button(
                "下载 TXT",
                exporter.to_txt(nid),
                file_name=f"{safe_title}.txt",
                mime="text/plain",
                width="stretch",
            )
            c2.download_button(
                "下载 Markdown",
                exporter.to_markdown(nid),
                file_name=f"{safe_title}.md",
                mime="text/markdown",
                width="stretch",
            )
            if c3.button("生成 EPUB", width="stretch"):
                try:
                    st.session_state[f"epub_{nid}"] = exporter.to_epub(nid)
                except Exception as exc:  # noqa: BLE001
                    ui.err(exc)
            if st.session_state.get(f"epub_{nid}"):
                st.download_button(
                    "下载 EPUB（可直接进微信读书）",
                    st.session_state[f"epub_{nid}"],
                    file_name=f"{safe_title}.epub",
                    mime="application/epub+zip",
                    type="primary",
                )

            ui.spacer(16)
            with st.expander("危险操作：删除整个项目"):
                st.caption("会连同章节、角色、伏笔、版本历史一起删除，无法恢复。")
                confirm = st.text_input('输入项目名确认：' + (novel["title"] or ""), key="del_novel_confirm")
                if st.button("删除项目", disabled=confirm != (novel["title"] or "")):
                    repo.delete_novel(nid)
                    st.session_state.pop("novel_id", None)
                    st.rerun()
