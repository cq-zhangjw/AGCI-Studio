"""集中路径配置加载器。

所有 CLI 可执行文件与模型目录统一从项目根目录的 ``config.yaml`` 读取；
未配置或解析失败时回退到本文件内置默认值。后端 ``app.config`` 与各
``utils.*_util`` 都从这里取路径，避免在多处硬编码。

配置结构（按 CLI 分组）::

    <group>:
      <cli>:
        exe: ...
        model_dir: ...          # 单一模型根目录
        model_config:           # 该 CLI 支持的模型，逐模型独立配置
          <model_id>:
            <component>: <相对 model_dir 的子路径>

路径规则：
    - ``exe`` / ``model_dir``：绝对路径原样使用；相对路径相对项目根解析；
    - ``model_config`` 内组件路径：相对所属 CLI 的 ``model_dir`` 解析；
    - 空值 / 缺失项回退到内置默认值。
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Union


def _resolve_root() -> Path:
    """项目根目录。

    开发态：``utils/paths.py`` 的上两级；PyInstaller 冻结态：可执行文件所在目录。
    冻结后 db / outputs / config.yaml / frontend/dist 等外置资源均相对 exe 同级解析。
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


PROJECT_ROOT = _resolve_root()
CONFIG_FILE = PROJECT_ROOT / "config.yaml"

# 提示词优化指南文档目录（按模型族映射到 docs/prompts/*.md；缺失回退通用兜底）
PROMPT_DOC_DIR = PROJECT_ROOT / "docs" / "prompts"
PROMPT_DOC_FALLBACK = "_default.md"
MODEL_PROMPT_DOCS: Dict[str, str] = {
    "qwen-image-2.1": "qwen-image-2.1.md",
    "qwen-image-2.1-turbo": "qwen-image-2.1.md",
    "flux-2-klein-9b": "flux-2-klein-9b.md",
    "flux-3-klein": "flux-3-klein.md",
    "moss-image-base": "moss-image.md",
    "moss-image-sft": "moss-image.md",
    "z-image": "z-image.md",
    "z-image-turbo": "z-image.md",
    "longcat-image": "longcat-image.md",
    "longcat-image-edit": "longcat-image.md",
}

