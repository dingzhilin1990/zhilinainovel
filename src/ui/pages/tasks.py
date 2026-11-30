"""定时任务 —— 让该自动的自动：备份、体检、巡检、提醒。

一条原则：**定时任务不替作者写字**。生成一章要花钱，而且没人在旁边看着必然出废稿；
真正该自动的是「把该看的东西按时摆到眼前」——备份别丢、伏笔别烂尾、AI 味别超标、榜单别忘采。
所以这里四个任务全部零 token、纯本地、几秒跑完。
"""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from src.core import cron as cron_mod
from src.core import scheduler
from src.core import tasks as tasks_mod
from src.database import repo
from src.ui import components as ui

STATUS_CHIP = {"ok": ("jade", "正常"), "warn": ("amber", "待处理"), "error": ("pink", "失败")}

MODES = ["每天", "每 N 小时", "每周", "自定义 cron"]
DOW_CHOICES = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def _parse(raw):
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def _flash(message: str, level: str = "success") -> None:
    st.session_state["task_flash"] = (level, message)


def _take_flash() -> None:
    flash = st.session_state.pop("task_flash", None)
    if not flash:
        return
    level, message = flash
    if level == "error":
        st.error(message)
    elif level == "warn":
        st.warning(message)
    else:
        st.success(message)


def _status_chip_html(status: str) -> str:
    kind, label = STATUS_CHIP.get(status or "", ("mute", "未跑过"))
    return ui.chip(label, kind)


def _task_html(task: dict) -> str:
    spec = tasks_mod.KINDS.get(task["kind"], {})
    icon = spec.get("icon", "⏱")
    label = spec.get("label", task["kind"])
    when = cron_mod.describe(task.get("cron") or "")

    next_at = task.get("next_run_at")
    next_text = "已停用" if not task.get("enabled") else (
        cron_mod.humanize_delta(_parse(next_at)) if next_at else "待计算"
    )
    last_at = (task.get("last_run_at") or "")[:16].replace("T", " ")
    last_text = last_at or "从没跑过"
    scope = "全部项目" if not task.get("novel_id") else f"项目 #{task['novel_id']}"
    message = (task.get("last_message") or "").strip()

    chips = ui.chip(label, "seal" if task.get("enabled") else "mute") + " " + _status_chip_html(
        task.get("last_status") or ""
    )
    msg_html = (
        f'<div style="font-size:.76rem;color:var(--ink-2);margin-top:.3rem;line-height:1.55">'
        f"{ui.esc(message[:160])}</div>"
        if message
        else ""
    )
    return (
        f'<div class="zin-card" style="min-height:0;padding:.75rem .9rem">'
        f'<div style="display:flex;align-items:center;gap:.5rem;flex-wrap:wrap">'
        f'<span style="font-size:1rem">{icon}</span>'
        f'<b style="font-size:.95rem">{ui.esc(task.get("name"))}</b>{chips}</div>'
        f'<div style="font-size:.76rem;color:var(--ink-3);margin-top:.35rem">'
        f"⏱ {ui.esc(when)} · 下次 {ui.esc(next_text)} · 上次 {ui.esc(last_text)} · {ui.esc(scope)}"
        f" · 累计 {int(task.get('run_count') or 0)} 次</div>"
        f"{msg_html}</div>"
    )


