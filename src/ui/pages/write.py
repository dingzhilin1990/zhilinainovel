"""写作台 —— 三栏：章节目录 / 正文纸面 / 现场资料。

设计取舍：
- 目录不用下拉框而用可翻页的列表，是因为写作者需要"看见全局"；
- 正文用衬线字体的编辑区，接近纸书阅读手感；
- 右栏只放"写这一章当下要用到的东西"（细纲、到期伏笔、上下文预算、历史版本），
  不把设定全书塞进来。
"""

from __future__ import annotations

import streamlit as st

from src.core import context as ctx_mod
from src.core import deslop, guard, pipeline
from src.database import repo
from src.ui import components as ui
from src.ui.theme import CSS  # noqa: F401  (确保样式模块被加载)

PAGE_SIZE = 9
MODE_LABEL = {"write": "生成", "continue": "续写", "rewrite": "重写"}
MAT_ICON = {"bridge": "🧩", "twist": "🌀", "dialogue": "💬", "detail": "🔍"}


def _consume_material_pick(nid: int, cur: int) -> None:
    """把「用这条」的选择写进本章额外要求。

    不能在右栏直接改 `instr_*` 的 session_state —— 那个 text_area 在本轮已经
    实例化过了，Streamlit 会报 cannot be modified after instantiation。
    所以点按钮时只挂一个待办，下一轮在这里（widget 创建之前）消费掉。
    """
    pend = st.session_state.pop("mat_pending", None)
    if not pend or pend.get("num") != cur:
        return
    key = f"instr_{nid}_{cur}"
    old = (st.session_state.get(key) or "").strip()
    text = (pend.get("text") or "").strip()
    if not text:
        return
    line = f"- 用这个素材：{text}"
    st.session_state[key] = (old + "\n" + line).strip() if old else line
    st.toast("已加入「本章额外要求」")


def _materials_panel(nid: int, cur: int) -> None:
    """右栏素材抽屉：挑一条直接进提示词，不整章重写。"""
    st.markdown('<div class="zin-navlabel">本章素材</div>', unsafe_allow_html=True)
    rows = repo.list_materials(nid, cur, limit=60)
    adopted = [r for r in rows if r.get("adopted")]
    pending = [r for r in rows if not r.get("adopted")]

    c1, c2 = st.columns([1.5, 1])
    if c1.button("找 12 条素材", key=f"mat_gen_{nid}_{cur}", width="stretch"):
        with st.spinner("按细纲找素材…"):
            try:
                res = pipeline.recommend_materials(nid, cur, count=12)
                st.toast(f"找到 {res['count']} 条，挑用得上的")
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                ui.err(exc)
    c2.markdown(
        f'<div style="text-align:right;padding-top:.45rem;font-size:.72rem;color:var(--ink-3)">'
        f"已用 {len(adopted)}</div>",
        unsafe_allow_html=True,
    )

    if not pending and not adopted:
        st.caption("还没有素材。点上面按钮，按本章细纲出桥段/反转/对话/细节各几条。")
        return

    for item in pending[:8]:
        icon = MAT_ICON.get(item.get("kind"), "🧩")
        label = repo.MATERIAL_KINDS.get(item.get("kind"), "素材")
        where = f" · 建议位置：{item['hint']}" if item.get("hint") else ""
        st.markdown(
            f'<div class="zin-card" style="min-height:0;padding:.6rem .7rem">'
            f'<div style="font-size:.68rem;color:var(--ink-3)">{icon} {ui.esc(label)}{ui.esc(where)}</div>'
            f'<div style="font-size:.85rem;line-height:1.6;color:var(--ink-2);margin-top:.2rem">'
            f"{ui.esc(item['text'])}</div></div>",
            unsafe_allow_html=True,
        )
        b1, b2 = st.columns([1.3, 1])
        if b1.button("用这条", key=f"mat_use_{item['id']}", width="stretch"):
            repo.adopt_material(item["id"])
            st.session_state["mat_pending"] = {"num": cur, "text": item["text"]}
            st.rerun()
        if b2.button("弃用", key=f"mat_drop_{item['id']}", width="stretch"):
            repo.delete_material(item["id"])
            st.rerun()

    if len(pending) > 8:
        st.caption(f"另有 {len(pending) - 8} 条未显示，去「基因库 → 素材」看全部。")
    if adopted:
        with st.expander(f"已采用的素材 · {len(adopted)} 条"):
            for item in adopted:
                st.markdown(
                    f'<div style="font-size:.8rem;line-height:1.65;color:var(--ink-2);margin-bottom:.35rem">'
                    f'{ui.chip(repo.MATERIAL_KINDS.get(item.get("kind"), "素材"), "jade")} '
                    f"{ui.esc(item['text'])}</div>",
                    unsafe_allow_html=True,
                )


