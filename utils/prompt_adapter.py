"""文生图提示词模型族适配层。

参考「语义骨架 → 模型族适配 → 校验后处理」流程：

1. LLM 先产出结构化 JSON 骨架（主体 / 细节 / 动作 / 场景 / 风格 / 文字 / 负向项）；
2. 按目标模型所属族，把骨架拼成对应模型的提示词语法（中文逗号串 / 英文成品图 /
   标签混合 + 权重 / 自然散文），并按族决定是否保留负向词；
3. 校验钳制权重、拦截不支持的负向词、给出长度警告。

模型族由模型 id 前缀判定，见 `_FAMILY_PREFIXES`；新增模型族只需在
`MODEL_SPECS` 与前缀表各加一项。
"""

from __future__ import annotations

import json
import re
from typing import Optional

# --------------------------------------------------------------------------- #
# 模型族规范
# --------------------------------------------------------------------------- #

MODEL_SPECS: dict[str, dict] = {
    "qwen": {
        "supports_negative": False,
        "max_tokens": 4500,
        "text_style": "quoted",            # 文字用中文引号描述
        "prompt_style": "descriptive",      # 长描述句
        "weight_syntax": False,
        "default_negative": None,
    },
    "moss": {
        "supports_negative": True,
        "max_tokens": 4000,
        "text_style": "quoted_with_newline",
        "prompt_style": "finished_image",   # 描述成品图，而非指令
        "weight_syntax": False,
        "default_negative": "nsfw, worst quality, bad anatomy, watermark, jpeg artifact",
    },
    "z": {
        "supports_negative": False,
        "max_tokens": 2000,
        "text_style": "quoted",
        "prompt_style": "tag_hybrid",
        "weight_syntax": True,
        "default_negative": None,
    },
    "flux": {
        "supports_negative": False,
        "max_tokens": 8000,
        "text_style": "quoted_with_style",
        "prompt_style": "natural_prose",    # 自然语言散文，词序敏感
        "weight_syntax": False,
        "default_negative": None,
    },
    "longcat": {
        "supports_negative": True,
        "max_tokens": 4000,
        "text_style": "quoted",
        "prompt_style": "descriptive",
        "weight_syntax": False,
        "default_negative": "blurry, bad anatomy, extra limbs, watermark, cluttered background, low quality",
    },
}

# 模型 id 前缀 → 族键（从上到下匹配，命中即止）
_FAMILY_PREFIXES: list[tuple[str, str]] = [
    ("qwen-image", "qwen"),
    ("moss-image", "moss"),
    ("z-image", "z"),
    ("flux-", "flux"),
    ("longcat-image", "longcat"),
]

_DEFAULT_FAMILY = "qwen"


def family_of(model_id: str) -> str:
    """按模型 id 前缀判定所属族；无法识别时回退 qwen 族。"""
    for prefix, family in _FAMILY_PREFIXES:
        if model_id.startswith(prefix):
            return family
    return _DEFAULT_FAMILY


def spec_of(model_id: str) -> dict:
    """返回目标模型所属族的规范。"""
    return MODEL_SPECS[family_of(model_id)]


# --------------------------------------------------------------------------- #
# JSON 骨架容错解析
# --------------------------------------------------------------------------- #


def parse_json_safe(raw: str) -> dict:
    """容错解析 LLM 返回的 JSON 骨架；失败抛 ``ValueError``。

    依次尝试：直接解析 → 抽取 ```json ...``` 代码块 → 首个 `{` 到最后一个 `}`。
    """
    if not raw or not raw.strip():
        raise ValueError("空返回，无法解析 JSON 骨架")
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.DOTALL)
    if m:
        return json.loads(m.group(1))
    start, end = raw.find("{"), raw.rfind("}")
    if start != -1 and end != -1:
        return json.loads(raw[start : end + 1])
    raise ValueError(f"无法解析 AI 返回的 JSON: {raw[:200]!r}")


# --------------------------------------------------------------------------- #
# 模型族适配器
# --------------------------------------------------------------------------- #


def _text_cn(text: str, placement: str) -> str:
    """中文族文字描述：画面中显示文字 "txt"，placement。"""
    part = f'画面中显示文字 "{text}"'
    return f"{part}，{placement}" if placement else part


def _text_en(text: str, placement: str, *, newline: bool = False) -> str:
    """英文族文字描述：the text "txt" appears placement。"""
    escaped = text.replace("\n", "\\n") if newline else text
    part = f'the text "{escaped}" appears'
    return f"{part} {placement}" if placement else part


