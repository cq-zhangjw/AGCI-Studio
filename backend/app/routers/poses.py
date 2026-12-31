# -*- coding: utf-8 -*-
"""姿势迁移 · 姿势库静态资源接口。

姿势库目录：``resources/ref_poses/``（大图）+ ``resources/ref_poses/thumbs/``（网格缩略图）。
前端选图网格用缩略图；推理时后端按文件名解析到本地大图作为参考图。

路由：
    GET /api/poses?group=<前缀>   清单：{name, thumb_url, group}
    GET /api/poses/thumb/{name}  缩略图
    GET /api/poses/{name}        大图（兜底预览 / 历史回显）
"""

import re
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from utils import paths

router = APIRouter(prefix="/api/poses", tags=["poses"])

_IMG_RE = re.compile(r"^[A-Za-z0-9_.-]+\.(png|jpg|jpeg|webp|bmp)$", re.IGNORECASE)


def _safe_name(name: str) -> Path:
    """校验文件名并解析到姿势库目录，拒绝路径穿越。"""
    if not _IMG_RE.match(name) or name in (".", ".."):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "非法姿势图文件名"})
    return paths.REF_POSE_DIR / name


def _resolve_thumb(name: str) -> Optional[Path]:
    """按文件名主干（去扩展名）在 thumbs 目录匹配缩略图。

    大图目录与缩略图目录扩展名可能不一致（大图 .png、缩略图 .jpg），
    因此不能直接拼原名，需按主干在各扩展名间兜底查找。
    """
    tdir = paths.REF_POSE_DIR / "thumbs"
    if not tdir.is_dir():
        return None
    stem = Path(name).stem
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
        cand = tdir / f"{stem}{ext}"
        if cand.is_file():
            return cand
    orig = tdir / name
    return orig if orig.is_file() else None


def _group_of(name: str) -> str:
    # 文件名形如 full_sexy_P001_diag.png / pair60_P002_front.png，分类前缀取 _P 编号之前
    base = name.rsplit(".", 1)[0]
    if "_P" in base:
        return base.split("_P")[0]
    return "other"


@router.get("")
def list_poses(group: Optional[str] = Query(None, description="按分类前缀过滤")):
    """姿势库清单（按文件名排序）。"""
    d = paths.REF_POSE_DIR
    if not d.is_dir():
        return {"poses": []}
    names = sorted(
        p.name for p in d.iterdir()
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
    )
    if group:
        names = [n for n in names if _group_of(n) == group]
    return {
        "poses": [
            {"name": n, "group": _group_of(n), "thumb_url": f"/api/poses/thumb/{n}"}
            for n in names
        ]
    }


@router.get("/thumb/{name}")
def pose_thumb(name: str):
    """网格缩略图；缩略图缺失时回退大图。"""
    _safe_name(name)
    thumb = _resolve_thumb(name)
    if thumb is not None:
        return FileResponse(thumb)
    big = _safe_name(name)
    if big.is_file():
        return FileResponse(big)
    raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "姿势图不存在"})


@router.get("/{name}")
def pose_image(name: str):
    """大图（兜底预览）。"""
    big = _safe_name(name)
    if not big.is_file():
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "姿势图不存在"})
    return FileResponse(big)
