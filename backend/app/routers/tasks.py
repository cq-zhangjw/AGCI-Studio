"""任务提交 / 查询 / SSE 进度接口。"""

import asyncio
import re
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from sse_starlette.sse import EventSourceResponse

from .. import config
from ..schemas import NovelDubRequest, TextToImageRequest, TextToSpeechRequest, VideoTaskRequest
from ..services import (
    h3_video_service,
    novel_service,
    qwen_service,
    tts_service,
    upscale_service,
    voice_library,
)
from .models import last_stats
from utils import paths

router = APIRouter(prefix="/api/tasks", tags=["tasks"])

# 由 main.py 注入的单例
manager = None  # type: ignore


_STAMP_RE = re.compile(r"(\d{8}_\d{6})")

# 支持参考图编辑的图像模型（FLUX.2 / FLUX.3 Klein 统一支持文生图与参考图编辑；LongCat-Image-Edit 为纯参考图编辑）
_EDITABLE_MODELS = {
    "qwen-image-2.1",
    "qwen-image-2.1-turbo",
    "qwen-image-2.1-8step",
    "flux-2-klein-9b",
    "flux-3-klein",
    "longcat-image-edit",
}
# 姿势迁移（双图：人物主体 + 姿势参考）仅放开 Qwen-Image 系列，蒸馏 Turbo/8step 同架构可走同一参考图链路
_POSE_MODELS = {"qwen-image-2.1", "qwen-image-2.1-turbo", "qwen-image-2.1-8step"}
# 图像精修（单图 + 遮罩局部重绘）同样仅放开 Qwen-Image 系列
_REFINE_MODELS = {"qwen-image-2.1", "qwen-image-2.1-turbo", "qwen-image-2.1-8step"}


def _to_web_paths(paths) -> list[str]:
    """本地绝对路径 -> /api/outputs/<stamp>/<filename> 可访问 URL。

    产物现统一收编进 db 作品库（图片在 db/images），文件服务按 stamp+filename 解析。
    """
    out = []
    for p in paths:
        s = str(p).replace("\\", "/")
        m = _STAMP_RE.search(s)
        if m:
            out.append(f"/api/outputs/{m.group(1)}/{s.rstrip('/').rsplit('/', 1)[-1]}")
        else:
            out.append(s)
    return out


def _save_upload(upload: UploadFile, task_id: str, name: str) -> Path:
    """校验并保存上传图片到 outputs/_uploads/<task_id>/。"""
    suffix = Path(upload.filename or "image.png").suffix.lower()
    if suffix not in config.ALLOWED_IMAGE_EXTS:
        raise HTTPException(status_code=400, detail={"code": "UPLOAD_INVALID", "message": f"不支持的图片格式: {suffix}"})
    dest_dir = config.UPLOAD_DIR / task_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{name}{suffix}"
    data = upload.file.read()
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=400, detail={"code": "UPLOAD_INVALID", "message": f"图片超过 {config.MAX_UPLOAD_MB}MB"})
    dest.write_bytes(data)
    return dest


def _save_media_upload(upload: UploadFile, task_id: str, name: str) -> Path:
    """校验并保存上传的参考图/参考视频到 outputs/_uploads/<task_id>/。"""
    suffix = Path(upload.filename or "video.webm").suffix.lower()
    allowed = config.ALLOWED_IMAGE_EXTS | config.ALLOWED_VIDEO_EXTS
    if suffix not in allowed:
        raise HTTPException(status_code=400, detail={"code": "UPLOAD_INVALID", "message": f"不支持的素材格式: {suffix}"})
    dest_dir = config.UPLOAD_DIR / task_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{name}{suffix}"
    data = upload.file.read()
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=400, detail={"code": "UPLOAD_INVALID", "message": f"素材超过 {config.MAX_UPLOAD_MB}MB"})
    dest.write_bytes(data)
    return dest


def _save_audio_upload(upload: UploadFile, task_id: str, name: str) -> Path:
    """校验并保存上传的参考音频（音色克隆）到 outputs/_uploads/<task_id>/。"""
    suffix = Path(upload.filename or "speech.wav").suffix.lower()
    if suffix not in config.ALLOWED_AUDIO_EXTS:
        raise HTTPException(status_code=400, detail={"code": "UPLOAD_INVALID", "message": f"不支持的音频格式: {suffix}"})
    dest_dir = config.UPLOAD_DIR / task_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{name}{suffix}"
    data = upload.file.read()
    if len(data) > config.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=400, detail={"code": "UPLOAD_INVALID", "message": f"音频超过 {config.MAX_UPLOAD_MB}MB"})
    dest.write_bytes(data)
    return dest