def _adapt_qwen(s: dict, injected: dict) -> dict:
    parts = [
        s.get("subject"),
        s.get("subject_details"),
        s.get("action"),
        s.get("setting"),
        injected["lighting"],
        injected["composition"],
        s.get("style"),
    ]
    if s.get("text_to_render"):
        parts.append(_text_cn(s["text_to_render"], s.get("text_placement", "")))
    prompt = "，".join(p for p in parts if p) + "。"
    return {"prompt": prompt, "negative_prompt": None, "warnings": []}


def _adapt_moss(s: dict, injected: dict) -> dict:
    parts = [
        s.get("subject"),
        s.get("subject_details"),
        s.get("action"),
        s.get("setting"),
        injected["lighting"],
        injected["composition"],
        s.get("style"),
    ]
    if s.get("text_to_render"):
        parts.append(_text_en(s["text_to_render"], s.get("text_placement", ""), newline=True))
    prompt = ", ".join(p for p in parts if p) + "."

    spec = MODEL_SPECS["moss"]
    neg = spec["default_negative"]
    if s.get("negative"):
        neg = f"{neg}, {s['negative']}" if neg else s["negative"]
    return {"prompt": prompt, "negative_prompt": neg, "warnings": []}


def _adapt_z(s: dict, injected: dict) -> dict:
    parts = []
    if s.get("subject"):
        parts.append(f"({s['subject']}:1.2)")  # 主体加权，突出核心
    parts += [
        s.get("subject_details"),
        s.get("action"),
        s.get("setting"),
        injected["lighting"],
        injected["composition"],
        s.get("style"),
    ]
    if s.get("text_to_render"):
        parts.append(_text_cn(s["text_to_render"], s.get("text_placement", "")))
    parts.append("高清，细节丰富")
    prompt = "，".join(p for p in parts if p)
    return {"prompt": prompt, "negative_prompt": None, "warnings": []}


def _adapt_flux(s: dict, injected: dict) -> dict:
    parts = [
        s.get("subject"),
        s.get("action"),
        s.get("subject_details"),
    ]
    setting = s.get("setting")
    if setting:
        parts.append(setting if setting.startswith("in ") else f"in {setting}")
    parts += [injected["lighting"], injected["composition"], s.get("style")]
    if s.get("text_to_render"):
        placement = s.get("text_placement", "")
        parts.append(
            f'The text "{s["text_to_render"]}" appears {placement or "in the image"}, '
            "rendered in elegant serif typography"
        )
    prompt = ". ".join(p for p in parts if p) + "."
    prompt = prompt.replace("..", ".")

    warnings: list[str] = []
    if s.get("negative"):
        warnings.append("flux 族不支持负向提示词，已丢弃 negative 字段；如需排除元素请改写为正向描述。")
    return {"prompt": prompt, "negative_prompt": None, "warnings": warnings}


_ADAPTERS = {
    "qwen": _adapt_qwen,
    "moss": _adapt_moss,
    "z": _adapt_z,
    "flux": _adapt_flux,
    "longcat": _adapt_qwen,
}


def adapt_skeleton(skeleton: dict, model_id: str, injected: dict) -> dict:
    """把语义骨架按目标模型族拼成提示词与负向词。"""
    family = family_of(model_id)
    return _ADAPTERS[family](skeleton, injected)


# --------------------------------------------------------------------------- #
# 校验与后处理
# --------------------------------------------------------------------------- #


def _clamp_weight(prompt: str) -> str:
    """把权重语法里的数值钳制到上限 1.5（仅 Z-Image 族）。"""

    def _repl(m: re.Match) -> str:
        weight = min(float(m.group(2)), 1.5)
        return f"({m.group(1)}:{weight})"

    return re.sub(r"\(([^:]+):([\d.]+)\)", _repl, prompt)


def validate_and_clamp(adapted: dict, model_id: str, spec: dict) -> dict:
    """校验后处理：权重钳制、负向词拦截、长度警告。"""
    prompt = adapted["prompt"]
    warnings = list(adapted.get("warnings", []))

    if spec["weight_syntax"]:
        prompt = _clamp_weight(prompt)

    if not spec["supports_negative"] and adapted.get("negative_prompt"):
        warnings.append(f"{model_id} 不支持 negative_prompt，已置为空。")
        adapted["negative_prompt"] = None

    if len(prompt) > spec["max_tokens"] * 2:  # 粗略字符数估算
        warnings.append(f"提示词长度 {len(prompt)} 字符，可能接近或超过模型上限。")

    adapted["prompt"] = prompt
    adapted["warnings"] = warnings
    return adapted


def build_prompt(
    skeleton: dict,
    model_id: str,
    injected: dict,
) -> dict:
    """骨架 → 模型族适配 → 校验后处理，返回 ``{prompt, negative_prompt, warnings}``。"""
    spec = spec_of(model_id)
    adapted = adapt_skeleton(skeleton, model_id, injected)
    return validate_and_clamp(adapted, model_id, spec)
