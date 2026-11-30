"""调度器 —— 只做一件事：每隔 N 秒问数据库「有到点的任务吗」，有就跑。

为什么不用 APScheduler 的 JobStore 直接存任务：
任务是 Streamlit 里改的、调度器在 API 容器里跑，跨进程。
APScheduler 的 SQLAlchemyJobStore 只在**同一个进程**里 add_job 时才会唤醒调度器，
另一个进程新加的任务要等下一次自身唤醒才被看见，表现就是「刚建的任务不跑」。

所以把「任务定义」交给数据库，APScheduler 只负责一个朴素的 interval tick。
代价是最多晚一个 tick（默认 30 秒）才生效，换来的是改配置不用重启、两个进程不会跑重。

多进程防重：只有 ENABLE_SCHEDULER=1 的容器会起调度器（compose 里只给了 api）。
"""

from __future__ import annotations

import logging
import os
import socket
import threading
import uuid
from datetime import datetime, timedelta
from typing import Optional

from src import config
from src.core import cron as cron_mod
from src.core import tasks as tasks_mod
from src.database import repo

log = logging.getLogger("zhilinainovel.scheduler")

_scheduler = None
_lock = threading.Lock()
_last_error = ""
_BOOT_ID = uuid.uuid4().hex[:12]  # 本次进程的标识，用来判断心跳是不是上一轮留下的


def _tick() -> None:
    """一轮轮询：写心跳 + 跑到期任务。异常必须吞在本函数里，否则线程会静默死掉。"""
    global _last_error
    try:
        repo.heartbeat_scheduler(
            os.getpid(), socket.gethostname(), config.SCHEDULER_TICK, boot_id=_BOOT_ID
        )
        due = repo.due_tasks()
        for task in due:
            run = tasks_mod.execute(task)
            log.info(
                "定时任务 #%s %s → %s：%s",
                task.get("id"),
                task.get("name"),
                run.get("status"),
                (run.get("message") or "")[:120],
            )
        _last_error = ""
    except Exception as exc:  # noqa: BLE001
        _last_error = f"{type(exc).__name__}: {exc}"
        log.exception("调度轮询失败")


def start(tick_seconds: Optional[int] = None):
    """启动后台调度器（幂等）。未开启时返回 None，不报错。"""
    global _scheduler
    if not config.SCHEDULER_ENABLED:
        log.info("ENABLE_SCHEDULER 未开启，本进程不承担调度")
        return None
    with _lock:
        if _scheduler is not None and getattr(_scheduler, "running", False):
            return _scheduler
        try:
            from apscheduler.schedulers.background import BackgroundScheduler
        except Exception:  # pragma: no cover - 依赖缺失时降级
            log.warning("apscheduler 不可用，定时任务不会自动触发")
            return None

        tick = int(tick_seconds or config.SCHEDULER_TICK)
        sched = BackgroundScheduler(daemon=True)
        sched.add_job(
            _tick,
            "interval",
            seconds=max(5, tick),
            id="zin-tick",
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now() + timedelta(seconds=3),
        )
        sched.start()
        _scheduler = sched
        log.info("调度器已启动：每 %d 秒轮询一次（pid=%s）", tick, os.getpid())
        return sched


def stop() -> None:
    global _scheduler
    with _lock:
        if _scheduler is not None:
            try:
                _scheduler.shutdown(wait=False)
            except Exception:  # noqa: BLE001
                pass
            _scheduler = None


def _parse(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        return None


def status() -> dict:
    """给界面看的真实状态：心跳新鲜才算「在跑」，不靠配置文件猜。"""
    state = repo.scheduler_state() or {}
    now = cron_mod.now_local()
    heartbeat = _parse(state.get("heartbeat_at"))
    age = (now - heartbeat).total_seconds() if heartbeat else None
    limit = max(90, int(config.SCHEDULER_TICK) * 3)
    alive = age is not None and age <= limit
    return {
        "running": alive,
        "age": age,
        "limit": limit,
        "enabled_in_this_process": bool(config.SCHEDULER_ENABLED),
        "local_thread": bool(_scheduler is not None and getattr(_scheduler, "running", False)),
        "state": state,
        "tick": int(config.SCHEDULER_TICK),
        "error": _last_error,
        "now": now.isoformat(),
    }


def run_task_now(task_id: int) -> dict:
    """手动立即跑一次（不等到点）。定时器没起来时，这是唯一能验证任务是否可用的路径。"""
    task = repo.get_task(int(task_id))
    if not task:
        raise ValueError("任务不存在")
    return tasks_mod.execute(task)
