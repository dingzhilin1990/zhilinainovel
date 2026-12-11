"""zhilinainovel - FastAPI 应用入口。

接口分三组：
- /api/novels*      项目、设定、角色、伏笔
- /api/novels/{id}/chapters*  章节写作与定稿
- /api/analyze 等   拆书、导入、导出等工具
"""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src import config
from src.api.routes import assets as asset_routes, chapters, novels, tasks as task_routes, tools
from src.core import genres, llm, scheduler, tasks as task_mod
from src.database import repo
from src.database.session import init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("zhilinainovel")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    inserted = repo.seed_gene_templates(genres.GENRE_GENES)
    seeded_tasks = task_mod.seed_default_tasks()
    log.info(
        "数据库就绪（新增题材模板 %d 条、默认任务 %d 个），模型=%s",
        inserted,
        seeded_tasks,
        config.MODEL,
    )
    if not llm.is_configured():
        log.warning("未检测到 API Key，生成类接口会返回 503")
    scheduler.start()
    try:
        yield
    finally:
        scheduler.stop()


app = FastAPI(
    title="zhilinainovel",
    description="AI 小说创作助手 —— 项目化管理、长篇记忆、流式写作",
    version=config.APP_VERSION,
    lifespan=lifespan,
)

_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(novels.router)
app.include_router(chapters.router)
app.include_router(tools.router)
app.include_router(task_routes.router)
app.include_router(asset_routes.router)


# ---------------------------------------------------------------- 统一错误

@app.exception_handler(llm.MissingKeyError)
async def _missing_key(_request: Request, exc: llm.MissingKeyError):
    return JSONResponse(status_code=503, content={"detail": str(exc), "code": "missing_api_key"})


@app.exception_handler(llm.LLMError)
async def _llm_error(_request: Request, exc: llm.LLMError):
    log.error("LLM 调用失败：%s", exc)
    return JSONResponse(status_code=502, content={"detail": str(exc), "code": "llm_error"})


@app.exception_handler(ValueError)
async def _value_error(_request: Request, exc: ValueError):
    return JSONResponse(status_code=400, content={"detail": str(exc), "code": "bad_request"})


# ---------------------------------------------------------------- 基础


@app.get("/")
def root():
    info = llm.usage_snapshot()
    return {
        "message": "zhilinainovel API",
        "version": config.APP_VERSION,
        "configured": info["configured"],
        "model": info["model"],
        "docs": "/docs",
    }


@app.get("/health")
def health():
    db_ok = True
    try:
        repo.list_novels(limit=1)
    except Exception as exc:  # noqa: BLE001
        db_ok = False
        log.error("数据库检查失败：%s", exc)
    return {
        "status": "ok" if db_ok else "degraded",
        "database": "ok" if db_ok else "error",
        "api": "configured" if llm.is_configured() else "not_configured",
        **llm.usage_snapshot(),
    }


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8080")))