def _current_num(nid: int, chapters: list) -> int:
    key = f"write_num_{nid}"
    nums = [c["num"] for c in chapters]
    if st.session_state.get(key) not in nums:
        st.session_state[key] = next((c["num"] for c in chapters if not c["word_count"]), nums[-1])
    return st.session_state[key]


def render(novel: dict) -> None:
    nid = novel["id"]
    chapters = repo.list_chapters(nid)
    if not chapters:
        ui.empty("🧭", "还没有章节", "先去「大纲」生成章节细纲，写作台才有东西可写。")
        if st.button("去生成大纲", type="primary"):
            st.session_state.nav = "outline"
            st.rerun()
        return

    cur = _current_num(nid, chapters)
    _consume_material_pick(nid, cur)
    chapter = repo.get_chapter(nid, cur)
    nums = [c["num"] for c in chapters]
    idx = nums.index(cur)

    left, mid, right = st.columns([1.05, 3.05, 1.35], gap="medium")

    # ------------------------------------------------------------ 左：目录
    with left:
        st.markdown('<div class="zin-navlabel">章节目录</div>', unsafe_allow_html=True)

        page = idx // PAGE_SIZE
        start = page * PAGE_SIZE
        window = chapters[start : start + PAGE_SIZE]

        with ui.container(key="chapter_list"):
            for ch in window:
                label = f"{ch['num']:02d}　{ch['title'] or '未命名'}"
                active = ch["num"] == cur
                if st.button(
                    label,
                    key=f"jump_{ch['num']}",
                    type="primary" if active else "secondary",
                    width="stretch",
                    help=f"{ui.STATUS_LABEL.get(ch['status'], ch['status'])} · {ui.fmt_words_long(ch['word_count'])}",
                ):
                    st.session_state[f"write_num_{nid}"] = ch["num"]
                    st.rerun()

            p1, p2 = st.columns(2)
            if p1.button("↑ 前页", key="page_prev", disabled=page == 0, width="stretch"):
                st.session_state[f"write_num_{nid}"] = chapters[max(0, start - 1)]["num"]
                st.rerun()
            if p2.button("后页 ↓", key="page_next", disabled=start + PAGE_SIZE >= len(chapters), width="stretch"):
                st.session_state[f"write_num_{nid}"] = chapters[min(len(chapters) - 1, start + PAGE_SIZE)]["num"]
                st.rerun()

        st.caption(f"共 {len(chapters)} 章 · 第 {start + 1}–{start + len(window)} 章")
        if st.button("＋ 新增一章", width="stretch"):
            new_num = nums[-1] + 1
            repo.upsert_chapter(nid, new_num, title="", status="planned")
            st.session_state[f"write_num_{nid}"] = new_num
            st.rerun()

    # ------------------------------------------------------------ 中：正文
    with mid:
        c1, c2, c3 = st.columns([3.4, 1, 1])
        c1.markdown(
            f"### 第 {cur} 章 · {ui.esc(chapter.get('title')) or '未命名'}",
            unsafe_allow_html=True,
        )
        c1.markdown(
            f"{ui.status_chip(chapter.get('status'))}　"
            f"{ui.chip(ui.fmt_words_long(chapter.get('word_count')), 'mute')}",
            unsafe_allow_html=True,
        )
        if c2.button("改标题", width="stretch", key="rename_ch"):
            st.session_state["renaming"] = not st.session_state.get("renaming", False)
        do_check = c3.button("体检", width="stretch", key="check_ch",
                             help="扫 AI 味、半截断章、大纲词泄露、角色真相提前泄露")

        if st.session_state.get("renaming"):
            with st.form("rename_form", clear_on_submit=False):
                new_title = st.text_input("章节标题", value=chapter.get("title") or "")
                if st.form_submit_button("保存标题", type="primary"):
                    repo.upsert_chapter(nid, cur, title=new_title.strip())
                    st.session_state["renaming"] = False
                    st.rerun()

        if chapter.get("beat"):
            hook_html = ""
            if chapter.get("hook"):
                hook_html = (
                    '<div class="zin-card-title" style="margin-top:.6rem">结尾钩子</div>'
                    f'<div class="zin-card-body">{ui.esc(chapter.get("hook"))}</div>'
                )
            st.markdown(
                f'<div class="zin-card"><div class="zin-card-title">本章要写</div>'
                f'<div class="zin-card-body">{ui.esc(chapter["beat"])}</div>'
                f"{hook_html}</div>",
                unsafe_allow_html=True,
            )
        else:
            st.caption("这一章还没有细纲，AI 会按前文自然推进。")

        pre = guard.preflight(nid, cur)
        warn_n = len([i for i in pre["issues"] if i["level"] in ("error", "warn")])
        head = f"写前检查 · {warn_n} 项待处理" if warn_n else "写前检查 · 可以动笔"
        with st.expander(head, expanded=warn_n > 0):
            if not pre["issues"]:
                st.caption("细纲、上一章定稿、伏笔到期都没有问题。")
            for item in pre["issues"]:
                mark = {"error": "⛔", "warn": "⚠️", "info": "💡"}.get(item["level"], "·")
                line = f"**{mark} {item['title']}**　{item['detail']}"
                if item.get("fix"):
                    line += f"　`{item['fix']}`"
                st.markdown(line)

        instruction = st.text_area(
            "本章额外要求",
            placeholder="例如：这场戏要有雨；让配角先出手；把打脸留到章末",
            height=68,
            key=f"instr_{nid}_{cur}",
            label_visibility="collapsed",
        )

        b1, b2, b3, b4 = st.columns([1.25, 1, 1, 1])
        do_write = b1.button("生成本章", type="primary", width="stretch")
        do_continue = b2.button("续写 1200 字", width="stretch")
        do_rewrite = b3.button("按意见重写", width="stretch")
        do_final = b4.button("定稿归档", width="stretch")

        feedback = ""
        if do_rewrite:
            feedback = st.text_input(
                "重写意见", value="加强冲突与爽点，减少解释性旁白", key=f"fb_{nid}_{cur}"
            )

        if do_write or do_continue or do_rewrite:
            mode = "rewrite" if do_rewrite else ("continue" if do_continue else "write")
            holder = st.empty()
            buf: list = []
            try:
                with st.status(f"正在{ MODE_LABEL[mode] }…", expanded=True) as status:
                    gen = pipeline.write_chapter(
                        nid, cur, instruction=instruction, stream=True, mode=mode, feedback=feedback
                    )
                    for i, piece in enumerate(gen):
                        buf.append(piece)
                        if i % 6 == 0:
                            holder.markdown(
                                f'<div class="zin-paper">{ui.esc("".join(buf))}</div>',
                                unsafe_allow_html=True,
                            )
                    holder.markdown(
                        f'<div class="zin-paper">{ui.esc("".join(buf))}</div>', unsafe_allow_html=True
                    )
                    status.update(label=f"{MODE_LABEL[mode]}完成 · {len(''.join(buf))} 字", state="complete")
                st.session_state.pop(f"manuscript_{nid}_{cur}", None)
                st.rerun()
            except Exception as exc:  # noqa: BLE001
                if buf:
                    st.warning("生成中断，已生成的部分没有保存")
                ui.err(exc)

        if do_check:
            st.session_state[f"check_{nid}_{cur}"] = guard.postcheck(
                nid, cur, content=st.session_state.get(f"manuscript_{nid}_{cur}", chapter.get("content") or "")
            )

        _report = st.session_state.get(f"check_{nid}_{cur}")
        if _report and _report.get("num") == cur:
            _d = _report.get("deslop") or {}
            st.markdown(
                f'<div class="zin-card"><div class="zin-card-title">本章体检　'
                f'AI 味 {_d.get("score", 100)} 分 · {ui.esc(_d.get("verdict") or "")}</div>'
                f'<div class="zin-card-body">{_report["words"]} / {_report["target"]} 字</div></div>',
                unsafe_allow_html=True,
            )
            if not _report.get("issues"):
                st.success("没有发现明显问题。")
            for item in _report.get("issues", []):
                mark = {"error": "⛔", "warn": "⚠️", "info": "💡"}.get(item["level"], "·")
                st.markdown(f"**{mark} {item['title']}**　{item['detail']}")
            for hit in (_d.get("hits") or [])[:8]:
                st.caption(f"第 {hit['line']} 行｜{hit['label']}｜{hit['text']}")

        if do_final:
            with st.spinner("正在提取摘要、角色变化与伏笔…"):
                try:
                    res = pipeline.finalize_chapter(nid, cur)
                    st.success("已定稿并写入前情记忆")
                    st.markdown(f"**摘要**：{res['summary']}")
                    if res["character_updates"]:
                        st.caption(
                            "角色状态：" + "；".join(f"{u['name']}→{u.get('status_note', '')}" for u in res["character_updates"])
                        )
                    if res["new_foreshadows"]:
                        st.caption("新埋伏笔：" + "、".join(f["title"] for f in res["new_foreshadows"]))
                    if res["paid_foreshadows"]:
                        st.caption("已回收：" + "、".join(f["title"] for f in res["paid_foreshadows"]))
                    st.session_state[f"next_after_{nid}"] = res.get("next_num") or cur + 1
                except Exception as exc:  # noqa: BLE001
                    ui.err(exc)

        if st.session_state.get(f"next_after_{nid}"):
            nxt = st.session_state[f"next_after_{nid}"]
            cc1, cc2 = st.columns([3, 1])
            cc1.info(f"下一章是第 {nxt} 章，趁热接着写？")
            if cc2.button(f"写第 {nxt} 章", type="primary", width="stretch"):
                st.session_state[f"write_num_{nid}"] = nxt
                st.session_state.pop(f"next_after_{nid}", None)
                st.rerun()

        # 正文编辑区
        key = f"manuscript_{nid}_{cur}"
        with ui.container(key="manuscript"):
            if key in st.session_state:
                st.text_area("正文", height=460, key=key, label_visibility="collapsed",
                             placeholder="点上方「生成本章」，或直接在这里手写。")
            else:
                st.text_area(
                    "正文",
                    value=chapter.get("content") or "",
                    height=460,
                    key=key,
                    label_visibility="collapsed",
                    placeholder="点上方「生成本章」，或直接在这里手写。",
                )
        current_text = st.session_state.get(key, chapter.get("content") or "")

        s1, s2, s3, s4 = st.columns([1, 1, 1.2, 1.4])
        if s1.button("保存正文", type="primary", width="stretch"):
            if (chapter.get("content") or "").strip() and chapter.get("content") != current_text:
                repo.snapshot_chapter(nid, cur, source="manual")
            repo.upsert_chapter(nid, cur, content=current_text, status="draft")
            st.success("已保存")
            st.rerun()
        s2.download_button(
            "下载本章",
            current_text,
            file_name=f"第{cur}章.txt",
            mime="text/plain",
            width="stretch",
        )
        s3.markdown(
            f'<div style="text-align:right;padding-top:.5rem;font-size:.78rem;color:var(--ink-3)">'
            f"实时 {ui.fmt_words_long(len(current_text.replace(chr(10), '')))}</div>",
            unsafe_allow_html=True,
        )
        with s4.popover("更多操作"):
            confirm = st.checkbox("我确认要删除本章正文", key=f"del_ok_{nid}_{cur}")
            if st.button("删除本章", disabled=not confirm, width="stretch"):
                repo.delete_chapter(nid, cur)
                st.session_state.pop(key, None)
                st.rerun()

    # ------------------------------------------------------------ 右：现场资料
    with right:
        st.markdown('<div class="zin-navlabel">上下文预算</div>', unsafe_allow_html=True)
        story = None
        try:
            story = ctx_mod.build_context(nid, cur)
            stats = story.stats()
            caps = {
                "bible": ("世界观", 1800),
                "characters": ("角色卡", 1400),
                "foreshadows": ("未收伏笔", 700),
                "assets": ("故事资产", 2400),
                "summary": ("前情提要", 1600),
                "prev_chapters": ("前章原文", 2600),
            }
            rows = []
            for key_name, (label, cap) in caps.items():
                used = stats.get(key_name, 0)
                ratio = min(100, round(used / cap * 100)) if cap else 0
                bar = "var(--seal)" if ratio >= 85 else "rgba(126,182,246,.35)"
                rows.append(
                    f'<div style="margin-bottom:.45rem">'
                    f'<div style="display:flex;justify-content:space-between;font-size:.74rem;color:var(--ink-2)">'
                    f"<span>{label}</span><span>{used}/{cap}</span></div>"
                    f'<div style="height:4px;border-radius:4px;background:rgba(255,255,255,.10);margin-top:.22rem">'
                    f'<div style="height:4px;border-radius:4px;width:{ratio}%;background:{bar}"></div></div></div>'
                )
            st.markdown("".join(rows), unsafe_allow_html=True)
            st.caption(f"合计 {stats['total']} 字注入本章提示词")
        except Exception as exc:  # noqa: BLE001
            st.caption(f"上下文读取失败：{exc}")

        if story is not None and story.due_foreshadows:
            ui.spacer(8)
            st.markdown('<div class="zin-navlabel">本章该收的伏笔</div>', unsafe_allow_html=True)
            for f in story.due_foreshadows:
                ui.todo(f["title"], f"计划第 {f['payoff_chapter']} 章回收", "warn")

        if story is not None and story.asset_block():
            ui.spacer(8)
            st.markdown('<div class="zin-navlabel">本章故事资产</div>', unsafe_allow_html=True)
            with st.expander("查看注入的记忆 / 关系 / 大纲", expanded=False):
                st.caption("与正文冲突时以正文为准；这些事实会自动进入本章提示词。")
                st.code(story.asset_block()[:1800], language="text")

        ui.spacer(10)
        _materials_panel(nid, cur)

        ui.spacer(10)
        st.markdown('<div class="zin-navlabel">AI 味体检</div>', unsafe_allow_html=True)
        _scan = deslop.scan(current_text)
        if not _scan["chars"]:
            st.caption("还没有正文。")
        else:
            tone = "var(--jade)" if _scan["score"] >= 90 else ("var(--amber)" if _scan["score"] >= 62 else "var(--seal)")
            st.markdown(
                f'<div style="display:flex;align-items:baseline;gap:.4rem">'
                f'<span style="font-size:1.5rem;font-weight:600;color:{tone}">{_scan["score"]}</span>'
                f'<span style="font-size:.74rem;color:var(--ink-3)">/100 · {ui.esc(_scan["verdict"])}</span></div>',
                unsafe_allow_html=True,
            )
            if _scan["by_rule"]:
                for item in _scan["by_rule"][:4]:
                    st.caption(f"{item['label']} ×{item['count']}")
            else:
                st.caption("没有命中套话规则。")

        ui.spacer(10)
        versions = repo.list_versions(nid, cur, limit=6)
        st.markdown('<div class="zin-navlabel">历史版本</div>', unsafe_allow_html=True)
        if not versions:
            st.caption("还没有快照。每次重写或保存覆盖前会自动留档。")
        else:
            for v in versions:
                stamp = (v["created_at"] or "")[5:16].replace("T", " ")
                with st.expander(f"{stamp} · {v['word_count']} 字"):
                    full = repo.get_version(v["id"])
                    st.caption((full.get("content") or "")[:220] + "…")
                    if st.button("回滚到此版本", key=f"restore_{v['id']}", width="stretch"):
                        repo.restore_version(nid, v["id"])
                        st.session_state.pop(f"manuscript_{nid}_{cur}", None)
                        st.rerun()
