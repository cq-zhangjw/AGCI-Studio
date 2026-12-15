"""decide 模型：zero-shot 作品分类探针（CPU）。

依据 ``config/categories.json`` 的候选分类，对图像提示词做零样本判断，
读取首位置候选字母 logits 并按决策温度做 softmax，返回置信度最高的分类。

模型为非对话模型：不生成文本，只取候选字母（A/B/C…）在末位的 logits。
复刻自 ``models/decide/test.py``，懒加载单例（2B Q8，CPU 推理，不占显存）。
"""

from __future__ import annotations

import json
import math
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from utils import categories, paths

LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# 决策温度：优先读模型自带 decision_config.json，缺省回退校准值
_DEFAULT_TEMPERATURE = 1.074872374534607

_lock = threading.Lock()
_llama: Optional[Any] = None
_letter_ids: List[int] = []
_temperature: float = _DEFAULT_TEMPERATURE


def _load_temperature() -> float:
    cfg = paths.DECIDE_CONFIG_FILE
    if cfg and cfg.is_file():
        try:
            data = json.loads(cfg.read_text(encoding="utf-8"))
            return float(data.get("temperature", _DEFAULT_TEMPERATURE))
        except Exception:  # noqa: BLE001
            return _DEFAULT_TEMPERATURE
    return _DEFAULT_TEMPERATURE


def _ensure_model() -> Any:
    """懒加载 Llama 单例；模型文件缺失时抛 FileNotFoundError。"""
    global _llama, _letter_ids, _temperature
    if _llama is not None:
        return _llama

    model_path = paths.DECIDE_MODEL_FILE
    if not model_path or not Path(model_path).is_file():
        raise FileNotFoundError(f"decide 模型不存在: {model_path}")

    from llama_cpp import Llama, llama_get_logits_ith  # noqa: WPS433 —— 延迟导入，避免未用时强依赖

    _llama = Llama(
        model_path=str(model_path),
        n_ctx=16384,
        n_threads=8,
        n_gpu_layers=0,  # 强制 CPU
        logits_all=False,
        verbose=False,
    )
    _letter_ids = [
        _llama.tokenize(c.encode(), add_bos=False, special=True)[0] for c in LETTERS
    ]
    _temperature = _load_temperature()
    return _llama


def _build_prompt(state: str, question: str, options: List[Tuple[str, str]]) -> str:
    content = (
        "待判断的上下文：\n" + state
        + "\n\n问题：\n" + question
        + "\n\n候选项：\n"
        + "\n".join(f"{LETTERS[i]}: {k} — {v}" for i, (k, v) in enumerate(options))
        + "\n只返回候选项对应的字母。"
    )
    # Qwen3.5 chat template，关闭 thinking
    return (
        f"<|im_start|>user\n{content}<|im_end|>\n"
        f"<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )


def classify(
    prompt: str,
    question: str = "根据以下图像生成提示词，判断它最适合归入哪个作品分类。",
    options: Optional[List[Tuple[str, str]]] = None,
) -> Dict[str, Any]:
    """对提示词做零样本分类，返回置信度最高的分类。

    返回::

        {"key": str, "label": str, "confidence": float,
         "probs": [{"key": str, "label": str, "prob": float}, ...]}

    模型不可用或推理失败时抛异常，由调用方回退到默认分类。
    """
    options = options or categories.decide_options()
    if not options:
        raise ValueError("分类候选为空")

    prompt = (prompt or "").strip()
    if not prompt:
        raise ValueError("提示词为空，无法分类")

    with _lock:
        llm = _ensure_model()
        from llama_cpp import llama_get_logits_ith  # noqa: WPS433

        text = _build_prompt(prompt, question, options)
        ids = llm.tokenize(text.encode(), add_bos=False, special=True)
        if len(ids) > min(16384, llm.n_ctx()):
            raise ValueError(f"输入 {len(ids)} tokens，超出 decide 上下文限制")

        # Qwen3.5 混合注意力：每题必须重置状态
        llm.reset()
        llm.eval(ids)

        logits = llama_get_logits_ith(llm.ctx, -1)
        values = [float(logits[_letter_ids[i]]) / _temperature for i in range(len(options))]

        # 数值稳定的 softmax
        m = max(values)
        exps = [math.exp(v - m) for v in values]
        total = sum(exps)
        probs = [e / total for e in exps]

    prob_list: List[Dict[str, Any]] = []
    for (key, desc), prob in zip(options, probs):
        prob_list.append({"key": key, "label": categories.label_of(key, key), "prob": round(prob, 6)})

    best_idx = max(range(len(probs)), key=probs.__getitem__)
    best_key, _ = options[best_idx]
    return {
        "key": best_key,
        "label": categories.label_of(best_key, best_key),
        "confidence": round(probs[best_idx], 6),
        "probs": prob_list,
    }


def is_available() -> bool:
    """模型文件是否就位（不加载模型）。"""
    return bool(paths.DECIDE_MODEL_FILE and Path(paths.DECIDE_MODEL_FILE).is_file())
