"""定时任务 —— 到点自动干什么，以及干完之后留下什么痕迹。

设计上刻意只做「不烧 token」的四件事：
- backup  ：把 SQLite 热备一份并轮转（用 sqlite3 backup API，WAL 下也是完整快照）
- health  ：跑一遍项目体检，逾期伏笔 / 断更 / 缺细纲 / 未定稿，攒成一张待办
- deslop  ：全书 AI 味巡检，只看规则，不调模型
- ranking ：提醒该采榜单了（不抓站，只算距上次快照多少天）

为什么定时任务不自动生成正文：生成一次几毛钱到几块钱，而且没人看着必然写出废稿。
定时任务该做的是「把该看的东西摆到你眼前」，写字这一步留给作者按下去。
"""

from __future__ import annotations

import os
import sqlite3
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from src import config
from src.core import cron as cron_mod
from src.core import deslop
from src.database import repo

KINDS: Dict[str, Dict] = {
    "backup": {
        "label": "自动备份",
        "icon": "💾",
        "desc": "把数据库热备到 data/backups，按份数轮转。纯本地，秒级完成。",
        "cron": "0 3 * * *",
        "params": {"keep": config.BACKUP_KEEP},
        "novel": False,
    },
    "health": {
        "label": "项目体检",
        "icon": "🩺",
        "desc": "逾期伏笔、断更多少天、缺细纲、未定稿章节，攒成一张待办清单。",
        "cron": "30 8 * * *",
        "params": {},
        "novel": True,
    },
    "deslop": {
        "label": "AI 味巡检",
        "icon": "🧪",
        "desc": "全书扫一遍套话密度，列出最差的几章。纯正则，零 token。",
        "cron": "0 9 * * 1",
        "params": {"threshold": 70},
        "novel": True,
    },
    "ranking": {
        "label": "榜单采集提醒",
        "icon": "📈",
        "desc": "距上次榜单快照超过 N 天就提醒去采一份（不抓站，只提醒）。",
        "cron": "0 10 * * 1",
        "params": {"days": 7},
        "novel": False,
    },
}


def kind_label(kind: str) -> str:
    return (KINDS.get(kind) or {}).get("label", kind or "—")


def kind_icon(kind: str) -> str:
    return (KINDS.get(kind) or {}).get("icon", "⏱")


# ---------------------------------------------------------------- 备份


def db_path() -> str:
    url = config.DATABASE_URL or ""
    if not url.startswith("sqlite"):
        raise ValueError("当前不是 SQLite，请用数据库自己的备份工具")
    return url.split("sqlite:///", 1)[-1]


def backup_dir(params: Optional[dict] = None) -> str:
    override = (params or {}).get("dir")
    if override:
        return str(override)
    return os.path.join(os.path.dirname(os.path.abspath(db_path())) or ".", "backups")