# --------------------------------------------------------------------------- #
# 内置默认值（与 config.yaml 保持一致；config.yaml 缺失时兜底使用）
# --------------------------------------------------------------------------- #
_DEFAULTS: Dict[str, Any] = {
    "image": {
        "sd-cli": {
            "exe": "cli/sd_cpp/bin/sd-cli.exe",
            "model_dir": "models/image",
            "ref_max_side": 1580,
            "model_config": {
                "qwen-image-2.1": {
                    "label": "Qwen-Image-2.1",
                    "diffusion": "qwen-image2.1/qwen_image_2.1-Q8_0.gguf",
                    "llm": "qwen-image2.1/llm/Qwen3VL-8B-Instruct-Q4_K_M.gguf",
                    "llm_vision": "qwen-image2.1/llm_vision/mmproj-Qwen3VL-8B-Instruct-F16.gguf",
                    "vae": "qwen-image2.1/vae/qwen_image_2.1_vae_bf16.safetensors",
                    "steps": 20,
                    "cfg": 2.5,
                    "sampler": "euler",
                    "flow_shift": 3,
                    "diffusion_fa": True,
                },
                "qwen-image-2.1-turbo": {
                    "label": "Qwen-Image-2.1 Turbo",
                    "diffusion": "qwen-image2.1/qwen-image-2.1-turbo-Q8_0.gguf",
                    "llm": "qwen-image2.1/llm/Qwen3VL-8B-Instruct-Q4_K_M.gguf",
                    "llm_vision": "qwen-image2.1/llm_vision/mmproj-Qwen3VL-8B-Instruct-F16.gguf",
                    "vae": "qwen-image2.1/vae/qwen_image_2.1_vae_bf16.safetensors",
                    "steps": 8,
                    "cfg": 1.0,
                    "sampler": "euler",
                    "flow_shift": 3,
                    "sigmas": "1.0,0.978453,0.95418,0.926626,0.89508,0.845148,0.704534,0.414568,0.0",
                },
                "flux-2-klein-9b": {
                    "label": "FLUX.2 Klein 9B",
                    "diffusion": "flux-2/flux-2-klein-9b-Q8_0.gguf",
                    "llm": "flux-2/llm/Qwen3-8B-Q4_K_M.gguf",
                    "llm_vision": "",
                    "vae": "flux-2/vae/flux2-vae.safetensors",
                    "steps": 4,
                    "cfg": 1.0,
                    "sampler": "euler",
                },
                "flux-3-klein": {
                    "label": "FLUX.3 Klein",
                    "diffusion": "flux-3/flux-3-image-klein-Q8_0.gguf",
                    "llm": "flux-3/llm/Qwen3VL-4B-Instruct-Q8_0.gguf",
                    "llm_vision": "flux-3/llm/mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf",
                    "vae": "flux-3/vae/ae.safetensors",
                    "steps": 16,
                    "cfg": 1.0,
                    "sampler": "euler",
                },
                "moss-image-base": {
                    "label": "MOSS-Image Base",
                    "diffusion": "moss-image/MOSS-Image-Base-Q8_0.gguf",
                    "llm": "moss-image/Qwen3.5-9B-Q8_0.gguf",
                    "vae": "moss-image/vae/diffusion_pytorch_model.safetensors",
                    "tokenizer": "moss-image/tokenizer/tokenizer.json",
                    "steps": 50,
                    "cfg": 3.0,
                },
                "moss-image-sft": {
                    "label": "MOSS-Image SFT",
                    "diffusion": "moss-image/MOSS-Image-SFT-Q8_0.gguf",
                    "llm": "moss-image/Qwen3.5-9B-Q8_0.gguf",
                    "vae": "moss-image/vae/diffusion_pytorch_model.safetensors",
                    "tokenizer": "moss-image/tokenizer/tokenizer.json",
                    "steps": 50,
                    "cfg": 3.0,
                },
                "z-image": {
                    "label": "Z-Image",
                    "diffusion": "z-image/z-image-Q8_0.gguf",
                    "llm": "z-image/llm/Qwen3-4B-Q8_0.gguf",
                    "vae": "z-image/vae/ae.safetensors",
                    "steps": 25,
                    "cfg": 3.5,
                },
                "z-image-turbo": {
                    "label": "Z-Image Turbo",
                    "diffusion": "z-image/z-image-turbo-Q8_0.gguf",
                    "llm": "z-image/llm/Qwen3-4B-Q8_0.gguf",
                    "vae": "z-image/vae/ae.safetensors",
                    "steps": 8,
                    "cfg": 1.0,
                },
                "longcat-image": {
                    "label": "LongCat-Image",
                    "diffusion": "longcat-image/LongCat-Image-Q5_K_M.gguf",
                    "llm": "longcat-image/llm/Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf",
                    "llm_vision": "longcat-image/llm_vision/mmproj-F16.gguf",
                    "vae": "longcat-image/vae/diffusion_pytorch_model.safetensors",
                    "steps": 28,
                    "cfg": 5.0,
                    "sampler": "euler",
                    "flow_shift": 3,
                },
                "longcat-image-edit": {
                    "label": "LongCat-Image-Edit",
                    "diffusion": "longcat-image-edit-stduhpf/longcat_edit_bfl_format-Q4_K_M.gguf",
                    "llm": "longcat-image/llm/Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf",
                    "llm_vision": "longcat-image/llm_vision/mmproj-F16.gguf",
                    "vae": "longcat-image/vae/diffusion_pytorch_model.safetensors",
                    "steps": 28,
                    "cfg": 4.5,
                    "sampler": "euler",
                    "flow_shift": 3,
                },

            },
        }
    },
    "video": {
        "h3": {
            "exe": "cli/h3/h3-ncnn-vulkan.exe",
            "model_dir": "models/video/h3",
            "model_config": {
                "h3-minimax": {"model_dir": "."},
            },
        },
    },
    "audio": {
        "tts": {
            "exe": "cli/qwentts-cpp-win64/qwen-tts.exe",
            "root": "cli/qwentts-cpp-win64",
            "model_dir": "models/audio/qwen3-tts",
            "model_config": {
                "preset": {
                    "model": "qwen-talker-1.7b-customvoice-Q8_0.gguf",
                    "codec": "qwen-tokenizer-12hz-Q8_0.gguf",
                },
                "design": {
                    "model": "qwen-talker-1.7b-voicedesign-Q8_0.gguf",
                    "codec": "qwen-tokenizer-12hz-Q8_0.gguf",
                },
                "clone": {
                    "model": "qwen-talker-1.7b-base-Q8_0.gguf",
                    "codec": "qwen-tokenizer-12hz-Q8_0.gguf",
                },
            },
        },
    },
    "upscale": {
        "realesrgan": {
            "exe": "cli/realesrgan/realesrgan-ncnn-vulkan.exe",
            "model_dir": "models/realesrgan",
            "model_config": {
                "realesrgan-x4plus": {"model": "realesrgan-x4plus"},
            },
        },
    },
    "llm": {
        "ninfer": {
            "dir": "cli/ninfer",
            "exe": "engine/ninfer.exe",
            "model": "models/llm/Ternary-Bonsai-2-27B-Abliterated-PQ2_0.v3.ninfer",
        },
    },
    "decide": {
        "model_dir": "models/decide/chinese-decision-2b-gguf",
        "model": "chinese-decision-2b-Q8_0.gguf",
    },
    "task": {
        "retry": {"image": 1, "audio": 1},
    },
}