def _new_task_block(novels: list) -> None:
    with st.expander("＋ 新建定时任务", expanded=False):
        c1, c2 = st.columns([1.4, 1])
        kind = c2.selectbox(
            "任务类型",
            list(tasks_mod.KINDS),
            format_func=lambda k: f"{tasks_mod.kind_icon(k)} {tasks_mod.kind_label(k)}",
            key="task_new_kind",
        )
        spec = tasks_mod.KINDS[kind]
        name = c1.text_input("任务名", value=spec["label"], key="task_new_name")
        st.caption(spec["desc"])

        mode = st.radio("什么时候跑", MODES, horizontal=True, key="task_new_mode")
        expr = ""
        if mode == "每天":
            hhmm = st.text_input("时间（HH:MM，北京时间）", value="09:00", key="task_new_hhmm")
            try:
                expr = cron_mod.every_day(hhmm)
            except (TypeError, ValueError):
                expr = ""
        elif mode == "每 N 小时":
            c3, c4 = st.columns(2)
            step = c3.number_input("间隔小时", 1, 23, 6, key="task_new_step")
            minute = c4.number_input("第几分钟", 0, 59, 0, key="task_new_minute")
            expr = cron_mod.every_hours(int(step), int(minute))
        elif mode == "每周":
            c3, c4 = st.columns(2)
            day = c3.selectbox("星期几", DOW_CHOICES, index=0, key="task_new_day")
            hhmm = c4.text_input("时间（HH:MM）", value="09:00", key="task_new_week_hhmm")
            try:
                expr = cron_mod.every_week(DOW_CHOICES.index(day), hhmm)
            except (TypeError, ValueError):
                expr = ""
        else:
            expr = st.text_input("cron 表达式", value=spec["cron"], key="task_new_cron")

        ok, why = cron_mod.validate(expr) if expr else (False, "时间格式不对")
        if ok:
            st.caption(f"→ `{expr}` · {cron_mod.describe(expr)} · 下次 {cron_mod.next_run(expr)}")
        else:
            st.caption(f"⚠️ {why}")

        params: dict = {}
        if kind == "backup":
            params["keep"] = int(
                st.number_input("保留份数", 1, 365, int(spec["params"].get("keep", 14)), key="task_new_keep")
            )
        elif kind == "deslop":
            params["threshold"] = int(
                st.number_input("低于多少分算不合格", 30, 100, 70, key="task_new_threshold")
            )
        elif kind == "ranking":
            params["days"] = int(st.number_input("超过多少天没采就提醒", 1, 60, 7, key="task_new_days"))
        elif kind == "health":
            params["stale_days"] = int(
                st.number_input("断更几天算异常", 1, 60, 3, key="task_new_stale")
            )

        novel_id = 0
        if spec.get("novel"):
            labels = ["全部项目"] + [f"{n['title']}（#{n['id']}）" for n in novels]
            picked = st.selectbox("作用范围", labels, index=0, key="task_new_scope")
            if picked != "全部项目":
                novel_id = novels[labels.index(picked) - 1]["id"]

        if st.button("创建任务", type="primary", key="task_new_create"):
            if not ok:
                _flash(f"cron 不合法：{why}", "error")
            else:
                repo.create_task(name or spec["label"], kind, expr, params=params, novel_id=novel_id)
                _flash(f"已创建「{name}」，{cron_mod.describe(expr)}")
            st.rerun()


def _task_list(novels: list) -> None:
    items = repo.list_tasks()
    if not items:
        ui.empty("⏱", "还没有定时任务", "点上面的「新建定时任务」，或者重启一次让系统铺一套默认的。")
        _new_task_block(novels)
        return

    enabled = sum(1 for t in items if t.get("enabled"))
    ui.section("任务清单", f"{len(items)} 个 · 启用 {enabled}")
    for task in items:
        left, act, toggle, more = st.columns([5.2, 1.15, 1.05, 0.55], vertical_alignment="center")
        left.markdown(_task_html(task), unsafe_allow_html=True)

        if act.button("立即运行", key=f"task_run_{task['id']}", width="stretch"):
            try:
                run = scheduler.run_task_now(int(task["id"]))
            except Exception as exc:  # noqa: BLE001
                _flash(f"运行失败：{exc}", "error")
            else:
                level = {"ok": "success", "warn": "warn", "error": "error"}.get(run["status"], "success")
                _flash(run["message"] or "跑完了", level)
            st.rerun()

        label = "停用" if task.get("enabled") else "启用"
        if toggle.button(label, key=f"task_toggle_{task['id']}", width="stretch"):
            repo.update_task(int(task["id"]), enabled=not task.get("enabled"))
            _flash(f"「{task['name']}」已{'停用' if task.get('enabled') else '启用'}")
            st.rerun()

        with more.popover("⋯"):
            st.caption(f"{tasks_mod.kind_label(task['kind'])} · `{task.get('cron')}`")
            confirm = st.checkbox("确认删除", key=f"task_del_ok_{task['id']}")
            if st.button("删除任务", key=f"task_del_{task['id']}", disabled=not confirm):
                repo.delete_task(int(task["id"]))
                _flash(f"已删除「{task['name']}」")
                st.rerun()

    st.caption("提示：任务由 API 容器里的调度器每 30 秒扫一次；改了时间最多 30 秒后生效，不用重启。")
    _new_task_block(novels)


def _logs_tab() -> None:
    limit = st.slider("显示条数", 10, 200, 30, step=10, key="task_log_limit")
    runs = repo.list_task_runs(limit=int(limit))
    if not runs:
        ui.empty("📜", "还没有运行记录", "点任务上的「立即运行」跑一次，这里就有日志了。")
        return

    rows = []
    for run in runs:
        rows.append(
            {
                "时间": (run.get("started_at") or "")[:19].replace("T", " "),
                "任务": run.get("name") or "",
                "类型": tasks_mod.kind_label(run.get("kind") or ""),
                "状态": STATUS_CHIP.get(run.get("status") or "", ("mute", run.get("status") or ""))[1],
                "耗时": f"{run.get('elapsed') or 0:.2f}s",
                "结果": (run.get("message") or "")[:120],
            }
        )
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    with st.expander("看单次的明细（结构化结果）"):
        stamps = [
            f"{(r.get('started_at') or '')[:19].replace('T', ' ')} · {r.get('name')}"
            for r in runs[:20]
        ]
        picked = st.selectbox("哪一次", stamps, index=0, key="task_run_pick")
        chosen = runs[stamps.index(picked)]
        st.caption(chosen.get("message") or "")
        st.json(chosen.get("detail") or {})


