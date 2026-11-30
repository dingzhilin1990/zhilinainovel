"""定时任务接口 —— 给外部脚本/看板用的薄封装，逻辑全在 core/tasks.py 与 core/scheduler.py。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from src.core import cron as cron_mod
from src.core import scheduler
from src.core import tasks as tasks_mod
from src.database import repo

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@router.get("")
def list_tasks():
    items = repo.list_tasks()
    for item in items:
        item["schedule"] = cron_mod.describe(item.get("cron") or "")
    return {"count": len(items), "items": items, "kinds": tasks_mod.KINDS}


@router.get("/status")
def scheduler_status():
    status = scheduler.status()
    status["local"] = cron_mod.now_local().isoformat()
    return status


@router.post("")
def create_task(payload: dict):
    name = str(payload.get("name") or "").strip()
    kind = str(payload.get("kind") or "").strip()
    expr = str(payload.get("cron") or "0 9 * * *").strip()
    if kind not in tasks_mod.KINDS:
        raise HTTPException(status_code=400, detail=f"未知任务类型：{kind}")
    ok, why = cron_mod.validate(expr)
    if not ok:
        raise HTTPException(status_code=400, detail=why)
    params = payload.get("params") or {}
    if not isinstance(params, dict):
        raise HTTPException(status_code=400, detail="params 必须是对象")
    return repo.create_task(
        name or tasks_mod.kind_label(kind),
        kind,
        expr,
        params=params,
        novel_id=int(payload.get("novel_id") or 0) or None,
        enabled=bool(payload.get("enabled", True)),
    )


@router.patch("/{task_id}")
def patch_task(task_id: int, payload: dict):
    if not repo.get_task(task_id):
        raise HTTPException(status_code=404, detail="任务不存在")
    if "cron" in payload:
        ok, why = cron_mod.validate(str(payload["cron"]))
        if not ok:
            raise HTTPException(status_code=400, detail=why)
    return repo.update_task(task_id, **payload)


@router.delete("/{task_id}")
def remove_task(task_id: int):
    if not repo.delete_task(task_id):
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"ok": True}


@router.post("/{task_id}/run")
def run_task(task_id: int):
    try:
        return scheduler.run_task_now(task_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/runs")
def task_runs(task_id: int = 0, limit: int = 40):
    return {"items": repo.list_task_runs(task_id or None, limit=limit)}


@router.get("/backups")
def backups():
    items = tasks_mod.list_backups()
    return {
        "dir": tasks_mod.backup_dir(),
        "count": len(items),
        "items": [{k: v for k, v in item.items() if k != "path"} for item in items],
    }
