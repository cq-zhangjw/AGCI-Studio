"""共通接口：同步图像生成 + OpenAI 兼容多模态问答（支持非流式 / SSE 流式）。

与 `/api/tasks` 的异步任务队列不同，本模块端点在请求线程内同步完成推理，
直接返回图片访问地址或对话文本，便于脚本 / 第三方 / OpenAI 兼容客户端调用。

路由：
    GET  /api/common/ai_image                     指定提示词生成
    GET  /api/common/random_image                 LLM 随机生成提示词后再出图
    POST /v1/llm                                  OpenAI 兼容多模态问答（默认非流式，stream=true 走 SSE）
    POST /api/common/llm                          同上别名
"""

import asyncio
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any, List, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from .. import config
from ..services import llm_service, qwen_service, vlm_service
from ..task_manager import TaskInfo
from utils import paths, categories

router = APIRouter(tags=["common"])

_STAMP_RE = re.compile(r"(\d{8}_\d{6})")
_MAX_SIDE = 4096

# 合法分类集合（单一事实源 config/categories.json；供本模块校验复用）
CATEGORIES = sorted(categories.keys())


# --------------------------------------------------------------------------- #
# 内部工具
# --------------------------------------------------------------------------- #
def _valid_models() -> set:
    return set(paths.image_model_configs().keys())


def _check_size(width: int, height: int) -> None:
    if not (32 <= width <= _MAX_SIDE and 32 <= height <= _MAX_SIDE):
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_PARAM", "message": "宽高需在 32~4096 之间"},
        )
    # 目标宽高不强制对齐 16/32：底层归一到合规生成尺寸，产出后缩回目标尺寸。
    if width * height > config.MAX_TASK_PIXELS:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_PARAM", "message": "生成面积超过上限（防 OOM），请降低尺寸"},
        )


def _to_web_paths(paths_: List[Path]) -> List[str]:
    """本地绝对路径 -> /api/outputs/<stamp>/<filename> 可访问 URL。"""
    out: List[str] = []
    for p in paths_:
        s = str(p).replace("\\", "/")
        m = _STAMP_RE.search(s)
        if m:
            out.append(f"/api/outputs/{m.group(1)}/{s.rstrip('/').rsplit('/', 1)[-1]}")
        else:
            out.append(s)
    return out


def _build_task(model: str, prompt: str, width: int, height: int,
                seed: Optional[int] = None, steps: Optional[int] = None) -> TaskInfo:
    if model not in _valid_models():
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_MODEL", "message": f"不支持的模型: {model}，可选: {sorted(_valid_models())}"},
        )
    meta = paths.image_model_meta(model)
    payload = {
        "model": model,
        "prompt": prompt,
        "width": width,
        "height": height,
        "num_inference_steps": steps or meta.get("steps") or 20,
        "seed": seed,
        "guidance_scale": meta.get("cfg"),
    }
    return TaskInfo(f"common-{uuid.uuid4().hex[:12]}", "text-to-image", payload)


def _generate(task: TaskInfo) -> dict:
    """同步执行文生图，返回统一结果结构。"""
    t0 = time.perf_counter()
    qwen_service.unload()
    imgs = qwen_service.text_to_image(task)
    elapsed = round(time.perf_counter() - t0, 2)
    return {
        "model": task.payload["model"],
        "prompt": task.payload["prompt"],
        "width": task.payload["width"],
        "height": task.payload["height"],
        "images": _to_web_paths(imgs),
        "elapsed_seconds": elapsed,
    }


# --------------------------------------------------------------------------- #
# 1. 指定提示词生成（GET）
# --------------------------------------------------------------------------- #
@router.get("/api/common/ai_image")
def ai_image(
    prompt: str = Query(..., min_length=1, max_length=12000, description="图像提示词"),
    width: int = Query(1024, ge=32, le=_MAX_SIDE),
    height: int = Query(1024, ge=32, le=_MAX_SIDE),
    model: str = Query("qwen-image-2.1"),
    seed: Optional[int] = Query(None, ge=0, le=2**32 - 1),
):
    _check_size(width, height)
    task = _build_task(model, prompt, width, height, seed=seed)
    return _generate(task)