def list_backups(params: Optional[dict] = None) -> List[dict]:
    folder = backup_dir(params)
    if not os.path.isdir(folder):
        return []
    rows = []
    for name in os.listdir(folder):
        if not name.endswith(".db"):
            continue
        path = os.path.join(folder, name)
        try:
            stat = os.stat(path)
        except OSError:
            continue
        # 容器是 UTC，mtime 直接格式化会差 8 小时，统一换成挂钟时间
        stamp = datetime.utcfromtimestamp(stat.st_mtime) + timedelta(hours=int(config.TZ_OFFSET))
        rows.append(
            {
                "name": name,
                "path": path,
                "size": stat.st_size,
                "mtime": stat.st_mtime,
                "time": stamp.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
    rows.sort(key=lambda r: r["mtime"], reverse=True)
    return rows


def _run_backup(_task: dict, params: dict) -> dict:
    source = db_path()
    if not os.path.exists(source):
        raise FileNotFoundError(f"数据库不存在：{source}")

    folder = backup_dir(params)
    os.makedirs(folder, exist_ok=True)
    keep = max(1, int(params.get("keep") or config.BACKUP_KEEP))
    stamp = cron_mod.now_local().strftime("%Y%m%d-%H%M%S")
    target = os.path.join(folder, f"zhilinainovel-{stamp}.db")
    suffix = 2
    while os.path.exists(target):  # 同一秒内跑两次也不能互相覆盖
        target = os.path.join(folder, f"zhilinainovel-{stamp}-{suffix}.db")
        suffix += 1

    # 用 sqlite 的 online backup：WAL 里未落盘的事务也会一起带过去，
    # 直接 cp 文件可能拿到「主库旧、新数据在 -wal」的半截快照。
    src = sqlite3.connect(source)
    try:
        dst = sqlite3.connect(target)
        try:
            with dst:
                src.backup(dst)
            integrity = dst.execute("PRAGMA integrity_check").fetchone()
        finally:
            dst.close()
    finally:
        src.close()

    ok = bool(integrity and integrity[0] == "ok")
    size = os.path.getsize(target)
    removed = 0
    backups = list_backups(params)
    for item in backups[keep:]:
        try:
            os.remove(item["path"])
            removed += 1
        except OSError:
            pass

    message = (
        f"已备份 {size / 1024 / 1024:.2f} MB → {os.path.basename(target)}"
        f"（校验 {'通过' if ok else '异常'}，保留 {min(len(backups), keep)} 份"
        + (f"，清掉旧备份 {removed} 份）" if removed else "）")
    )
    return {
        "status": "ok" if ok else "error",
        "message": message,
        "detail": {
            "file": target,
            "size": size,
            "integrity": (integrity[0] if integrity else ""),
            "kept": min(len(backups), keep),
            "removed": removed,
            "dir": folder,
        },
    }


# ---------------------------------------------------------------- 体检


def _novels_of(task: dict) -> List[dict]:
    nid = int(task.get("novel_id") or 0)
    if nid:
        one = repo.get_novel(nid)
        return [one] if one else []
    return repo.list_novels(limit=50)


def _run_health(task: dict, params: dict) -> dict:
    novels = _novels_of(task)
    if not novels:
        return {"status": "warn", "message": "还没有项目，体检无事可做", "detail": {"novels": []}}

    now_utc = datetime.utcnow()
    stale_days = int(params.get("stale_days") or 3)
    reports = []
    total_issues = 0

    for novel in novels:
        nid = novel["id"]
        chapters = repo.list_chapters(nid)
        fores = repo.list_foreshadows(nid, open_only=True)
        written = [c for c in chapters if (c.get("word_count") or 0) > 0]
        last_num = max([c["num"] for c in written], default=0)
        issues: List[dict] = []

        overdue = [
            f
            for f in fores
            if int(f.get("payoff_chapter") or 0) > 0 and int(f["payoff_chapter"]) <= last_num
        ]
        if overdue:
            issues.append(
                {
                    "level": "warn",
                    "title": f"{len(overdue)} 条伏笔已过期未收",
                    "detail": "、".join(str(f["title"])[:18] for f in overdue[:5]),
                }
            )

        drafts = [c for c in written if (c.get("status") or "") != "final"]
        if drafts:
            issues.append(
                {
                    "level": "info",
                    "title": f"{len(drafts)} 章还没定稿",
                    "detail": "第 " + "、".join(str(c["num"]) for c in drafts[:8]) + " 章",
                }
            )

        # 未来 3 章没有细纲 = 明天动笔会卡住
        future = [c for c in chapters if c["num"] > last_num and not (c.get("beat") or "").strip()]
        if future:
            issues.append(
                {
                    "level": "warn",
                    "title": f"未来 {len(future)} 章没有细纲",
                    "detail": "从第 %d 章开始，先去大纲页补" % future[0]["num"],
                }
            )

        if written:
            last_at = None
            for chapter in written:
                raw = chapter.get("updated_at")
                if not raw:
                    continue
                try:
                    stamp = datetime.fromisoformat(raw)
                except ValueError:
                    continue
                last_at = max(last_at, stamp) if last_at else stamp
            if last_at:
                days = (now_utc - last_at).days
                if days >= stale_days:
                    issues.append(
                        {
                            "level": "warn" if days >= stale_days * 3 else "info",
                            "title": f"已断更 {days} 天",
                            "detail": f"最后一次动笔在第 {last_num} 章",
                        }
                    )
        else:
            issues.append({"level": "info", "title": "还没有正文", "detail": "先规划第一章细纲"})

        total_issues += len(issues)
        reports.append(
            {
                "novel_id": nid,
                "title": novel.get("title") or "未命名",
                "last_num": last_num,
                "issues": issues,
            }
        )

    if total_issues == 0:
        message = "体检完毕：没有逾期伏笔、没有断更、细纲齐着"
        status = "ok"
    else:
        first = reports[0] if len(reports) == 1 else None
        if first and first["issues"]:
            head = first["issues"][0]["title"]
            message = f"《{first['title']}》{len(first['issues'])} 项待办，最要紧：{head}"
        else:
            message = f"{len(reports)} 个项目共 {total_issues} 项待办"
        status = "warn"

    return {"status": status, "message": message, "detail": {"novels": reports, "total": total_issues}}


# ---------------------------------------------------------------- AI 味巡检


def _run_deslop(task: dict, params: dict) -> dict:
    novels = _novels_of(task)
    if not novels:
        return {"status": "warn", "message": "还没有项目，无从巡检", "detail": {}}

    threshold = int(params.get("threshold") or 70)
    reports = []
    flagged = 0

    for novel in novels:
        chapters = repo.list_chapters(novel["id"], with_content=True)
        result = deslop.scan_chapters(chapters)
        if not result["total_chars"]:
            reports.append(
                {"novel_id": novel["id"], "title": novel.get("title") or "", "score": None, "worst": []}
            )
            continue
        worst = [c for c in result["chapters"] if c["score"] < threshold][:5]
        flagged += len(worst)
        reports.append(
            {
                "novel_id": novel["id"],
                "title": novel.get("title") or "",
                "score": result["score"],
                "chars": result["total_chars"],
                "worst": worst,
                "by_rule": result["by_rule"][:5],
            }
        )

    scored = [r for r in reports if r.get("score") is not None]
    if not scored:
        return {"status": "warn", "message": "还没有正文可扫", "detail": {"novels": reports}}

    lowest = min(scored, key=lambda r: r["score"])
    if flagged:
        message = (
            f"《{lowest['title']}》{lowest['score']} 分；"
            f"{flagged} 章低于 {threshold} 分，最差第 {lowest['worst'][0]['num']} 章 {lowest['worst'][0]['score']} 分"
            if lowest.get("worst")
            else f"《{lowest['title']}》{lowest['score']} 分；{flagged} 章低于 {threshold} 分"
        )
        status = "warn"
    else:
        message = f"全书最低 {lowest['score']} 分，没有章节低于 {threshold} 分"
        status = "ok"

    return {"status": status, "message": message, "detail": {"novels": reports, "threshold": threshold}}


# ---------------------------------------------------------------- 榜单提醒


def _run_ranking(_task: dict, params: dict) -> dict:
    days_limit = int(params.get("days") or 7)
    snaps = repo.list_ranking_snapshots(limit=1)
    if not snaps:
        return {
            "status": "warn",
            "message": "还没有任何榜单快照，去「榜单」页粘贴一份",
            "detail": {"days": None, "limit": days_limit},
        }

    snap = snaps[0]
    raw = snap.get("captured_at")
    try:
        captured = datetime.fromisoformat(raw) if raw else None
    except ValueError:
        captured = None
    if not captured:
        return {"status": "warn", "message": "快照时间读不出来，建议重采一份", "detail": {}}

    days = max(0, (datetime.utcnow() - captured).days)
    if days >= days_limit:
        status = "warn"
        message = f"距上次榜单采集已 {days} 天（#{snap['id']} · {snap.get('count')} 条），该补一份了"
    else:
        status = "ok"
        message = f"上次采集在 {days} 天前，还在 {days_limit} 天窗口内"
    return {
        "status": status,
        "message": message,
        "detail": {"snapshot_id": snap["id"], "days": days, "limit": days_limit},
    }


RUNNERS = {
    "backup": _run_backup,
    "health": _run_health,
    "deslop": _run_deslop,
    "ranking": _run_ranking,
}


# ---------------------------------------------------------------- 执行入口


def execute(task: dict) -> dict:
    """跑一次任务：执行 → 记日志 → 回填下次时间。异常也落库，不许静默失败。"""
    started_wall = cron_mod.now_local()
    started = time.perf_counter()
    kind = task.get("kind") or ""
    runner = RUNNERS.get(kind)

    if not runner:
        outcome = {"status": "error", "message": f"未知任务类型：{kind}", "detail": {}}
    else:
        try:
            outcome = runner(task, task.get("params") or {})
        except Exception as exc:  # noqa: BLE001 - 定时任务必须自己吞掉异常，否则线程会死
            outcome = {
                "status": "error",
                "message": f"{type(exc).__name__}: {exc}",
                "detail": {"params": task.get("params") or {}},
            }

    elapsed = time.perf_counter() - started
    next_at = None
    if task.get("enabled", True) and task.get("cron"):
        try:
            next_at = cron_mod.next_run(task["cron"], started_wall)
        except ValueError:
            next_at = None

    return repo.finish_task_run(
        task_id=int(task["id"]),
        status=outcome.get("status") or "ok",
        message=outcome.get("message") or "",
        detail=outcome.get("detail") or {},
        elapsed=elapsed,
        next_run_at=next_at,
        ran_at=started_wall,
    )


def seed_default_tasks() -> int:
    """首次启动铺一套「开箱即用」的任务，已有任务时不重复铺。"""
    if repo.list_tasks():
        return 0
    defaults = [
        ("每日自动备份", "backup", "0 3 * * *", {"keep": config.BACKUP_KEEP}, None),
        ("早八点项目体检", "health", "30 8 * * *", {}, None),
        ("周一 AI 味巡检", "deslop", "0 9 * * 1", {"threshold": 70}, None),
        ("周一榜单提醒", "ranking", "0 10 * * 1", {"days": 7}, None),
    ]
    created = 0
    for name, kind, expr, params, nid in defaults:
        repo.create_task(name, kind, expr, params=params, novel_id=nid)
        created += 1
    return created