def _validate_video_size(width: int, height: int):
    if width < 32 or width > 1280 or height < 32 or height > 1280:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_PARAM", "message": "宽高需在 32~1280 之间（服务层自动对齐 32 的倍数）"},
        )


def _resolve_src(src_stamp: str, src_image: str) -> Path:
    """引用服务端作品文件（历史跳转带入）：db/images 优先，兼容 outputs/<stamp> 遗留。"""
    from ..works_store import get_works_store

    p = get_works_store().resolve_image(src_stamp, src_image)
    if not p or not p.is_file():
        legacy = config.OUTPUT_DIR / src_stamp / src_image
        if legacy.is_file():
            return legacy
        raise HTTPException(status_code=404, detail={"code": "SRC_NOT_FOUND", "message": f"找不到历史图片: {src_stamp}/{src_image}"})
    return p


def _resolve_pose_ref(name: str) -> Path:
    """解析姿势库选图文件名到本地大图，拒绝路径穿越。"""
    name = (name or "").strip()
    if not re.match(r"^[A-Za-z0-9_.-]+\.(png|jpg|jpeg|webp|bmp)$", name, re.IGNORECASE):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "非法姿势图文件名"})
    p = paths.REF_POSE_DIR / name
    if not p.is_file():
        raise HTTPException(status_code=404, detail={"code": "POSE_NOT_FOUND", "message": f"姿势图不存在: {name}"})
    return p


def _check_size(width: int, height: int):
    if width * height > config.MAX_TASK_PIXELS:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_PARAM", "message": f"生成面积 {width}x{height} 超过上限（防 OOM），请降低尺寸"},
        )


# ---------------- 提交 ----------------
@router.post("/text-to-image")
def submit_text_to_image(req: TextToImageRequest):
    if req.width > 4096 or req.height > 4096:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_PARAM", "message": f"生成尺寸 {req.width}x{req.height} 超出该模型上限（≤4096），请降低尺寸"},
        )
    if req.width * req.height > config.MAX_TASK_PIXELS:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_PARAM", "message": f"生成面积 {req.width}x{req.height} 超过上限（防 OOM），请降低尺寸"},
        )
    # 目标宽高不强制对齐 16/32：底层由 plan_generation_size 归一到合规生成尺寸，产出后缩回目标尺寸。
    payload = req.model_dump()
    payload["original_prompt"] = req.prompt
    payload["optimized_prompt"] = ""
    task = manager.submit("text-to-image", payload)
    return {"task_id": task.id, "status": task.status}


