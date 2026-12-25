"""模型 / 运行状态接口。"""

from fastapi import APIRouter, Query

from .. import config
from ..db_store import get_store
from ..services import qwen_service, setup_service
from utils import paths, system_info

router = APIRouter(prefix="/api/models", tags=["models"])

# 最近一次推理统计（service 写回，供前端展示）
last_stats: dict = {
    "elapsed_seconds": None,
    "steps_per_second": None,
    "model_load_seconds": None,
}


@router.get("")
def get_models():
    # 推理走 CLI 子进程，不驻留进程内 CUDA 上下文；GPU 显存/利用率由 nvidia-smi 采集，
    # CPU / 内存由 psutil 采集，全部兜底不抛异常。
    sys_info = system_info.system_info()
    gpu = sys_info["gpu"]
    cpu = sys_info["cpu"]
    memory = sys_info["memory"]

    models = []
    configs = paths.image_model_configs()
    for mid in configs.keys():
        # hidden: true 的模型只服务专属工作台（如抠图），不进通用模型下拉
        if (configs.get(mid) or {}).get("hidden"):
            continue
        meta = paths.image_model_meta(mid)
        loaded = qwen_service.is_loaded(mid)
        try:
            ready = setup_service.check(mid)["ready"]
        except Exception:  # noqa: BLE001 —— 检查异常时按未就绪兜底
            ready = False
        models.append(
            {
                "id": mid,
                "name": meta["label"],
                "steps": meta["steps"],
                "cfg": meta["cfg"],
                "status": "loaded" if loaded else "ready",
                "loaded": loaded,
                "ready": ready,
                "install_key": mid,
                "load_seconds": None,
            }
        )

    return {
        "models": models,
        "gpu": gpu,
        "cpu": cpu,
        "memory": memory,
        "last_stats": last_stats,
        "config": {
            "output_dir": str(config.OUTPUT_DIR),
            "max_upload_mb": config.MAX_UPLOAD_MB,
        },
        "paths_check": paths.health_check(),
    }


@router.get("/stats")
def get_stats(limit: int = Query(50, ge=1, le=200)):
    """推理统计历史（moofile 持久化）。"""
    try:
        rows = get_store().recent_stats(limit=limit)
    except Exception:  # noqa: BLE001
        rows = []
    return {"stats": rows}
