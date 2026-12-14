"""多模态问答服务：OpenAI 风格 messages -> ninfer 单次进程推理（支持图文）。

底层 ``utils.guff_util.run_llama_cpp_messages`` 为单次子进程模式，不驻留显存；
消息结构与 OpenAI Chat Completions 兼容，content 可为纯文本或分段数组
（``text`` / ``image_url``），图片支持 base64 data URI、HTTP(S) URL、本地路径。
"""

from __future__ import annotations

from typing import Any, Dict, Iterator, List, Optional

from utils import guff_util

DEFAULT_MODEL = "bonsai2-abl"


def _normalize_content(content: Any) -> tuple[Any, bool]:
    """规范化单条消息 content，返回 (规范化 content, 是否含图片)。

    - 纯文本字符串：原样返回，无图片；
    - 分段数组：保留 text 段，图片段统一为 ``image_url`` 结构；任一图片段标记 has_image。
    """
    has_image = False
    if not isinstance(content, list):
        return content, has_image

    parts: List[Dict[str, Any]] = []
    for seg in content:
        if not isinstance(seg, dict):
            continue
        seg_type = seg.get("type")
        if seg_type == "text":
            parts.append({"type": "text", "text": seg.get("text", "")})
        elif seg_type == "image_url":
            url = (seg.get("image_url") or {}).get("url")
            if url:
                parts.append({"type": "image_url", "image_url": {"url": url}})
                has_image = True
        elif seg_type == "image":
            # 兼容非标准 image 段：source.url / source.base64_json
            source = seg.get("source") or {}
            url = source.get("url") or source.get("base64_json")
            if url:
                if url.startswith("data:") is False and source.get("base64_json"):
                    url = f"data:image/{source.get('media_type', 'png')};base64,{url}"
                parts.append({"type": "image_url", "image_url": {"url": url}})
                has_image = True
    return parts, has_image


def normalize_messages(messages: List[Dict[str, Any]]) -> tuple[List[Dict[str, Any]], bool]:
    """规范化整批消息，返回 (messages, 是否含图片)。"""
    normalized: List[Dict[str, Any]] = []
    has_image = False
    for msg in messages:
        role = msg.get("role", "user")
        content, img = _normalize_content(msg.get("content"))
        has_image = has_image or img
        normalized.append({"role": role, "content": content})
    return normalized, has_image


def chat(
    messages: List[Dict[str, Any]],
    max_tokens: int = 2048,
    temperature: Optional[float] = None,
) -> Dict[str, Any]:
    """执行一次非流式多模态问答。

    返回 {"content", "vision", "model"}。
    """
    normalized, has_image = normalize_messages(messages)
    answer = guff_util.run_llama_cpp_messages(
        messages=normalized,
        max_token=max_tokens,
        temperature=temperature,
        vision=has_image,
    )
    return {
        "content": answer,
        "vision": has_image,
        "model": DEFAULT_MODEL,
    }


def chat_stream(
    messages: List[Dict[str, Any]],
    max_tokens: int = 2048,
    temperature: Optional[float] = None,
) -> Iterator[Dict[str, Any]]:
    """流式多模态问答，逐片段产出 ``{"content", "vision", "model"}``。

    与 :func:`chat` 共用同一套消息规范化与视觉判定；底层为单次子进程，
    中断迭代时由底层终止子进程。
    """
    normalized, has_image = normalize_messages(messages)
    for chunk in guff_util.run_llama_cpp_messages_stream(
        messages=normalized,
        max_token=max_tokens,
        temperature=temperature,
        vision=has_image,
    ):
        yield {
            "content": chunk,
            "vision": has_image,
            "model": DEFAULT_MODEL,
        }