@router.post("/edit")
async def submit_edit(
    prompt: str = Form(..., min_length=1, max_length=4000),
    image: Optional[UploadFile] = File(None),
    images: Optional[List[UploadFile]] = File(None),  # 多图融合（多张上传）
    src_stamp: Optional[str] = Form(None),
    src_image: Optional[str] = Form(None),
    src_images: Optional[str] = Form(None),  # 多图融合历史重新提交：逗号分隔的文件名列表（配合 src_stamp）
    mark: Optional[UploadFile] = File(None),
    mask: Optional[UploadFile] = File(None),
    annotation_style: str = Form("circle"),
    num_inference_steps: int = Form(24),
    seed: Optional[int] = Form(None),
    composite: bool = Form(True),
    feather: int = Form(20),
    model: str = Form("qwen-image-2.1"),
    mode: str = Form("edit"),  # edit = 全图/多图编辑；refine = 图像精修；pose = 姿势迁移
    marks: Optional[str] = Form(None),  # 精修标注存档（JSON：user + marks[]），随产物落盘供历史复原
    width: Optional[int] = Form(None),
    height: Optional[int] = Form(None),
    use_pe: bool = Form(False),  # pose 模式：生成前是否先用 PE-I2I 增强提示词
    pose_ref: Optional[str] = Form(None),  # pose 模式：姿势库选图文件名（与上传姿势图二选一）
):
    is_pose = mode == "pose"
    if is_pose and model not in _POSE_MODELS:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "姿势迁移仅支持 Qwen-Image 系列模型"})
    if mode == "refine" and model not in _REFINE_MODELS:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "图像精修仅支持 Qwen-Image 系列模型"})
    if model not in _EDITABLE_MODELS:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": f"不支持的模型: {model}"})
    if (width is None) != (height is None):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "width 与 height 必须同时指定"})
    if width is not None:
        limit_dim = 4096
        for v, name in ((width, "width"), (height, "height")):
            if v < 64 or v > limit_dim:
                raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": f"{name} 需在 64~{limit_dim} 之间"})
            if v % 16 != 0:
                raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": f"{name} 需为 16 的倍数（当前 {v}）"})
    has_single = image is not None or (src_stamp and src_image)
    multi = [f for f in (images or []) if f is not None]
    # 多图服务端引用（融合历史重新提交）：从历史批次目录解析素材文件
    src_list = [s.strip() for s in (src_images or "").split(",") if s.strip()]
    if src_list and not src_stamp:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "多图引用需要 src_stamp"})
    if is_pose:
        if not src_list and not has_single:
            raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "需要上传人物主体图"})
        if not src_list and not pose_ref and not multi:
            raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "需要选择或上传姿势参考图"})
    elif not has_single and not multi and not src_list:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "需要上传图片或指定 src_stamp/src_image"})
    # 先落盘上传文件，再提交任务（避免 worker 竞态读到未写入的文件路径）
    pre_task = manager.pre_register("edit")
    try:
        if is_pose:
            if src_list:
                # 历史批次重新提交：人物 / 姿势两张素材均为服务端引用
                image_paths = [_resolve_src(src_stamp, s) for s in src_list]
            else:
                # 人物主体图：上传 或 历史引用；姿势参考图：姿势库选图优先，其次上传
                person_path: Optional[Path] = (
                    _save_upload(image, pre_task.id, "person") if image
                    else _resolve_src(src_stamp, src_image) if src_stamp and src_image
                    else None
                )
                if pose_ref:
                    pose_path = _resolve_pose_ref(pose_ref)
                else:
                    pose_path = _save_upload(multi[0], pre_task.id, "pose")
                if person_path is None:
                    raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "需要上传人物主体图"})
                image_paths = [person_path, pose_path]
            payload = {
                "prompt": prompt,
                "original_prompt": prompt,
                "optimized_prompt": "",
                "use_pe": bool(use_pe),
                "model": model,
                "mode": "pose",
                "marks": marks,
                "annotation_style": annotation_style,
                "num_inference_steps": num_inference_steps,
                "seed": seed,
                "composite": composite,
                "feather": feather,
                "width": width,
                "height": height,
                "_image_paths": [str(p) for p in image_paths],
            }
            task = manager.submit("edit", payload, task_id=pre_task.id)
            return {"task_id": task.id, "status": task.status}
        if src_list:
            # 融合历史引用：直接使用服务端素材文件，不重复落盘
            image_paths = [_resolve_src(src_stamp, s) for s in src_list]
            mark_path = mask_path = None
        elif multi:
            image_paths = [_save_upload(f, pre_task.id, f"img{i}") for i, f in enumerate(multi)]
            mark_path = mask_path = None
        else:
            image_paths = []
            image_path = _save_upload(image, pre_task.id, "image") if image else _resolve_src(src_stamp, src_image)
            mark_path = _save_upload(mark, pre_task.id, "mark") if mark else None
            mask_path = _save_upload(mask, pre_task.id, "mask") if mask else None
        payload = {
            "prompt": prompt,
            "model": model,
            "mode": mode,
            "marks": marks,
            "annotation_style": annotation_style,
            "num_inference_steps": num_inference_steps,
            "seed": seed,
            "composite": composite,
            "feather": feather,
            "use_pe": bool(use_pe),
            "width": width,
            "height": height,
        }
        if src_list or multi:
            payload["_image_paths"] = [str(p) for p in image_paths]
        else:
            payload["_image_path"] = str(image_path)
            payload["_mark_path"] = str(mark_path) if mark_path else None
            payload["_mask_path"] = str(mask_path) if mask_path else None
        task = manager.submit(
            "edit",
            payload,
            task_id=pre_task.id,
        )
    except Exception:
        # 提交失败时清理占位任务，避免 queued 残留卡住前端"任务执行中"
        manager.drop(pre_task.id)
        raise
    return {"task_id": task.id, "status": task.status}


