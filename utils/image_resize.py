"""图像尺寸安全调节共通方法。

解决用户提供的参考图过大、导致 AI 编辑 / 多图融合时显存不足的问题：

    1. 边界缩小：参考图任一边超过 ``max_side``（默认 1280）时，等比缩到
       长边 ≤ 边界；未超界则原样保留，避免无谓画质损失。
    2. 送入 AI 编辑：以缩小后的小图跑推理，降低显存 / 内存占用。
    3. 结果还原：编辑产出后，优先用超分模型放大，再缩回原始尺寸；
       超分不可用时降级为几何缩放，保证编辑结果不丢失。

纯几何部分不依赖外部引擎；超分回放大通过传入的 ``RealESRGANUtil`` 完成，
本模块对其只做鸭子类型调用，避免循环依赖。
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple, Union

from PIL import Image

DEFAULT_MAX_SIDE = 1280
# sd-cli 要求边长为 32 的倍数；缩小后的送入模型尺寸向下对齐到 32。
SIZE_ALIGN = 32

Size = Tuple[int, int]

ImageInput = Union[str, Path, Image.Image]


def fit_scale(size: Size, max_side: int = DEFAULT_MAX_SIDE) -> float:
    """等比缩放比：长边 ≤ max_side 时返回 1.0；否则返回 max_side / 长边。"""
    w, h = size
    longest = max(w, h)
    if longest <= 0 or longest <= max_side:
        return 1.0
    return max_side / longest


def _align_to_32(size: Size) -> Size:
    """向下对齐到 32 的倍数（最小 32），保证送入 CLI 的边长合规。"""
    w, h = size
    aligned = (max(SIZE_ALIGN, (w // SIZE_ALIGN) * SIZE_ALIGN),
               max(SIZE_ALIGN, (h // SIZE_ALIGN) * SIZE_ALIGN))
    return aligned


def plan_generation_size(
    target_w: int,
    target_h: int,
    max_side: int = DEFAULT_MAX_SIDE,
) -> dict:
    """规划底层生成尺寸：目标长边超界时等比缩到 ``<=max_side``（对齐 32），
    产出后再超分还原到目标尺寸。

    返回 dict:
        ``target`` : 请求 / 显示 / 存储使用的目标尺寸 ``(w, h)``
        ``gen``   : 实际送入扩散模型的尺寸 ``(w, h)``（<=max_side，对齐 32）
        ``scale`` : 目标 -> 生成的缩放比（<=1.0；1.0 表示未缩小）
        ``upscale``: 是否需要产出后超分还原到 ``target``
    """
    target = (int(target_w), int(target_h))
    scale = fit_scale(target, max_side)
    if scale < 1.0:
        gen_w = max(SIZE_ALIGN, round(target[0] * scale) // SIZE_ALIGN * SIZE_ALIGN)
        gen_h = max(SIZE_ALIGN, round(target[1] * scale) // SIZE_ALIGN * SIZE_ALIGN)
        return {"target": target, "gen": (gen_w, gen_h), "scale": scale, "upscale": True}
    return {"target": target, "gen": target, "scale": 1.0, "upscale": False}


def shrink_to_bounds(
    image: ImageInput,
    max_side: int = DEFAULT_MAX_SIDE,
    align: bool = True,
) -> Tuple[Image.Image, dict]:
    """把参考图缩到边界内。

    返回 ``(img, meta)``：
        - ``meta["original_size"]`` 原始 ``(w, h)``
        - ``meta["target_size"]``  送入模型的 ``(w, h)``
        - ``meta["scale"]``         实际缩放比（1.0 表示未缩小）
        - ``meta["resized"]``       是否发生了缩小

    未超界时原样返回（不做 resize，避免无谓画质损失）。
    """
    if isinstance(image, (str, Path)):
        img = Image.open(image).convert("RGB")
    else:
        img = image.convert("RGB")

    original: Size = img.size
    scale = fit_scale(original, max_side)
    if scale < 1.0:
        target = (max(1, round(original[0] * scale)),
                  max(1, round(original[1] * scale)))
        if align:
            target = _align_to_32(target)
        img = img.resize(target, Image.LANCZOS)
    else:
        target = original

    meta = {
        "original_size": original,
        "target_size": target,
        "scale": scale,
        "resized": target != original,
    }
    return img, meta


def resize_to_size(image: Image.Image, target_size: Size) -> Image.Image:
    """几何缩回指定尺寸（LANCZOS）；尺寸一致时原样返回。"""
    if image.size == target_size:
        return image
    return image.resize(target_size, Image.LANCZOS)


def upscale_back(
    edited: ImageInput,
    original_size: Size,
    upscale_util=None,
    tile_size: int = 0,
    output_dir: Optional[Union[str, Path]] = None,
) -> Image.Image:
    """把编辑结果还原到原始尺寸。

    优先用传入的超分工具（``RealESRGANUtil``，鸭子类型）4x 放大后，
    再 LANCZOS 缩回 ``original_size``；``upscale_util`` 缺失或超分失败时
    降级为直接 LANCZOS 缩回，保证结果不丢。

    返回还原后的 ``PIL.Image``（调用方负责落盘覆盖）。
    """
    if isinstance(edited, (str, Path)):
        edited_img = Image.open(edited).convert("RGB")
    else:
        edited_img = edited.convert("RGB")

    if edited_img.size == original_size:
        return edited_img

    if upscale_util is not None:
        try:
            result = upscale_util.upscale_image(
                image=edited_img,
                scale=4,
                tile_size=tile_size,
                output_dir=output_dir,
            )
            images = result.get("images") if result else None
            if images:
                sr = Image.open(images[0]).convert("RGB")
                return resize_to_size(sr, original_size)
        except Exception:  # noqa: BLE001
            # 超分不可用 / 执行失败：降级几何缩回，不中断编辑链路。
            pass

    return resize_to_size(edited_img, original_size)