def _load_yaml() -> Dict[str, Any]:
    """读取 config.yaml；文件缺失或解析失败时返回空 dict（走默认值）。"""
    if not CONFIG_FILE.exists():
        return {}
    try:
        import yaml  # type: ignore
    except ImportError:
        return {}
    try:
        with CONFIG_FILE.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """递归合并：override 覆盖 base，缺失键保留 base。"""
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


_CONFIG = _deep_merge(_DEFAULTS, _load_yaml())


def _resolve(p: Optional[str]) -> Optional[Path]:
    """相对项目根解析路径；空值返回 None。"""
    if not p:
        return None
    path = Path(p)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path


def _rel(base: Optional[Path], rel: Optional[str]) -> Optional[Path]:
    """相对 base 解析子路径；绝对路径原样使用；base 为空时退回项目根。"""
    if not rel:
        return None
    p = Path(rel)
    if p.is_absolute():
        return p
    if base is not None:
        return base / p
    return _resolve(rel)


def _cli(section: str, cli: str) -> Dict[str, Any]:
    return _CONFIG.get(section, {}).get(cli, {})


# --------------------------------------------------------------------------- #
# 图像 · stable-diffusion.cpp
# --------------------------------------------------------------------------- #
_sd = _cli("image", "sd-cli")
SD_CPP_EXE: Path = _resolve(_sd.get("exe"))  # type: ignore[assignment]
SD_CPP_MODEL_DIR: Path = _resolve(_sd.get("model_dir"))  # type: ignore[assignment]

# 参考图安全边界：长边 ≤ 该值时等比缩小后再送入模型，避免大图撑爆显存。
IMAGE_REF_MAX_SIDE: int = int(_sd.get("ref_max_side") or 1580)

_IMAGE_COMPONENT_KEYS = ("diffusion", "llm", "llm_vision", "vae", "tokenizer")