_KOUTU_DEFAULT_PROMPT = "主体完整居中，纯白背景，边缘干净，无投影与杂色，商品摄影"


@router.post("/koutu")
async def submit_koutu(
    prompt: str = Form("", max_length=4000),
    image: Optional[UploadFile] = File(None),
    src_stamp: Optional[str] = Form(None),
    src_image: Optional[str] = Form(None),
    mark: Optional[UploadFile] = File(None),
    annotation_style: str = Form("circle"),
    num_inference_steps: int = Form(20),
    seed: Optional[int] = Form(None),
    marks: Optional[str] = Form(None),
    cutout_thresh: int = Form(16),
    cutout_feather: float = Form(2.0),
    model: str = Form("qwen-image-2.1-koutu"),
    width: Optional[int] = Form(None),
    height: Optional[int] = Form(None),
):
    """抠图模式：Qwen-Image-2.1（20 步）+ koutu LoRA 重绘白底素材并转透明 PNG。"""
    if image is None and not (src_stamp and src_image):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "需要上传图片或指定 src_stamp/src_image"})
    if (width is None) != (height is None):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "width 与 height 必须同时指定"})
    if width is not None:
        for v, name in ((width, "width"), (height, "height")):
            if v < 64 or v > 4096:
                raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": f"{name} 需在 64~4096 之间"})
            if v % 16 != 0:
                raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": f"{name} 需为 16 的倍数（当前 {v}）"})
    pre_task = manager.pre_register("koutu")
    try:
        image_path = _save_upload(image, pre_task.id, "image") if image else _resolve_src(src_stamp, src_image)
        mark_path = _save_upload(mark, pre_task.id, "mark") if mark else None
        payload = {
            "prompt": (prompt or "").strip() or _KOUTU_DEFAULT_PROMPT,
            "model": model,
            "mode": "koutu",
            "marks": marks,
            "annotation_style": annotation_style,
            "num_inference_steps": num_inference_steps,
            "seed": seed,
            "width": width,
            "height": height,
            "cutout_thresh": cutout_thresh,
            "cutout_feather": cutout_feather,
            "_image_path": str(image_path),
            "_mark_path": str(mark_path) if mark_path else None,
            "_mask_path": None,
        }
        task = manager.submit("koutu", payload, task_id=pre_task.id)
    except Exception:
        manager.drop(pre_task.id)
        raise
    return {"task_id": task.id, "status": task.status}


@router.post("/outpaint")
async def submit_outpaint(
    image: Optional[UploadFile] = File(None),
    src_stamp: Optional[str] = Form(None),
    src_image: Optional[str] = Form(None),
    prompt: str = Form("", max_length=4000),
    target_ratio: str = Form("16:9"),
    direction: str = Form("right"),
    fill: str = Form("edge"),
    num_inference_steps: int = Form(20),
    seed: Optional[int] = Form(None),
):
    if target_ratio not in ("16:9", "9:16", "1:1", "4:3", "3:4"):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": f"不支持的目标比例: {target_ratio}"})
    if direction not in ("left", "right", "up", "down", "all"):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": f"不支持的方向: {direction}"})
    if image is None and not (src_stamp and src_image):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "需要上传图片或指定 src_stamp/src_image"})
    pre_task = manager.pre_register("outpaint")
    try:
        image_path = _save_upload(image, pre_task.id, "image") if image else _resolve_src(src_stamp, src_image)
        task = manager.submit(
            "outpaint",
            {
                "prompt": prompt,
                "target_ratio": target_ratio,
                "direction": direction,
                "fill": fill,
                "num_inference_steps": num_inference_steps,
                "seed": seed,
                "_image_path": str(image_path),
            },
            task_id=pre_task.id,
        )
    except Exception:
        manager.drop(pre_task.id)
        raise
    return {"task_id": task.id, "status": task.status}


