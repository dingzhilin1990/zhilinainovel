"""榜单洞察 —— 粘贴一份榜单，看清现在什么题材在涨。

为什么不做站点抓取：番茄/七猫有签名与字体加密，起点靠长期对抗反爬，随时失效；
而作者真正要的是「哪类书在涨」这个判断，不是「数据必须自动来」。
所以这里只做三件事：**解析粘贴文本、入库成快照、和上一份比名次**。

数据流：粘贴 → 解析（纯正则，零 token）→ 存快照 → 出题材分布/热词/名次变化。
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.crawler import ranking
from src.database import repo
from src.ui import components as ui

SOURCES = ["起点", "番茄", "七猫", "晋江", "纵横", "手动 CSV", "其他"]

SAMPLE = """1. 万相之王 天蚕土豆 玄幻 连载 320万字
2. 夜的命名术 会说话的肘子 都市 连载 210万字
3. 深海余烬 远瞳 科幻 完结 180万字
4. 诡秘之主 爱潜水的乌贼 玄幻 完结 450万字"""


def _snapshot_label(snap: dict) -> str:
    stamp = (snap.get("captured_at") or "")[:16].replace("T", " ")
    note = f" · {snap['note']}" if snap.get("note") else ""
    return f"#{snap['id']} · {snap.get('source') or '手动'} · {stamp} · {snap.get('count')} 条{note}"


def _dist_bars(dist: dict, height: int = 6) -> None:
    """题材分布横条。比 st.bar_chart 可控：不转轴标签、不铺满整行。"""
    if not dist:
        ui.empty("📊", "没有题材数据", "粘贴的榜单里没有题材列，可以手动补一列再来。")
        return
    total = sum(dist.values()) or 1
    rows = []
    for index, (genre, count) in enumerate(dist.items()):
        pct = count / total * 100
        if genre == "未标注":
            color = "var(--ink-3)"
        elif index == 0:
            color = "var(--seal)"
        else:
            color = "var(--jade)"
        rows.append(
            f'<div style="margin-bottom:.55rem">'
            f'<div style="display:flex;justify-content:space-between;font-size:.78rem;color:var(--ink-2)">'
            f"<span>{ui.esc(genre)}</span><span>{count} 本 · {pct:.0f}%</span></div>"
            f'<div style="height:{height}px;border-radius:{height}px;background:var(--paper-3);margin-top:.28rem">'
            f'<div style="height:{height}px;border-radius:{height}px;width:{pct:.1f}%;background:{color}"></div></div></div>'
        )
    st.markdown("".join(rows), unsafe_allow_html=True)


def _item_table(items: list) -> None:
    if not items:
        st.caption("没有条目。")
        return
    frame = pd.DataFrame(items)
    cols = [c for c in ("rank", "title", "author", "genre", "status", "words") if c in frame.columns]
    frame = frame[cols].rename(
        columns={"rank": "#", "title": "书名", "author": "作者", "genre": "题材", "status": "状态", "words": "字数"}
    )
    st.dataframe(frame, width="stretch", hide_index=True, height=min(420, 36 * len(frame) + 40))


def _diff_panel(base: dict, newer: dict, diff: dict) -> None:
    ui.stat_strip(
        [
            ("新上榜", f"{len(diff['entered'])}", "本"),
            ("掉榜", f"{len(diff['dropped'])}", "本"),
            ("上升", f"{len(diff['rise'])}", "本"),
            ("下滑", f"{len(diff['fall'])}", "本"),
        ]
    )

    def _lines(rows, tag, tone):
        if not rows:
            st.caption(f"没有{tag}的条目。")
            return
        for item in rows[:12]:
            if tag in ("上升", "下滑"):
                delta = item.get("delta") or 0
                move = f"{item.get('old_rank')} → {item.get('rank')}"
                st.markdown(
                    f"- **{ui.esc(item.get('title'))}**　{ui.chip(move, tone)}　"
                    f"{ui.esc(item.get('genre') or '未标注')}"
                )
            else:
                st.markdown(
                    f"- **{ui.esc(item.get('title'))}**　第 {item.get('rank')} 名　"
                    f"{ui.esc(item.get('genre') or '未标注')}"
                )

    c1, c2 = st.columns(2, gap="medium")
    with c1:
        ui.section("新上榜", "上次没有、这次进榜")
        _lines(diff["entered"], "新上榜", "jade")
        ui.spacer(8)
        ui.section("名次上升", "上升 3 名以上")
        _lines(diff["rise"], "上升", "seal")
    with c2:
        ui.section("掉榜", "上次在、这次没了")
        _lines(diff["dropped"], "掉榜", "mute")
        ui.spacer(8)
        ui.section("名次下滑", "下降 3 名以上")
        _lines(diff["fall"], "下滑", "amber")


def _fill_sample() -> None:
    """按钮回调：回调先于脚本重跑执行，这时改控件状态才不会被 Streamlit 拒绝。

    在按钮的 if 分支里直接写 st.session_state["rank_text"] 会抛
    「cannot be modified after the widget is instantiated」——控件本轮已经渲染过了。
    """
    st.session_state["rank_text"] = SAMPLE


def render(novel: dict) -> None:
    # 存完快照要把「看哪一份」切到新快照。selectbox 本轮已经实例化过了，
    # 只能挂个待办，在它被创建之前（这里）改。
    pending_pick = st.session_state.pop("rank_pick_pending", None)
    if pending_pick:
        st.session_state["rank_pick"] = pending_pick

    snapshots = repo.list_ranking_snapshots(limit=40)
    latest = snapshots[0] if snapshots else None

    ui.page_header(
        title="榜单洞察",
        eyebrow="MARKET RADAR",
        subtitle="粘贴榜单文本，看清题材分布与热词，再和上次比谁在涨。不抓站，不算 token。",
        stats=[
            ("快照", f"{len(snapshots)}"),
            ("最近收录", f"{latest['count'] if latest else 0}", ),
            ("来源", (latest or {}).get("source") or "—"),
        ],
    )

    tab_capture, tab_insight, tab_history = st.tabs(["采集", "洞察", "历史"])

    # ------------------------------------------------------------ 采集
    with tab_capture:
        st.caption("从榜单页复制书名列表即可。带序号、带作者、带题材都能认；只有书名也能入。")
        c1, c2 = st.columns([1, 2])
        source = c1.selectbox("来源", SOURCES, key="rank_source")
        note = c2.text_input("备注（可选）", placeholder="例如：男频月票榜 前 100", key="rank_note")
        text = st.text_area(
            "榜单文本",
            height=200,
            placeholder="每行一本：1. 书名 作者 题材 状态 字数\n也可以只贴书名，一行一本",
            key="rank_text",
        )
        b1, b2, b3 = st.columns([1, 1, 2])
        if b1.button("解析预览", key="rank_parse", width="stretch"):
            items = ranking.parse_ranking_text(text)
            st.session_state["rank_preview"] = items
            if not items:
                st.warning("没解析出条目。检查一下是不是每行一本、有没有混进表头。")
        b2.button("填入示例", key="rank_sample", width="stretch", on_click=_fill_sample)
        b3.caption("解析是本地正则，不调模型；入库后才会有快照。")

        preview = st.session_state.get("rank_preview")
        if preview:
            summary = ranking.summarize(preview)
            ui.stat_strip(
                [
                    ("条目", f"{summary['count']}", "本"),
                    ("题材", f"{len(summary['genres'])}", "类"),
                    ("均字数", summary["avg_words"] or "—", ""),
                ]
            )
            _item_table(preview)
            if st.button("确认存入快照", type="primary", key="rank_save"):
                snap = repo.save_ranking_snapshot(source, preview, note)
                st.session_state.pop("rank_preview", None)
                st.session_state["rank_pick_pending"] = snap["id"]
                st.success(f"已存为快照 #{snap['id']}（{snap['count']} 条）。去「洞察」看分布。")
                st.rerun()

    # ------------------------------------------------------------ 洞察
    with tab_insight:
        if not snapshots:
            ui.empty("📈", "还没有快照", "先在「采集」里粘贴一份榜单并入库。两次以上才能看名次变化。")
        else:
            options = [s["id"] for s in snapshots]
            picked = st.selectbox(
                "看哪一份",
                options,
                format_func=lambda i: next(_snapshot_label(s) for s in snapshots if s["id"] == i),
                key="rank_pick",
            )
            snap = repo.get_ranking_snapshot(picked) or {}
            items = snap.get("items") or []

            c1, c2 = st.columns([1.15, 1], gap="large")
            with c1:
                ui.section("题材分布", f"{snap.get('count', 0)} 本")
                _dist_bars(snap.get("genres") or {})
                ui.spacer(10)
                ui.section("热词", "从书名里抽的高频词")
                words = snap.get("keywords") or []
                if words:
                    st.markdown(
                        "".join(ui.chip(word, "mute") for word in words[:18]),
                        unsafe_allow_html=True,
                    )
                else:
                    st.caption("书名里没有重复出现的词。")
            with c2:
                ui.section("榜单条目", "前 30")
                _item_table(items[:30])

            ui.spacer(14)
            ui.section("和上一份比", "名次变化阈值 3 名")
            base = repo.previous_ranking_snapshot(picked)
            if not base:
                st.caption("这是最早的一份快照，没有可对比的基线。再采一次就能看变化。")
            else:
                diff = ranking.diff_snapshots(base.get("items") or [], items)
                st.caption(
                    f"基线：{_snapshot_label(base)}"
                )
                _diff_panel(base, snap, diff)

    # ------------------------------------------------------------ 历史
    with tab_history:
        if not snapshots:
            ui.empty("🗂", "还没有快照", "采集一份榜单后，这里会出现记录。")
        else:
            frame = pd.DataFrame(
                [
                    {
                        "#": s["id"],
                        "来源": s.get("source") or "",
                        "备注": s.get("note") or "",
                        "条数": s.get("count") or 0,
                        "题材数": len(s.get("genres") or {}),
                        "采集时间": (s.get("captured_at") or "")[:16].replace("T", " "),
                    }
                    for s in snapshots
                ]
            )
            st.dataframe(frame, width="stretch", hide_index=True)
            st.caption("快照只增不改。要清理就选中编号删掉——历史对比会少一段基线。")
            kill = st.number_input("删除快照编号", 0, max([s["id"] for s in snapshots] + [0]), 0, key="rank_del_id")
            if kill and st.button("删除这份快照", key="rank_del"):
                if repo.delete_ranking_snapshot(int(kill)):
                    st.success(f"已删除 #{kill}")
                    st.rerun()
                else:
                    st.warning("没找到这份快照。")
