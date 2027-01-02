"""Qwen-Image-2.1 GGUF 推理服务封装（sd.cpp CLI 子进程，零 torch 依赖）。

底层为 stable-diffusion.cpp GGUF 引擎（sd-cli.exe 子进程），与
utils.qwen_21_gguf_util.QwenImage21Util 接口兼容。
"""

import gc
import sys
from pathlib import Path
from typing import Callable, List, Optional

from .. import config

# 使 utils 可导入
_PROJECT_ROOT = config.PROJECT_ROOT
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from utils.qwen_21_gguf_util import QwenImage21Util  # noqa: E402
from utils import image_alpha  # noqa: E402
from utils import paths  # noqa: E402

from PIL import Image  # noqa: E402

_utils: dict[str, QwenImage21Util] = {}


def _is_qwen_image(model: str) -> bool:
    """是否为 qwen-image 系列（PE 提示词增强仅对该系列生效）。"""
    return bool(model) and model.startswith("qwen-image")


def get_util(model: str = "qwen-image-2.1") -> QwenImage21Util:
    """按模型名返回 GGUF 引擎（各模型各自缓存一个单例）。

    组件来自 config.yaml 的 ``image.sd-cli.model_config[model]``；
    未知模型名由 paths 回退到首个配置项。
    """
    if model in _utils:
        return _utils[model]
    comp = paths.image_components(model)
    sampling = paths.image_sampling(model)
    meta = paths.image_model_meta(model)
    lora = paths.image_lora(model)
    util = QwenImage21Util(
        output_root=config.OUTPUT_DIR,
        diffusion_model=comp["diffusion"],
        llm=comp["llm"],
        llm_vision=comp["llm_vision"],
        vae=comp["vae"],
        tokenizer=comp["tokenizer"],
        default_steps=sampling["steps"] or 20,
        default_cfg_scale=sampling["cfg"],
        default_sampler=sampling["sampler"],
        default_flow_shift=sampling["flow_shift"],
        default_sigmas=sampling["sigmas"],
        diffusion_fa=bool(meta.get("diffusion_fa")),
        lora_dir=lora["dir"],
        lora=lora["spec"],
    )
    # 配置留空即表示该模型不需要视觉塔 / tokenizer，覆盖封装层的默认兜底
    util.llm_vision = comp["llm_vision"]
    util.tokenizer = comp["tokenizer"]
    _utils[model] = util
    return util


def _steps_for(task) -> int:
    """取任务参数中的采样步数。"""
    return int(task.payload["num_inference_steps"])


def _cb(task, cb: Optional[Callable[[int, int], None]] = None):
    """包装 util 进度回调 -> 更新 TaskInfo（支持 GGUF 中途预览图）。

    preview 为本地绝对路径，需转成 /api/outputs/<stamp>/<filename> 可访问 URL，
    否则前端 <img> 无法加载。
    """
    import re

    _STAMP_RE = re.compile(r"(\d{8}_\d{6})")

    def _preview_url(p: Optional[str]) -> Optional[str]:
        if not p:
            return None
        s = str(p).replace("\\", "/")
        m = _STAMP_RE.search(s)
        if m:
            return f"/api/outputs/{m.group(1)}/{s.rstrip('/').rsplit('/', 1)[-1]}"
        return s

    def wrapper(step: int, total: int, preview: Optional[str] = None):
        task.set_progress(step, total, "sampling", preview_url=_preview_url(preview))
        if cb is not None:
            cb(step, total)

    return wrapper