def image_model_configs() -> Dict[str, Dict[str, str]]:
    """返回图像 CLI 下所有模型配置（未解析的原始相对路径）。"""
    return dict(_sd.get("model_config") or {})


def image_lora(model: str) -> Dict[str, Optional[str]]:
    """返回模型的 LoRA 挂载配置。

    ``lora_dir``：相对于 models/image 的 LoRA 目录；``lora``：挂载规格 ``名字:权重``
    （sd-cli 在 prompt 里以 ``<lora:名字:权重>`` 生效）。任一项缺失即视为不挂载。
    """
    cfg = _sd.get("model_config") or {}
    entry = cfg.get(model) or {}
    lora_dir = _rel(SD_CPP_MODEL_DIR, entry.get("lora_dir"))
    spec = entry.get("lora")
    if not lora_dir or not spec:
        return {"dir": None, "spec": None}
    return {"dir": str(lora_dir), "spec": str(spec)}


def image_components(model: str) -> Dict[str, Optional[Path]]:
    """按模型名解析图像组件绝对路径；模型缺失时回退到首个配置项。"""
    cfg = _sd.get("model_config") or {}
    entry = cfg.get(model) or next(iter(cfg.values()), {})
    return {key: _rel(SD_CPP_MODEL_DIR, entry.get(key)) for key in _IMAGE_COMPONENT_KEYS}


def image_model_meta(model: str) -> Dict[str, Any]:
    """按模型名返回展示名与采样默认参数（label / steps / cfg / sampler / flow_shift / sigmas）。"""
    cfg = _sd.get("model_config") or {}
    entry = cfg.get(model) or next(iter(cfg.values()), {})
    return {
        "label": str(entry.get("label") or model),
        "steps": entry.get("steps"),
        "cfg": entry.get("cfg"),
        "sampler": entry.get("sampler"),
        "flow_shift": entry.get("flow_shift"),
        "sigmas": entry.get("sigmas"),
        "diffusion_fa": bool(entry.get("diffusion_fa")),
    }


def image_sampling(model: str) -> Dict[str, Optional[Union[int, float, str]]]:
    """按模型名返回采样默认参数（steps / cfg / sampler / flow_shift / sigmas）。"""
    meta = image_model_meta(model)
    return {k: meta[k] for k in ("steps", "cfg", "sampler", "flow_shift", "sigmas")}


def prompt_doc_for(model: str) -> Path:
    """返回模型对应的提示词优化指南 md 路径；未知 / 空模型回退通用兜底文档。"""
    name = MODEL_PROMPT_DOCS.get(model or "", PROMPT_DOC_FALLBACK)
    return PROMPT_DOC_DIR / name


def load_prompt_doc(model: str) -> str:
    """读取模型对应的提示词优化指南文本；文档缺失时回退兜底，仍缺失返回空串。"""
    path = prompt_doc_for(model)
    if not path.exists():
        path = PROMPT_DOC_DIR / PROMPT_DOC_FALLBACK
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()


# ---- 任务调度：重试分组 ----
# 可重试任务类型：文生图 + 音频类（视频 / 编辑 / 放大不重试）
_RETRY_IMAGE_TYPES = {"text-to-image"}
_RETRY_AUDIO_TYPES = {"text-to-speech", "voice-design", "voice-clone"}


def _task_section() -> Dict[str, Any]:
    return _CONFIG.get("task", {})


def task_retry_max(task_type: str) -> int:
    """该任务类型失败后允许的额外重试次数（0 = 不重试）。"""
    retry = _task_section().get("retry", {}) or {}
    if task_type in _RETRY_IMAGE_TYPES:
        return int(retry.get("image", 0) or 0)
    if task_type in _RETRY_AUDIO_TYPES:
        return int(retry.get("audio", 0) or 0)
    return 0