@router.post("/upscale")
async def submit_upscale(
    image: Optional[UploadFile] = File(None),
    src_stamp: Optional[str] = Form(None),
    src_image: Optional[str] = Form(None),
    engine: str = Form("realesrgan"),
    scale: int = Form(2),
    creativity: int = Form(4),
):
    if engine not in ("realesrgan", "kandinsky"):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": f"不支持的放大引擎: {engine}"})
    if engine == "realesrgan" and scale not in (2, 3, 4):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "Real-ESRGAN 倍数仅支持 2/3/4"})
    if engine == "kandinsky" and scale not in (1, 2, 4):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "Kandinsky ImageSR 倍数仅支持 1/2/4"})
    if not (0 <= creativity <= 8):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "creativity 取值范围 0~8"})
    if image is None and not (src_stamp and src_image):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "需要上传图片或指定 src_stamp/src_image"})
    pre_task = manager.pre_register("upscale")
    try:
        image_path = _save_upload(image, pre_task.id, "image") if image else _resolve_src(src_stamp, src_image)
        payload = {
            "engine": engine,
            "scale": scale,
            "creativity": creativity,
            "_image_path": str(image_path),
        }
        task = manager.submit(
            "upscale",
            payload,
            task_id=pre_task.id,
        )
    except Exception:
        manager.drop(pre_task.id)
        raise
    return {"task_id": task.id, "status": task.status}


# ---------------- 视频任务 ----------------
@router.post("/text-to-video")
def submit_text_to_video(req: VideoTaskRequest):
    """文生视频（H3 t2va）。"""
    _validate_video_size(req.width, req.height)
    task = manager.submit("text-to-video", req.model_dump())
    return {"task_id": task.id, "status": task.status}


@router.post("/image-to-video")
async def submit_image_to_video(
    prompt: str = Form(..., min_length=1, max_length=12000),
    prompt_en: Optional[str] = Form(None),
    image: Optional[UploadFile] = File(None),  # 首帧参考图
    last_image: Optional[UploadFile] = File(None),  # 尾帧参考图（可选）
    src_stamp: Optional[str] = Form(None),
    src_image: Optional[str] = Form(None),
    src_last_image: Optional[str] = Form(None),
    width: int = Form(640),
    height: int = Form(384),
    frames: int = Form(56),
    seconds: Optional[float] = Form(None),
    steps: int = Form(50),
    seed: Optional[int] = Form(None),
    category: Optional[str] = Form(None),
):
    """参考图生视频（H3 fl2va，首帧 / 首尾帧）。"""
    _validate_video_size(width, height)
    if image is None and not (src_stamp and src_image):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "需要上传首帧参考图或指定 src_stamp/src_image"})

    pre_task = manager.pre_register("image-to-video")
    try:
        image_path = (
            _save_upload(image, pre_task.id, "image")
            if image
            else _resolve_src(src_stamp, src_image)
        )
        last_path: Optional[Path] = None
        if last_image is not None:
            last_path = _save_upload(last_image, pre_task.id, "last_image")
        elif src_last_image and src_stamp:
            last_path = _resolve_src(src_stamp, src_last_image)

        payload = {
            "prompt": prompt,
            "prompt_en": prompt_en,
            "model": "h3-minimax-h3",
            "category": category,
            "width": width,
            "height": height,
            "frames": frames,
            "seconds": seconds,
            "steps": steps,
            "seed": seed,
            "_image_path": str(image_path),
            "_last_image_path": str(last_path) if last_path else None,
        }
        task = manager.submit("image-to-video", payload, task_id=pre_task.id)
    except Exception:
        manager.drop(pre_task.id)
        raise
    return {"task_id": task.id, "status": task.status}


@router.post("/video-motion")
async def submit_video_motion(
    prompt: str = Form(..., min_length=1, max_length=12000),
    reference_video: Optional[UploadFile] = File(None),
    width: int = Form(640),
    height: int = Form(384),
    frames: int = Form(56),
    steps: int = Form(50),
    seed: Optional[int] = Form(None),
    category: Optional[str] = Form(None),
):
    """视频动作迁移（H3 ref2va + --reference-video，预留联调）。"""
    _validate_video_size(width, height)
    if reference_video is None:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "需要上传参考视频"})
    pre_task = manager.pre_register("video-motion")
    try:
        ref_path = _save_media_upload(reference_video, pre_task.id, "reference_video")
        payload = {
            "prompt": prompt,
            "model": "h3-minimax-h3",
            "category": category,
            "width": width,
            "height": height,
            "frames": frames,
            "steps": steps,
            "seed": seed,
            "_reference_video_path": str(ref_path),
        }
        task = manager.submit("video-motion", payload, task_id=pre_task.id)
    except Exception:
        manager.drop(pre_task.id)
        raise
    return {"task_id": task.id, "status": task.status}


