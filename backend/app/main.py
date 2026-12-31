"""AI 图像工作站 · FastAPI 入口。"""

import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import config
from .routers import gallery, models, novel, outputs, poses, prompt, tasks, voices, common, setup
from .task_manager import TaskManager

app = FastAPI(title="AI 工作站", version="0.1.0")

# CORS（开发时前端 5173 直连；生产走 Vite 代理则命中同源）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 任务管理器（单 worker）
tasks.manager = TaskManager(executor=tasks.execute_task)

# 路由
app.include_router(models.router)
app.include_router(tasks.router)
app.include_router(outputs.router)
app.include_router(gallery.router)
app.include_router(prompt.router)
app.include_router(voices.router)
app.include_router(novel.router)
app.include_router(common.router)
app.include_router(setup.router)
app.include_router(poses.router)


@app.get("/api/health")
def health():
    return {"status": "ok", "version": "0.1.0"}


@app.get("/api/outputs/{stamp}/{image}")
def output_file(stamp: str, image: str):
    """媒体文件服务：作品库 images/videos 分目录优先，回退 outputs 目录（历史批次）。"""
    from .works_store import get_works_store

    path = get_works_store().resolve_image(stamp, image)
    if path is None:
        raise HTTPException(404, "媒体文件不存在")
    return FileResponse(path)


@app.api_route(
    "/api/{rest:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
    include_in_schema=False,
)
def _api_not_found(rest: str):
    """兜底：/api/* 未命中任何接口时返回 JSON 404。

    静态挂载会把未命中的路径回退成 index.html，前端拿去当 JSON 解析就变成
    "接口返回空数据"，问题被藏起来；这里显式拦住，保证接口语义正确。
    """
    raise HTTPException(404, f"接口不存在：/api/{rest}")


# 静态：前端产物（生产单端口部署，可选挂载）
class _SPAStaticFiles(StaticFiles):
    """前端单页应用静态服务：未命中的非 API 路径回退到 index.html。

    StaticFiles(html=True) 只对目录内已存在的文件回退，/workspace/koutu 这类
    前端深链会直接 404；这里补一层回退，让深链和刷新都能进 SPA。
    """

    async def get_response(self, path: str, scope):
        clean = path.lstrip("/")
        # API / 文档路径绝不回退：否则 /api/xxx 的 404 会被吞成 index.html，
        # 前端拿到的是一段 HTML，表现为"接口没数据"而不是报错。
        if clean.startswith(("api/", "docs", "openapi", "redoc")):
            raise StarletteHTTPException(status_code=404)
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404:
                return await super().get_response("index.html", scope)
            raise


if config.FRONTEND_DIST.is_dir():
    # html=False：关掉 StaticFiles 内部的 index.html 隐式回退，回退逻辑全部交给
    # _SPAStaticFiles（否则 /api/xxx 的 404 会被内部回退吞成 index.html）。
    app.mount("/", _SPAStaticFiles(directory=str(config.FRONTEND_DIST)), name="frontend")