# 向后兼容常量（取标准 qwen-image-2.1 组件）
_std = image_components("qwen-image-2.1")
QWEN_IMAGE_DIFFUSION: Optional[Path] = _std["diffusion"]
QWEN_IMAGE_LLM: Optional[Path] = _std["llm"]
QWEN_IMAGE_LLM_VISION: Optional[Path] = _std["llm_vision"]
QWEN_IMAGE_VAE: Optional[Path] = _std["vae"]

# --------------------------------------------------------------------------- #
# 视频 · H3 ncnn-vulkan
# --------------------------------------------------------------------------- #
_h3 = _cli("video", "h3")
H3_EXE: Path = _resolve(_h3.get("exe"))  # type: ignore[assignment]
H3_MODEL_DIR: Path = _resolve(_h3.get("model_dir"))  # type: ignore[assignment]


def h3_model_dir(model: str = "h3-minimax") -> Path:
    """按模型名解析 H3 模型目录（相对顶层 model_dir）。"""
    cfg = _h3.get("model_config") or {}
    entry = cfg.get(model) or next(iter(cfg.values()), {})
    rel = entry.get("model_dir", ".")
    p = Path(rel)
    if p.is_absolute():
        return p
    return H3_MODEL_DIR / p


# --------------------------------------------------------------------------- #
# 音频 · Qwen3-TTS
# --------------------------------------------------------------------------- #
_tts = _cli("audio", "tts")
TTS_ROOT: Path = _resolve(_tts.get("root"))  # type: ignore[assignment]
TTS_EXE: Path = _resolve(_tts.get("exe"))  # type: ignore[assignment]
TTS_MODEL_DIR: Path = _resolve(_tts.get("model_dir"))  # type: ignore[assignment]
# 每块含音色模型 model 与 codec（共用组件按要求逐块书写）
TTS_MODELS: Dict[str, Dict[str, Optional[Path]]] = {
    mode: {
        "model": _rel(TTS_MODEL_DIR, m.get("model") if isinstance(m, dict) else None),
        "codec": _rel(TTS_MODEL_DIR, m.get("codec") if isinstance(m, dict) else None),
    }
    for mode, m in (_tts.get("model_config") or {}).items()
}
# 兼容旧引用：CLI 级 codec（取首块 codec）
_first_tts = next(iter(TTS_MODELS.values()), {})
TTS_CODEC: Optional[Path] = _first_tts.get("codec")

# --------------------------------------------------------------------------- #
# 图像超分 · Real-ESRGAN ncnn-vulkan
# --------------------------------------------------------------------------- #
_esr = _cli("upscale", "realesrgan")
REALESRGAN_MODEL_DIR: Path = _resolve(_esr.get("model_dir"))  # type: ignore[assignment]
REALESRGAN_EXE: Path = _resolve(_esr.get("exe"))  # type: ignore[assignment]
_esr_cfg = _esr.get("model_config") or {}

# Kandinsky ImageSR 2.0 潜空间超分（sd.cpp DGL 运行时）
_ksr = _cli("upscale", "kandinsky")
KANDINSKY_MODEL_DIR: Optional[Path] = _resolve(_ksr.get("model_dir"))
KANDINSKY_EXE: Optional[Path] = _resolve(_ksr.get("exe"))
KANDINSKY_SCRIPT: Optional[Path] = _rel(KANDINSKY_MODEL_DIR, _ksr.get("script"))
KANDINSKY_DIT: Optional[Path] = _rel(KANDINSKY_MODEL_DIR, _ksr.get("dit"))
KANDINSKY_VAE: Optional[Path] = _rel(KANDINSKY_MODEL_DIR, _ksr.get("vae"))
KANDINSKY_DEFAULT_FACTOR: int = int(_ksr.get("default_factor") or 2)
KANDINSKY_DEFAULT_CREATIVITY: int = int(_ksr.get("default_creativity") or 4)