@router.post("/video-upscale")
async def submit_video_upscale(
    reference_video: Optional[UploadFile] = File(None),
    scale: int = Form(2),
):
    """视频超分放大（引擎待接入，本期占位）。"""
    raise HTTPException(
        status_code=501,
        detail={"code": "NOT_IMPLEMENTED", "message": "视频超分放大引擎待接入，敬请期待"},
    )


# ---------------- 音频创作（Qwen3-TTS qwentts.cpp） ----------------
@router.post("/text-to-speech")
def submit_text_to_speech(req: TextToSpeechRequest):
    """文本朗读：预设音色（CustomVoice --speaker）或「我的音色」（base --ref-wav）。"""
    payload = req.model_dump()
    if req.voice_id:
        snap = voice_library.get_voice_library().snapshot_path(req.voice_id)
        if not snap:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "我的音色不存在或已删除"})
        payload["_ref_wav_path"] = str(snap)
        payload["speaker"] = None
    elif not (req.speaker or "").strip():
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "请选择预设音色"})
    task = manager.submit("text-to-speech", payload)
    return {"task_id": task.id, "status": task.status}


@router.post("/voice-design")
def submit_voice_design(req: TextToSpeechRequest):
    """音色设计（VoiceDesign，按描述生成新音色）。"""
    if not (req.instruct or "").strip():
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "请填写音色描述"})
    task = manager.submit("voice-design", req.model_dump())
    return {"task_id": task.id, "status": task.status}


@router.post("/voice-clone")
async def submit_voice_clone(
    prompt: str = Form(..., min_length=1, max_length=2000),
    ref_wav: Optional[UploadFile] = File(None),
    src_stamp: Optional[str] = Form(None),
    src_image: Optional[str] = Form(None),
    ref_text: Optional[str] = Form(None),
    lang: str = Form("chinese"),
    temp: float = Form(0.7),
    seed: Optional[int] = Form(None),
    top_k: int = Form(50),
    top_p: float = Form(1.0),
    rep_pen: float = Form(1.05),
    category: str = Form("work"),
):
    """音色克隆（Base + --ref-wav，可选逐字稿）。"""
    if ref_wav is None and not (src_stamp and src_image):
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "需要上传参考音频或指定历史参考"})

    pre_task = manager.pre_register("voice-clone")
    try:
        ref_path = (
            _save_audio_upload(ref_wav, pre_task.id, "ref_wav")
            if ref_wav
            else _resolve_src(src_stamp, src_image)
        )
        ref_text_path: Optional[Path] = None
        if (ref_text or "").strip():
            text_dir = config.UPLOAD_DIR / pre_task.id
            text_dir.mkdir(parents=True, exist_ok=True)
            ref_text_path = text_dir / "ref_text.txt"
            ref_text_path.write_text(ref_text.strip(), encoding="utf-8")

        payload = {
            "prompt": prompt,
            "model": "qwen3-tts",
            "category": category,
            "lang": lang,
            "speaker": None,
            "instruct": None,
            "temp": temp,
            "seed": seed,
            "top_k": top_k,
            "top_p": top_p,
            "rep_pen": rep_pen,
            "_ref_wav_path": str(ref_path),
            "_ref_text_path": str(ref_text_path) if ref_text_path else None,
        }
        task = manager.submit("voice-clone", payload, task_id=pre_task.id)
    except Exception:
        manager.drop(pre_task.id)
        raise
    return {"task_id": task.id, "status": task.status}


@router.post("/novel-dub")
def submit_novel_dub(req: NovelDubRequest):
    """小说配音（兼容入口，实际逻辑在 /api/novel/dub）。"""
    from .novel import submit_dub

    return submit_dub(req)


# ---------------- 查询 / SSE ----------------
@router.get("")
def list_tasks(limit: int = Query(20, ge=1, le=500)):
    tasks = manager.list_recent(limit)
    result = []
    for t in tasks:
        d = t.to_detail().model_dump()
        d["outputs"] = _to_web_paths(t.outputs)
        result.append(d)
    return {"tasks": result}


@router.get("/{task_id}")
def get_task(task_id: str):
    task = manager.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail={"code": "TASK_NOT_FOUND", "message": f"任务不存在: {task_id}"})
    d = task.to_detail().model_dump()
    d["outputs"] = _to_web_paths(task.outputs)
    return d