def _backups_tab() -> None:
    backups = tasks_mod.list_backups()
    if not backups:
        ui.empty("💾", "还没有备份", "新建一个「自动备份」任务，或者手动点一次立即运行。")
        st.caption(f"备份目录：`{tasks_mod.backup_dir()}`")
        return

    total = sum(b["size"] for b in backups)
    ui.stat_strip(
        [
            ("备份份数", f"{len(backups)}", "自动轮转，不会无限增长"),
            ("占用空间", f"{total / 1024 / 1024:.1f} MB", "本地磁盘"),
            ("最近一份", backups[0]["time"][5:16], backups[0]["name"]),
        ]
    )

    st.dataframe(
        pd.DataFrame(
            [
                {
                    "时间": b["time"],
                    "文件": b["name"],
                    "大小": f"{b['size'] / 1024 / 1024:.2f} MB",
                }
                for b in backups
            ]
        ),
        width="stretch",
        hide_index=True,
    )

    st.caption("下载一份放到别处，是唯一真正防「NAS 整机挂了」的办法。")
    cols = st.columns(3)
    for index, item in enumerate(backups[:6]):
        with cols[index % 3]:
            try:
                blob = open(item["path"], "rb").read()
            except OSError:
                continue
            st.download_button(
                f"⬇ 下载 {item['time'][5:16]}",
                data=blob,
                file_name=item["name"],
                mime="application/octet-stream",
                key=f"task_dl_{item['name']}",
                width="stretch",
            )

    with st.expander("怎么恢复一份备份"):
        st.markdown(
            "在 NAS 上执行（会先给当前库留一份 `.before-restore`）："
        )
        st.code(
            "cd /vol1/1000/docker/zhilinainovel\n"
            "docker compose stop web api\n"
            "cp data/zhilinainovel.db data/zhilinainovel.db.before-restore\n"
            "cp data/backups/zhilinainovel-YYYYmmdd-HHMMSS.db data/zhilinainovel.db\n"
            "rm -f data/zhilinainovel.db-wal data/zhilinainovel.db-shm\n"
            "docker compose up -d",
            language="bash",
        )
        st.caption("不做「页面上点一下就覆盖主库」：Web 进程连着库，热覆盖会写坏 WAL。宁可多两步。")


def render(novel: dict) -> None:
    tasks = repo.list_tasks()
    status = scheduler.status()
    today = cron_mod.now_local().strftime("%Y-%m-%d")
    runs = repo.list_task_runs(limit=200)
    today_runs = sum(1 for r in runs if (r.get("started_at") or "")[:10] == today)
    enabled = sum(1 for t in tasks if t.get("enabled"))

    ui.page_header(
        title="定时任务",
        eyebrow="AUTOMATION · 定时任务",
        subtitle="备份、体检、AI 味巡检、榜单提醒 —— 到点自己跑，跑完留痕。不烧 token，不替你写字。",
        stats=[("启用", f"{enabled}"), ("今日运行", f"{today_runs}")],
    )

    _take_flash()

    state = status.get("state") or {}
    if status.get("running"):
        age = int(status.get("age") or 0)
        ui.todo(
            f"调度器在跑 · 心跳 {cron_mod.humanize_delta(_parse(state.get('heartbeat_at')))}",
            f"每 {status.get('tick')} 秒轮询 · pid {state.get('pid')} · 主机 {state.get('host')}",
            "ok",
        )
    else:
        ui.todo(
            "调度器没在运行，任务不会自动触发",
            "这可能是：① compose 里 web 服务没设 ENABLE_SCHEDULER=0（只该 api 跑）；"
            "② api 容器刚重启还在等第一轮心跳；③ 从没启动过。下面的「立即运行」照样可用。",
            "warn",
        )
        if status.get("error"):
            st.caption(f"调度器最近一次报错：{status['error']}")

    tab_list, tab_log, tab_backup = st.tabs(["任务", "运行日志", "备份文件"])
    with tab_list:
        _task_list(repo.list_novels(limit=50))
    with tab_log:
        _logs_tab()
    with tab_backup:
        _backups_tab()