def realesrgan_model(name: Optional[str] = None) -> str:
    """按模型名返回 ncnn 模型基名；缺失时回退到首个配置项。"""
    entry = _esr_cfg.get(name) or next(iter(_esr_cfg.values()), {})
    return str(entry.get("model") or "realesrgan-x4plus")

# --------------------------------------------------------------------------- #
# 共通 LLM · ninfer
# --------------------------------------------------------------------------- #
_ninfer = _cli("llm", "ninfer")
NINFER_DIR: Path = _resolve(_ninfer.get("dir"))  # type: ignore[assignment]
NINFER_EXE: Path = NINFER_DIR / _ninfer["exe"] if _ninfer.get("exe") else NINFER_DIR
_ninfer_model = _ninfer.get("model")
# 模型文件：绝对路径原样使用；相对路径相对项目根解析（与其他模型口径一致）
NINFER_MODEL: Optional[Path] = _resolve(_ninfer_model)  # type: ignore[assignment]


# ---- PE 提示词增强（llama-cli 单次子进程，非 server；I2I 带图 / T2I 纯文本）----
_llama = _cli("llm", "llama-cli")
PE_CLI_DIR: Optional[Path] = _resolve(_llama.get("dir"))
PE_CLI_EXE: Optional[Path] = (PE_CLI_DIR / _llama["exe"]) if (_llama.get("exe") and PE_CLI_DIR) else None
_pe_model_config: Dict[str, Any] = _llama.get("model_config", {}) or {}


def _pe_section(key: str) -> Dict[str, Any]:
    v = _pe_model_config.get(key)
    return v if isinstance(v, dict) else {}


# PE-I2I：带参考图的编辑指令增强
_i2i = _pe_section("pe_i2i")
PE_I2I_CLI_DIR = PE_CLI_DIR
PE_I2I_EXE = PE_CLI_EXE
PE_I2I_MODEL_DIR: Optional[Path] = _resolve(_i2i.get("model_dir"))
PE_I2I_MODEL: Optional[Path] = _rel(PE_I2I_MODEL_DIR, _i2i.get("model"))
PE_I2I_MMPROJ: Optional[Path] = _rel(PE_I2I_MODEL_DIR, _i2i.get("mmproj"))
PE_I2I_SYSTEM_PROMPT: Optional[Path] = _rel(PE_I2I_MODEL_DIR, _i2i.get("system_prompt"))
PE_I2I_DEVICE: str = str(_i2i.get("device", "Vulkan0"))
PE_I2I_CONTEXT: int = int(_i2i.get("context", 12288))
PE_I2I_MAX_TOKENS: int = int(_i2i.get("max_tokens", 1024))
PE_I2I_TEMP: float = float(_i2i.get("temperature", 1.0))
PE_I2I_TOP_P: float = float(_i2i.get("top_p", 0.95))
PE_I2I_TOP_K: int = int(_i2i.get("top_k", 20))
PE_I2I_TIMEOUT: int = int(_i2i.get("timeout", 120))

# PE-T2I：纯文生图提示词增强（无视觉塔 mmproj）
_t2i = _pe_section("pe_t2i")
PE_T2I_MODEL_DIR: Optional[Path] = _resolve(_t2i.get("model_dir"))
PE_T2I_MODEL: Optional[Path] = _rel(PE_T2I_MODEL_DIR, _t2i.get("model"))
PE_T2I_SYSTEM_PROMPT: Optional[Path] = _rel(PE_T2I_MODEL_DIR, _t2i.get("system_prompt"))
PE_T2I_DEVICE: str = str(_t2i.get("device", "Vulkan0"))
PE_T2I_CONTEXT: int = int(_t2i.get("context", 8192))
PE_T2I_MAX_TOKENS: int = int(_t2i.get("max_tokens", 1024))
PE_T2I_TEMP: float = float(_t2i.get("temperature", 1.0))
PE_T2I_TOP_P: float = float(_t2i.get("top_p", 0.95))
PE_T2I_TOP_K: int = int(_t2i.get("top_k", 20))
PE_T2I_TIMEOUT: int = int(_t2i.get("timeout", 120))