@router.delete("/{task_id}")
def delete_task(task_id: str):
    """删除任务：运行中先打断（取消）再删除，终态直接删除（docs/41）。"""
    deleted = manager.delete(task_id)
    if not deleted:
        raise HTTPException(status_code=404, detail={"code": "TASK_NOT_FOUND", "message": f"任务不存在: {task_id}"})
    return {"ok": True, "task_id": task_id}


@router.get("/{task_id}/events")
async def task_events(task_id: str):
    task = manager.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail={"code": "TASK_NOT_FOUND", "message": f"任务不存在: {task_id}"})

    async def event_gen():
        last_version = -1
        while True:
            t = manager.get(task_id)
            if t is None:
                yield {"event": "done", "data": '{"task_id": "%s"}' % task_id}
                break
            if t.version != last_version:
                last_version = t.version
                d = t.to_detail().model_dump()
                if t.status in ("queued", "running"):
                    import json as _json

                    progress = t.progress
                    preview_url = ""
                    if progress.preview_url:
                        converted = _to_web_paths([progress.preview_url])
                        if converted:
                            preview_url = converted[0]
                    yield {
                        "event": "progress",
                        "data": _json.dumps(
                            {
                                "step": progress.step,
                                "total": progress.total,
                                "percent": progress.percent,
                                "phase": progress.phase,
                                "status": t.status,
                                "preview_url": preview_url or None,
                            },
                            ensure_ascii=False,
                        ),
                    }
                elif t.status in ("succeeded", "failed", "cancelled"):
                    import json

                    yield {
                        "event": "status",
                        "data": json.dumps(
                            {
                                "status": t.status,
                                "outputs": _to_web_paths(t.outputs),
                                "elapsed_seconds": t.elapsed_seconds,
                                "steps_per_second": t.steps_per_second,
                                "model_load_seconds": t.model_load_seconds,
                                "error": t.error,
                            },
                            ensure_ascii=False,
                        ),
                    }
                    # 回写最近统计
                    last_stats.update(
                        {
                            "elapsed_seconds": t.elapsed_seconds,
                            "steps_per_second": t.steps_per_second,
                            "model_load_seconds": t.model_load_seconds,
                        }
                    )
                    yield {"event": "done", "data": '{"task_id": "%s"}' % task_id}
                    break
            await asyncio.sleep(0.5)

    return EventSourceResponse(event_gen())


# ---------------- 执行器（worker 调用） ----------------
def execute_task(task) -> list[Path]:
    """TaskManager worker 的 executor：按任务类型分发到 CLI 子进程 service。

    stdio 版推理均走外部 CLI 子进程，不驻留进程内 CUDA 上下文，
    无需在不同模型之间做显存卸载切换。
    """
    if task.type == "text-to-image":
        qwen_service.unload()
        return qwen_service.text_to_image(task)
    if task.type == "edit":
        qwen_service.unload()
        return qwen_service.edit_image(
            task,
            Path(task.payload["_image_path"]) if task.payload.get("_image_path") else None,
            Path(task.payload["_mark_path"]) if task.payload.get("_mark_path") else None,
            Path(task.payload["_mask_path"]) if task.payload.get("_mask_path") else None,
        )
    if task.type == "koutu":
        qwen_service.unload()
        return qwen_service.koutu(
            task,
            Path(task.payload["_image_path"]),
            Path(task.payload["_mark_path"]) if task.payload.get("_mark_path") else None,
        )
    if task.type == "outpaint":
        return qwen_service.outpaint(task, Path(task.payload["_image_path"]))
    if task.type == "upscale":
        if task.payload.get("engine") == "kandinsky":
            return upscale_service.upscale_image_kandinsky(task, Path(task.payload["_image_path"]))
        return upscale_service.upscale_image_realesrgan(task, Path(task.payload["_image_path"]))
    if task.type == "text-to-video":
        return h3_video_service.generate(task, "t2va")
    if task.type == "image-to-video":
        return h3_video_service.generate(task, "fl2va")
    if task.type == "video-motion":
        return h3_video_service.generate(task, "ref2va")
    if task.type == "text-to-speech":
        if task.payload.get("_ref_wav_path"):
            return tts_service.generate(task, "clone")
        return tts_service.generate(task, "preset")
    if task.type == "voice-design":
        return tts_service.generate(task, "design")
    if task.type == "voice-clone":
        return tts_service.generate(task, "clone")
    if task.type == "novel-dub":
        return novel_service.synthesize(task)
    raise ValueError(f"未知任务类型: {task.type}")