def _preview_interval(steps: int) -> int:
    """GGUF 采样中途预览自适应：步数足够长才启用（短任务 VAE 解码开销占比过大）。"""
    return max(2, int(steps) // 5) if int(steps) >= 12 else 0


def is_loaded(model: str = "qwen-image-2.1") -> bool:
    """GGUF 子进程引擎无持久驻留；util 构造后即可用（首次生成时加载）。"""
    return model in _utils


def unload() -> None:
    """释放 util（子进程退出时自动释放显存）。"""
    _utils.clear()
    gc.collect()


def text_to_image(task) -> List[Path]:
    util = get_util(task.payload.get("model", "qwen-image-2.1"))
    util.log_callback = task.add_log
    p = task.payload
    steps = _steps_for(task)

    # PE-T2I 前置增强（文生图）：先把短词扩写成结构化英文长提示词，再喂扩散模型。
    # 仅 qwen-image 系列生效；失败回退原提示词，不阻塞出图。
    if p.get("use_pe") and _is_qwen_image(p.get("model", "qwen-image-2.1")):
        from utils import pe_i2i_util

        try:
            task.add_log("PE-T2I 提示词增强中…")
            enhancer = pe_i2i_util.PET2IEnhancer(log_callback=task.add_log)
            pe_result = enhancer.enhance(p["prompt"], seed=p.get("seed"))
            rewritten = (pe_result.get("rewritten_prompt") or "").strip()
            if rewritten:
                p["optimized_prompt"] = rewritten
                p["prompt"] = rewritten
                task.add_log("PE-T2I 增强完成，使用改写后提示词")
            else:
                p["optimized_prompt"] = ""
                task.add_log("PE-T2I 未返回有效改写，回退原指令", "warn")
        except Exception as exc:  # noqa: BLE001
            p["optimized_prompt"] = ""
            task.add_log(f"PE-T2I 增强失败，回退原指令: {exc}", "warn")

    result = util.text_to_image(
        prompt=p["prompt"],
        negative_prompt=p.get("negative_prompt"),
        width=p["width"],
        height=p["height"],
        num_inference_steps=steps,
        seed=p.get("seed"),
        cfg_scale=p.get("guidance_scale"),
        progress_callback=_cb(task),
        preview_interval=_preview_interval(steps),
    )
    task.elapsed_seconds = _read_record(result["prompt_record"], "elapsed_seconds")
    task.steps_per_second = _read_record(result["prompt_record"], "steps_per_second")
    task.model_load_seconds = _read_record(result["prompt_record"], "model_load_seconds")
    return result["images"]


def edit_image(task, image_path: Path, mark_path: Optional[Path], mask_path: Optional[Path]) -> List[Path]:
    """编辑：多图融合（_image_paths）→ 传列表；单图有 mask/mark → precise_edit；无标注 -> 全图编辑。"""
    util = get_util(task.payload.get("model", "qwen-image-2.1"))
    util.log_callback = task.add_log
    p = task.payload
    steps = _steps_for(task)
    kwargs = dict(
        prompt=p["prompt"],
        num_inference_steps=steps,
        seed=p.get("seed"),
        cfg_scale=p.get("guidance_scale"),
        width=p.get("width"),
        height=p.get("height"),
        progress_callback=_cb(task),
        preview_interval=_preview_interval(steps),
    )
    image_paths: list = p.get("_image_paths") or []

    # PE-I2I 前置增强（姿势迁移 / 图像精修等）：先把短指令 + 参考图扩写成结构化提示词，再喂扩散模型。
    # 参考图顺序即 <image1>/<image2>：image1=人物主体，image2=姿势参考。
    # 精修单图（_image_path）同样作为 PE 参考图传入。
    pe_ref_paths = list(image_paths)
    if not pe_ref_paths and image_path is not None:
        pe_ref_paths = [str(image_path)]
    if p.get("use_pe") and pe_ref_paths and _is_qwen_image(p.get("model", "")):
        from utils import pe_i2i_util

        try:
            task.add_log("PE-I2I 提示词增强中…")
            enhancer = pe_i2i_util.PEI2IEnhancer(log_callback=task.add_log)
            pe_result = enhancer.enhance(pe_ref_paths, p["prompt"], seed=p.get("seed"))
            rewritten = (pe_result.get("rewritten_prompt") or "").strip()
            if rewritten:
                p["optimized_prompt"] = rewritten
                p["prompt"] = rewritten
                kwargs["prompt"] = rewritten
                task.add_log("PE-I2I 增强完成，使用改写后提示词")
            else:
                p["optimized_prompt"] = ""
                task.add_log("PE-I2I 未返回有效改写，回退原指令", "warn")
        except Exception as exc:  # noqa: BLE001
            p["optimized_prompt"] = ""
            task.add_log(f"PE-I2I 增强失败，回退原指令: {exc}", "warn")
    # 参考图编辑模型（FLUX.2 / FLUX.3 Klein、LongCat-Image-Edit），不支持 Qwen 专用的画圈/遮罩局部标注，统一走参考图全图编辑
    _FLUX_REF_MODELS = {"flux-2-klein-9b", "flux-3-klein", "longcat-image-edit"}
    is_flux = task.payload.get("model") in _FLUX_REF_MODELS
    if len(image_paths) > 1:
        # 多图融合：多图输入 + 编辑指令
        result = util.edit_image(
            image=[Path(x) for x in image_paths],
            **kwargs,
        )
    elif not is_flux and (mask_path is not None or mark_path is not None):
        result = util.precise_edit(
            image=str(image_path),
            mark=str(mark_path) if mark_path else None,
            mask=str(mask_path) if mask_path else None,
            annotation_style=p.get("annotation_style", "mask" if mask_path else "circle"),
            composite=bool(p.get("composite", True)),
            feather=int(p.get("feather", 20)),
            **kwargs,
        )
    else:
        result = util.edit_image(
            prompt=p["prompt"],
            image=str(image_path),
            num_inference_steps=steps,
            seed=p.get("seed"),
            width=p.get("width"),
            height=p.get("height"),
            progress_callback=_cb(task),
            preview_interval=_preview_interval(steps),
        )
    task.elapsed_seconds = _read_record(result["prompt_record"], "elapsed_seconds")
    task.steps_per_second = _read_record(result["prompt_record"], "steps_per_second")
    task.model_load_seconds = _read_record(result["prompt_record"], "model_load_seconds")
    _tag_mode(result, p.get("mode"))
    _save_marks(result, p.get("marks"))
    _copy_inputs_as_source(result, image_path, image_paths)
    return result["images"]


def koutu(task, image_path: Path, mark_path: Optional[Path] = None) -> List[Path]:
    """抠图：Qwen-Image-2.1（20 步）+ koutu LoRA 重绘为白底素材，再转透明 RGBA。

    - 有画面标记时把"红框图"作为参考图（引导模型关注选定主体），否则用原图
    - 输出尺寸继承输入图；产出先落白底 PNG，再就地转成透明底
    """
    util = get_util(task.payload.get("model", "qwen-image-2.1-koutu"))
    util.log_callback = task.add_log
    p = task.payload
    steps = _steps_for(task)
    ref = str(mark_path) if mark_path else str(image_path)
    result = util.edit_image(
        prompt=p["prompt"],
        image=ref,
        width=p.get("width"),
        height=p.get("height"),
        num_inference_steps=steps,
        seed=p.get("seed"),
        cfg_scale=p.get("guidance_scale"),
        progress_callback=_cb(task),
        preview_interval=_preview_interval(steps),
    )
    # 白底 -> 透明（模型 alpha 有效则沿用，否则按背景 flood fill 抠）
    thresh = int(p.get("cutout_thresh") or 16)
    feather = float(p.get("cutout_feather") or 2.0)
    for path in result["images"]:
        try:
            src = Image.open(path).convert("RGBA")
            cut = image_alpha.white_to_alpha(src, thresh=thresh, feather=feather)
            cut.save(path, format="PNG")
            stats = image_alpha.cutout_stats(cut)
            task.add_log(
                f"[koutu] {Path(path).name} 透明占比 {stats['transparent_ratio']:.1%}"
                f" alpha_min={stats['alpha_min']}",
                "INFO",
            )
        except Exception as exc:  # noqa: BLE001
            task.add_log(f"[koutu] alpha 处理失败: {exc}", "WARN")
    task.elapsed_seconds = _read_record(result["prompt_record"], "elapsed_seconds")
    task.steps_per_second = _read_record(result["prompt_record"], "steps_per_second")
    task.model_load_seconds = _read_record(result["prompt_record"], "model_load_seconds")
    _tag_mode(result, p.get("mode") or "koutu")
    _save_marks(result, p.get("marks"))
    _copy_inputs_as_source(result, image_path)
    return result["images"]


def _save_marks(result: dict, marks_json: Optional[str]) -> None:
    """把精修标注（框坐标 + 描述 + 用户手写提示词）存到产物目录，供历史回看复原。"""
    if not marks_json:
        return
    run_dir = result.get("run_dir")
    if not run_dir:
        return
    try:
        Path(run_dir, "marks.json").write_text(marks_json, encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def _tag_mode(result: dict, mode: Optional[str]) -> None:
    """把业务模式（如 refine 图像精修）写进 input_prompt.txt 的 params 段。

    历史画廊按 `params.mode` 隔离「图像精修」与「图像编辑」，避免两侧记录互相串台。
    """
    if not mode or mode == "edit":
        return
    record = result.get("prompt_record")
    if not record:
        return
    try:
        with Path(record).open("a", encoding="utf-8") as fh:
            fh.write(f"\nmode: {mode}\n")
    except Exception:  # noqa: BLE001
        pass


def outpaint(task, image_path: Path) -> List[Path]:
    util = get_util(task.payload.get("model", "qwen-image-2.1"))
    util.log_callback = task.add_log
    p = task.payload
    steps = _steps_for(task)
    result = util.outpaint(
        prompt=p["prompt"],
        image=str(image_path),
        target_ratio=p["target_ratio"],
        direction=p.get("direction", "right"),
        canvas_fill=p.get("fill", "edge"),
        num_inference_steps=steps,
        seed=p.get("seed"),
        cfg_scale=p.get("guidance_scale"),
        progress_callback=_cb(task),
        preview_interval=_preview_interval(steps),
    )
    task.elapsed_seconds = _read_record(result["prompt_record"], "elapsed_seconds")
    task.steps_per_second = _read_record(result["prompt_record"], "steps_per_second")
    task.model_load_seconds = _read_record(result["prompt_record"], "model_load_seconds")
    return result["images"]


def _read_record(record_path: Path, key: str) -> Optional[float]:
    try:
        text = record_path.read_text(encoding="utf-8")
        for line in text.splitlines():
            line = line.strip()
            if line.startswith(f"{key}:"):
                raw = line.split(":", 1)[1].strip()
                return float(raw)
    except Exception:  # noqa: BLE001
        return None
    return None


def _copy_inputs_as_source(result: dict, image_path: Optional[Path], image_paths: Optional[list] = None) -> None:
    """把编辑/放大的输入原图复制进结果批次，供历史卡片/对比回显（_input_original 系列）。"""
    import shutil

    run_dir = Path(result.get("run_dir", ""))
    if not run_dir.is_dir():
        return
    inputs: list = [Path(x) for x in (image_paths or [])] if image_paths else []
    if image_path is not None:
        inputs.insert(0, Path(image_path))
    for i, src in enumerate(inputs):
        if src and src.is_file():
            name = "_input_original.png" if i == 0 else f"_input_original_{i}.png"
            try:
                dest = run_dir / name
                if not dest.exists():
                    shutil.copy2(src, dest)
            except Exception:  # noqa: BLE001
                pass
