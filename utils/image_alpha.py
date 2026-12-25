"""白底图转透明 PNG。

sd-cli 产出的 PNG 是 RGBA，但 alpha 通常全 255（模型只在个别 seed 下才输出
真 alpha）。为保证"抠图模式"稳定出透明底，这里做后处理：

1. 若图本身已有有效 alpha（非 255 比例 > 3%），直接沿用；
2. 否则从四边向内 flood fill 撒背景标记，只吃掉与边缘连通的背景区域，
   主体内部的白色（例如白鞋、白床垫）不会被误判；
3. alpha 做轻微羽化，并对半透明边缘做去白边（color decontamination）。

纯 PIL + numpy，不引入额外依赖。
"""

from __future__ import annotations

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

_MARK = (255, 0, 255)  # flood fill 背景标记色
_MARK_ARR = np.array(_MARK, dtype=np.uint8)


def has_valid_alpha(img: Image.Image, min_ratio: float = 0.03) -> bool:
    """图片是否自带可用的透明度。

    sd-cli 输出的 RGBA 常出现 alpha=252/253 这种压缩噪声，肉眼仍是不透明，
    因此只有 alpha 明显低于 240 的像素占比超过阈值才算"真 alpha"。
    """
    if img.mode not in ("RGBA", "LA"):
        return False
    alpha = np.asarray(img.convert("RGBA"))[:, :, 3]
    return float((alpha < 240).mean()) > min_ratio


def _background_mask(rgb: Image.Image, thresh: int) -> np.ndarray:
    """从四角与四边中点 flood fill，返回"与边缘连通的背景"布尔掩码。"""
    w, h = rgb.size
    work = rgb.copy()
    seeds = [
        (0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1),
        (w // 2, 0), (w // 2, h - 1), (0, h // 2), (w - 1, h // 2),
    ]
    for seed in seeds:
        if work.getpixel(seed) == _MARK:
            continue
        ImageDraw.floodfill(work, seed, _MARK, thresh=thresh)
    arr = np.asarray(work)
    return np.all(arr == _MARK_ARR, axis=2)


def white_to_alpha(
    img: Image.Image,
    thresh: int = 16,
    feather: float = 2.0,
    decontaminate: bool = True,
) -> Image.Image:
    """把白底（或任意纯色底）图转成透明底 RGBA。

    Args:
        thresh: flood fill 容差（0-255）。背景有轻微噪点/渐变时调大。
        feather: alpha 羽化半径（像素），0 表示不做。
        decontaminate: 是否对半透明边缘去白边。
    """
    rgba = img.convert("RGBA")
    if has_valid_alpha(rgba):
        return rgba

    rgb = rgba.convert("RGB")
    bg = _background_mask(rgb, thresh)
    if not bg.any():
        return rgba  # 整图都不像背景，原样返回

    alpha = np.where(bg, 0, 255).astype(np.uint8)
    alpha_img = Image.fromarray(alpha, mode="L")
    if feather > 0:
        alpha_img = alpha_img.filter(ImageFilter.GaussianBlur(feather))
    alpha_smooth = np.asarray(alpha_img).astype(np.float32)

    out_rgb = np.asarray(rgb).astype(np.float32)
    if decontaminate:
        # 背景色估计：被标记为纯背景的像素中位数
        bg_rgb = np.median(out_rgb[bg], axis=0)
        a = (alpha_smooth / 255.0)[:, :, None]
        # C = a*F + (1-a)*B  =>  F = (C - (1-a)*B) / a
        fg = (out_rgb - bg_rgb[None, None, :] * (1.0 - a)) / np.maximum(a, 1e-3)
        out_rgb = np.where(a > 0.02, fg, out_rgb)
        out_rgb = np.clip(out_rgb, 0, 255)

    result = np.dstack([out_rgb.astype(np.uint8), alpha_smooth.astype(np.uint8)])
    return Image.fromarray(result, mode="RGBA")


def cutout_stats(img: Image.Image) -> dict:
    """返回抠图统计：透明像素占比与 alpha 最小值，便于任务日志落盘。"""
    if img.mode != "RGBA":
        return {"transparent_ratio": 0.0, "alpha_min": 255}
    alpha = np.asarray(img)[:, :, 3]
    return {
        "transparent_ratio": round(float((alpha < 250).mean()), 4),
        "alpha_min": int(alpha.min()),
    }


def flatten_on_white(img: Image.Image) -> Image.Image:
    """把透明图铺到白底上，供不支持 alpha 的预览场景使用。"""
    rgba = img.convert("RGBA")
    canvas = Image.new("RGB", rgba.size, (255, 255, 255))
    canvas.paste(rgba, mask=rgba.split()[3])
    return canvas