# 姿势库目录（姿势迁移模式选图；项目内静态资源，后端按文件名提供访问）
REF_POSE_DIR: Path = PROJECT_ROOT / "resources" / "ref_poses"


# decide · zero-shot 分类探针（CPU，读候选字母 logits + softmax）
_decide = _CONFIG.get("decide", {})
DECIDE_MODEL_DIR: Optional[Path] = _resolve(_decide.get("model_dir"))
DECIDE_MODEL_FILE: Optional[Path] = _rel(DECIDE_MODEL_DIR, _decide.get("model"))
DECIDE_CONFIG_FILE: Optional[Path] = (
    DECIDE_MODEL_DIR / "decision_config.json" if DECIDE_MODEL_DIR else None
)


def health_check() -> List[Dict[str, Any]]:
    """汇总各链路 CLI 与模型文件是否存在，便于启动排查 / 健康检查。

    返回条目：``{group, name, kind, path, exists}``。
    """
    items: List[Dict[str, Any]] = []

    def _add(group: str, name: str, kind: str, path: Optional[Path]) -> None:
        items.append(
            {
                "group": group,
                "name": name,
                "kind": kind,
                "path": str(path) if path else None,
                "exists": bool(path and path.exists()),
            }
        )

    _add("image", "sd-cli", "exe", SD_CPP_EXE)
    for model, entry in image_model_configs().items():
        comp = image_components(model)
        for key in _IMAGE_COMPONENT_KEYS:
            _add("image", f"{model} · {key}", "model", comp[key])

    _add("video", "h3 cli", "exe", H3_EXE)
    for model in (_h3.get("model_config") or {}):
        _add("video", f"h3 {model} model_dir", "dir", h3_model_dir(model))

    _add("audio", "tts cli", "exe", TTS_EXE)
    for mode, blk in TTS_MODELS.items():
        _add("audio", f"tts {mode} model", "model", blk.get("model"))
        _add("audio", f"tts {mode} codec", "model", blk.get("codec"))

    _add("upscale", "realesrgan model_dir", "dir", REALESRGAN_MODEL_DIR)
    for name in _esr_cfg:
        _add("upscale", f"realesrgan {name}", "model", REALESRGAN_MODEL_DIR / realesrgan_model(name))

    _add("upscale", "kandinsky cli", "exe", KANDINSKY_EXE)
    _add("upscale", "kandinsky script", "model", KANDINSKY_SCRIPT)
    _add("upscale", "kandinsky dit", "model", KANDINSKY_DIT)
    _add("upscale", "kandinsky vae", "model", KANDINSKY_VAE)

    _add("llm", "ninfer cli", "exe", NINFER_EXE)
    _add("llm", "ninfer model", "model", NINFER_MODEL)

    _add("llm", "pe-i2i cli", "exe", PE_I2I_EXE)
    _add("llm", "pe-i2i model", "model", PE_I2I_MODEL)
    _add("llm", "pe-i2i mmproj", "model", PE_I2I_MMPROJ)
    _add("llm", "pe-i2i system prompt", "model", PE_I2I_SYSTEM_PROMPT)

    _add("llm", "pe-t2i cli", "exe", PE_CLI_EXE)
    _add("llm", "pe-t2i model", "model", PE_T2I_MODEL)
    _add("llm", "pe-t2i system prompt", "model", PE_T2I_SYSTEM_PROMPT)

    _add("decide", "decision model", "model", DECIDE_MODEL_FILE)

    return items


# --------------------------------------------------------------------------- #
# 一键环境配置（modelscope 下载仓库）
# --------------------------------------------------------------------------- #
_setup = _CONFIG.get("setup", {})
SETUP_REPO: str = str(_setup.get("repo") or "a13038360154/agci-studio-all")