# --------------------------------------------------------------------------- #
# 1.5 分类字典（前端展示 / 下拉 / 主页筛选依据，单一事实源 config/categories.json）
# --------------------------------------------------------------------------- #
@router.get("/api/categories")
def list_categories():
    return {"default": categories.default_category(), "categories": categories.list_meta()}


# 2. 随机提示词生成（GET）
# --------------------------------------------------------------------------- #
@router.get("/api/common/random_image")
def random_image(
    width: int = Query(1024, ge=32, le=_MAX_SIDE),
    height: int = Query(1024, ge=32, le=_MAX_SIDE),
    model: str = Query("qwen-image-2.1"),
    category: str = Query("landscape"),
    style: str = Query("", max_length=100),
    with_text: bool = Query(False),
    seed: Optional[int] = Query(None, ge=0, le=2**32 - 1),
):
    _check_size(width, height)
    if category not in CATEGORIES:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_PARAM", "message": f"不支持的分类: {category}，可选: {CATEGORIES}"},
        )
    rp = llm_service.random_prompt(category=category, style=style, with_text=with_text, target_model=model)
    prompt = rp["prompt"]
    task = _build_task(model, prompt, width, height, seed=seed)
    result = _generate(task)
    result["random"] = {
        "category": category,
        "style": style,
        "with_text": with_text,
        "llm_elapsed_seconds": rp.get("elapsed_seconds"),
    }
    return result


# --------------------------------------------------------------------------- #
# 3. OpenAI 兼容多模态问答（POST，非流式）
# --------------------------------------------------------------------------- #
class ChatCompletionRequest(BaseModel):
    model: Optional[str] = Field(None, description="模型名；留空使用默认底层模型")
    messages: List[dict] = Field(..., description="OpenAI 风格消息列表")
    max_tokens: int = Field(2048, ge=1, le=8192)
    temperature: Optional[float] = Field(None, ge=0.0, le=2.0)
    stream: bool = Field(False, description="默认 false 非流式；true 返回 OpenAI SSE 流式 chunk")


def _chat_completion(req: ChatCompletionRequest):
    if not req.messages:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_PARAM", "message": "messages 不能为空"},
        )
    if req.stream:
        return _stream_completion(req)

    result = vlm_service.chat(
        messages=req.messages,
        max_tokens=req.max_tokens,
        temperature=req.temperature,
    )
    model = req.model or result["model"]
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": result["content"]},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


def _stream_completion(req: ChatCompletionRequest) -> EventSourceResponse:
    """OpenAI 兼容 SSE 流式：逐片段推送 ``chat.completion.chunk``，末尾 ``[DONE]``。"""
    model = req.model or vlm_service.DEFAULT_MODEL
    cid = f"chatcmpl-{uuid.uuid4().hex}"
    created = int(time.time())

    def _chunk(delta: dict, finish: Optional[str] = None) -> dict:
        return {
            "id": cid,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
        }

    async def event_gen():
        loop = asyncio.get_running_loop()
        gen = vlm_service.chat_stream(
            messages=req.messages,
            max_tokens=req.max_tokens,
            temperature=req.temperature,
        )

        def _next():
            try:
                return next(gen)
            except StopIteration:
                return None

        try:
            # 首 chunk 携带 role
            yield {"data": json.dumps(_chunk({"role": "assistant"}), ensure_ascii=False)}
            while True:
                part = await loop.run_in_executor(None, _next)
                if part is None:
                    break
                content = part.get("content", "")
                if content:
                    yield {"data": json.dumps(_chunk({"content": content}), ensure_ascii=False)}
            yield {"data": json.dumps(_chunk({}, finish="stop"), ensure_ascii=False)}
            yield {"data": "[DONE]"}
        finally:
            # 客户端断开 / 取消时显式关闭底层生成器，终止残留子进程
            gen.close()

    return EventSourceResponse(event_gen())


@router.post("/v1/llm")
def v1_llm(req: ChatCompletionRequest):
    return _chat_completion(req)


@router.post("/api/common/llm")
def common_llm(req: ChatCompletionRequest):
    return _chat_completion(req)
