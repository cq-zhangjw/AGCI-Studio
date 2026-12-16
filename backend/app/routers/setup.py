"""一键环境配置接口：就位检查 / 后台安装 / 安装进度查询。"""

from fastapi import APIRouter, HTTPException, Query

from ..services import setup_service

router = APIRouter(prefix="/api/setup", tags=["setup"])


@router.get("/check")
def check(key: str = Query(..., description="配置分组（模型 ID 或 video/audio/upscale/llm/decide）")):
    """检查单个分组的 CLI 与模型就位情况。"""
    try:
        return setup_service.check(key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail={"code": "SETUP_GROUP_NOT_FOUND", "message": str(exc)})


@router.get("/status")
def status_all():
    """全部分组就位状态。"""
    return {"groups": setup_service.status_all()}


@router.post("/install")
def install(payload: dict):
    """启动一个分组的后台安装任务（modelscope 下载补齐 CLI / 模型）。"""
    key = (payload or {}).get("key")
    if not key:
        raise HTTPException(status_code=400, detail={"code": "SETUP_KEY_REQUIRED", "message": "缺少配置分组 key"})
    try:
        install_id = setup_service.start_install(key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail={"code": "SETUP_GROUP_NOT_FOUND", "message": str(exc)})
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail={"code": "SETUP_INSTALL_FAILED", "message": str(exc)})
    return {"install_id": install_id}


@router.get("/install/{install_id}")
def install_status(install_id: str):
    """查询安装任务状态、阶段与日志。"""
    rec = setup_service.get_install(install_id)
    if rec is None:
        raise HTTPException(status_code=404, detail={"code": "SETUP_INSTALL_NOT_FOUND", "message": "安装任务不存在"})
    return rec
