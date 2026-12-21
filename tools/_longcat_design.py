"""LongCat-Image 中文设计排版测试（经后端封装层，直出 outputs）。

用法：
    .venv/Scripts/python.exe tools/_longcat_design.py [起始序号]
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services import qwen_service  # noqa: E402

PROMPTS = [
    # 1 国潮新春海报
    "国潮风格新春贺岁海报，红金配色，背景是层叠的写意山水与祥云纹样，画面上方主标题用大号书法字写着“山河锦绣”，下方副标题写着“新春贺岁 · 万象更新”，右下角点缀梅花与灯笼，排版对称庄重，留白得当，高端商业海报设计，写实细腻，高清渲染。",
    # 2 极简品牌封面
    "极简主义品牌封面，大面积米白留白，正中偏上放置黑色无衬线大标题“极简之上”，下方一行小字英文“LESS IS MORE”，底部一条细灰色横线，构图克制，高级杂志排版，柔和自然光，纸张质感，干净通透，高清。",
    # 3 茶饮广告
    "新茶饮广告海报，青瓷茶杯与舒展的绿茶嫩叶置于原木桌面，暖绿色调，画面左侧竖排书法标题“一叶知春”，右上角小字写着“新茶上市 · 明前采摘”，柔和侧光，浅景深，构图雅致，商业摄影级质感，高清渲染。",
]


def main() -> int:
    start = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    util = qwen_service.get_util("longcat-image")
    for i, prompt in enumerate(PROMPTS, 1):
        if i < start:
            continue
        res = util.text_to_image(
            prompt=prompt,
            width=1280,
            height=720,
            num_inference_steps=28,
            seed=1000 + i,
            output_dir=f"outputs/longcat_design_{i:02d}",
        )
        print(f"[{i}] {res['images']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
