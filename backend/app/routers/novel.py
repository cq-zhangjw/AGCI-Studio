"""小说配音接口：角色分析 / 小说拆解 / 试听 / 一键配音 / 预设参数。

设计口径见 docs/64-小说配音设计与实现.md。
分析与拆解是同步接口（交互式准备动作，不进队列）；试听与配音走现有任务队列。
"""

from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException

from .. import config
from ..schemas import (
    NovelAnalyzeRequest,
    NovelDubRequest,
    NovelPreviewRequest,
    NovelSplitRequest,
)
from ..services import novel_service, voice_library
from . import tasks as tasks_router

router = APIRouter(prefix="/api/novel", tags=["novel"])


def _manager():
    """取 main.py 注入到 tasks 路由的 TaskManager 单例。"""
    mgr = getattr(tasks_router, "manager", None)
    if mgr is None:
        raise HTTPException(status_code=503, detail={"code": "NOT_READY", "message": "任务管理器未就绪"})
    return mgr

# 预设音色的中文说明（前端展示/试听文案用")
SPEAKER_LABELS: Dict[str, str] = {
    "ono_anna": "女声·默认（中文）",
    "serena": "女声·温和",
    "vivian": "英文女声",
    "uncle_fu": "男声·沉稳",
    "ryan": "男声·年轻",
    "aiden": "男声·清亮",
    "sohee": "韩系女声",
    "eric": "四川话男声",
    "dylan": "北京话男声",
}


@router.get("/presets")
def get_presets() -> Dict[str, Any]:
    """预设音色 / 语言 / 默认参数（前端避免硬编码）。"""
    return {
        "speakers": [{"value": s, "label": SPEAKER_LABELS.get(s, s)} for s in config.TTS_SPEAKERS],
        "langs": config.TTS_LANGS,
        "defaults": {
            "max_chars": novel_service.DEFAULT_SEGMENT_CHARS,
            "segment_char_limit": novel_service.MAX_SEGMENT_CHARS,
            "pause_ms": 350,
            "chapter_pause_ms": 900,
            "batch_size": 12,
        },
    }


@router.post("/analyze")
def analyze(req: NovelAnalyzeRequest) -> Dict[str, Any]:
    """角色分析：返回角色表 + 自动音色分配 + warnings。"""
    try:
        return novel_service.analyze_characters(
            req.text,
            max_chars=req.max_chars,
            temperature=req.temperature,
            character_hint=req.character_hint,
            include_narrator=req.include_narrator,
            voice_strategy=req.voice_strategy,
            lang=req.lang,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": str(exc)})
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail={"code": "ANALYZE_FAILED", "message": f"角色分析失败: {exc}"})


@router.post("/split")
def split(req: NovelSplitRequest) -> Dict[str, Any]:
    """小说拆解：规则切句 + 说话人判定，返回分段表。"""
    try:
        return novel_service.split_script(
            req.text,
            [c.model_dump() for c in req.characters],
            unit=req.unit,
            max_chars=req.max_chars,
            keep_quotes=req.keep_quotes,
            drop_narration=req.drop_narration,
            merge_same_speaker=req.merge_same_speaker,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": str(exc)})
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail={"code": "SPLIT_FAILED", "message": f"拆解失败: {exc}"})


@router.post("/preview")
def preview(req: NovelPreviewRequest) -> Dict[str, Any]:
    """单段试听：复用 text-to-speech / voice-design / voice-clone 任务。"""
    text = (req.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "试听文本不能为空"})
    voice = req.voice
    base = {
        "prompt": text,
        "model": "qwen3-tts",
        "category": "work",
        "lang": voice.lang or "chinese",
        "temp": req.temp,
        "seed": req.seed,
        "top_k": req.top_k,
        "top_p": req.top_p,
        "rep_pen": req.rep_pen,
    }
    try:
        if voice.mode == "design":
            instruct = (voice.instruct or "").strip()
            if not instruct:
                raise HTTPException(
                    status_code=400, detail={"code": "INVALID_PARAM", "message": "音色描述为空，无法试听"}
                )
            task = _manager().submit("voice-design", {**base, "instruct": instruct, "speaker": None})
        elif voice.mode == "clone":
            vid = (voice.voice_id or "").strip()
            snap = voice_library.get_voice_library().snapshot_path(vid) if vid else None
            if not snap:
                raise HTTPException(
                    status_code=404, detail={"code": "NOT_FOUND", "message": "我的音色不存在，请重新选择"}
                )
            task = _manager().submit(
                "voice-clone",
                {**base, "speaker": None, "instruct": None, "_ref_wav_path": str(snap)},
            )
        else:
            speaker = (voice.speaker or "").strip()
            if not speaker:
                raise HTTPException(
                    status_code=400, detail={"code": "INVALID_PARAM", "message": "未选择预设音色，无法试听"}
                )
            task = _manager().submit("text-to-speech", {**base, "speaker": speaker, "instruct": None})
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail={"code": "PREVIEW_FAILED", "message": f"试听失败: {exc}"})
    return {"task_id": task.id, "status": task.status}


@router.post("/dub")
def submit_dub(req: NovelDubRequest) -> Dict[str, Any]:
    """提交一键配音任务（进队列，单 worker 串行执行）。"""
    if not req.segments:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "分段表为空"})
    if not req.characters:
        raise HTTPException(status_code=400, detail={"code": "INVALID_PARAM", "message": "角色表为空"})

    payload = {
        "title": req.title,
        "characters": [c.model_dump() for c in req.characters],
        "segments": [s.model_dump() for s in req.segments],
        "settings": req.settings.model_dump(),
        "model": "qwen3-tts",
        "category": req.settings.category,
        # 任务卡片的简短提示（作品库 prompt 字段）
        "prompt": f"[小说配音] {req.title} · {len(req.segments)} 段",
    }
    task = _manager().submit("novel-dub", payload)
    return {"task_id": task.id, "status": task.status}


@router.post("/estimate")
def estimate(req: NovelDubRequest) -> Dict[str, Any]:
    """预估时长与批次数（前端提交前展示）。"""
    total_chars = sum(len((s.text or "").strip()) for s in req.segments)
    return {
        "total_chars": total_chars,
        "segment_count": len(req.segments),
        **novel_service.estimate_task(total_chars, len(req.segments), req.settings.batch_size),
    }
