"""工作台 —— 打开就能知道"这本书现在什么情况、下一步该干什么"。"""

from __future__ import annotations

import streamlit as st

from src.database import repo
from src.ui import components as ui


def _pct(stats: dict, novel: dict) -> int:
    target = int(novel.get("target_chapters") or 0) * int(novel.get("words_per_chapter") or 0)
    if target <= 0:
        return 0
    return int(min(100, round(stats.get("total_words", 0) / target * 100)))


def render(novel: dict) -> None:
    nid = novel["id"]
    ov = repo.novel_overview(nid)
    stats = ov["stats"]
    target_words = int(novel.get("target_chapters") or 0) * int(novel.get("words_per_chapter") or 0)

    ui.page_header(
        title=novel["title"] or "未命名小说",
        eyebrow="工作台 · WORKBENCH",
        subtitle=f"{novel.get('genre') or '—'} · {novel.get('length') or '—'} · "
        f"计划 {novel.get('target_chapters') or 0} 章 × {novel.get('words_per_chapter') or 0} 字",
        stats=[("已写章节", f"{stats['written_chapters']}"), ("累计字数", ui.fmt_words(stats["total_words"]))],
        pct=_pct(stats, novel),
    )

    weekly = sum(ov["daily_words"].values())
    ui.stat_strip(
        [
            ("总字数", f"{ui.fmt_words(stats['total_words'])}", f"目标 {ui.fmt_words(target_words)} 字"),
            ("已定稿", f"{stats['final_chapters']}", f"待定稿 {len(ov['drafts'])} 章"),
            ("未回收伏笔", f"{len(ov['due_foreshadows']) + len(ov['upcoming_foreshadows'])}", "含临近到期"),
            ("近七日产出", f"{ui.fmt_words(weekly)}", "模型生成字数"),
        ]
    )

    left, right = st.columns([1.6, 1], gap="large")

    with left:
        ui.section("写作进度", f"已写到第 {ov['last_written'] or 0} 章")
        done = stats["written_chapters"]
        total = max(1, int(novel.get("target_chapters") or 1))
        st.progress(min(1.0, done / total), text=f"{done} / {total} 章 · {ui.fmt_words(stats['total_words'])} 字")

        series = ov["word_series"]
        if series:
            ui.word_bars(series)
            st.caption(f"每章字数 · 目标 {int(novel.get('words_per_chapter') or 0)} 字")
        else:
            ui.spacer(6)
            ui.empty("✒️", "还没有正文", "点右侧「开始写第一章」，或者先去大纲生成细纲。")

        ui.spacer(10)
        ui.section("最近编辑")
        if ov["recent"]:
            for item in ov["recent"]:
                with st.container(border=True):
                    c1, c2 = st.columns([5, 1])
                    c1.markdown(
                        f"{ui.dot(item['status'])}**第 {item['num']} 章 · {ui.esc(item['title']) or '未命名'}**"
                        f"　{ui.status_chip(item['status'])}",
                        unsafe_allow_html=True,
                    )
                    c1.caption(f"{ui.fmt_words_long(item['words'])}　最近修改 {str(item['updated_at'] or '')[:16].replace('T', ' ')}")
                    if c2.button("打开", key=f"open_{item['num']}", width="stretch"):
                        st.session_state[f"write_num_{nid}"] = item["num"]
                        st.session_state.nav = "write"
                        st.rerun()
        else:
            st.caption("暂无正文。")

        ui.spacer(10)
        with st.expander("全书检索"):
            kw = st.text_input("查找关键词", placeholder="人名、地点、道具……", key=f"search_{nid}", label_visibility="collapsed")
            if kw.strip():
                hits = repo.search_chapters(nid, kw.strip(), limit=20)
                if not hits:
                    st.caption("没有找到。")
                for hit in hits:
                    c1, c2 = st.columns([5, 1])
                    c1.markdown(
                        f"**第 {hit['num']} 章 · {ui.esc(hit['title']) or '未命名'}**"
                        f"　<small style='color:var(--ink-3)'>命中 {hit['count']} 处</small><br/>"
                        f"<small style='color:var(--ink-2)'>{ui.esc(hit['snippet'])}</small>",
                        unsafe_allow_html=True,
                    )
                    if c2.button("打开", key=f"sh_{hit['num']}", width="stretch"):
                        st.session_state[f"write_num_{nid}"] = hit["num"]
                        st.session_state.nav = "write"
                        st.rerun()

    with right:
        ui.section("待办")
        pending = False

        if ov["due_foreshadows"]:
            pending = True
            titles = "、".join(f["title"] for f in ov["due_foreshadows"][:3])
            ui.todo(f"{len(ov['due_foreshadows'])} 条伏笔已到期", f"{titles} —— 计划回收章已过，建议尽快安排", "warn")

        if ov["drafts"]:
            pending = True
            nums = "、".join(str(d["num"]) for d in ov["drafts"][:6])
            ui.todo(f"{len(ov['drafts'])} 章待定稿", f"第 {nums} 章还是草稿，定稿后才会进入前情记忆", "info")

        if ov["no_beat"]:
            pending = True
            nums = "、".join(str(n) for n in ov["no_beat"][:6])
            ui.todo(f"{len(ov['no_beat'])} 章缺细纲", f"第 {nums} 章…… 没有细纲，AI 只能自由发挥", "info")

        if not pending:
            ui.todo("没有待办", "进度健康，可以放心往下写", "ok")

        ui.spacer(12)
        ui.section("下一步")
        nxt = ov["next_num"]
        if st.button(f"开始写第 {nxt} 章", type="primary", width="stretch"):
            st.session_state[f"write_num_{nid}"] = nxt
            st.session_state.nav = "write"
            st.rerun()
        if ov["no_beat"] and st.button("先去补细纲", width="stretch"):
            st.session_state.nav = "outline"
            st.rerun()

        ui.spacer(12)
        ui.section("模型用量")
        usage = repo.usage_stats(nid)
        st.caption(
            f"本项目共调用 {usage['calls']} 次 · 产出 {ui.fmt_words_long(usage['output_chars'])} · "
            f"累计耗时 {int(usage['elapsed'])} 秒"
        )

        if ov["upcoming_foreshadows"]:
            ui.spacer(8)
            ui.section("临近到期")
            for f in ov["upcoming_foreshadows"][:4]:
                st.caption(f"· {f['title']} —— 第 {f['payoff_chapter']} 章回收")
