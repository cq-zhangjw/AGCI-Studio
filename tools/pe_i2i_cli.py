# -*- coding: utf-8 -*-
"""Qwen-Image-2.1 PE-I2I 提示词增强 · 命令行自测入口（薄壳）。

核心封装在 ``utils/pe_i2i_util.py``，配置从 ``config.yaml -> llm.llama-cli.model_config.pe_i2i`` 读取；
本脚本仅用于命令行手工自测，后端链路请直接调用 ``utils.pe_i2i_util.PEI2IEnhancer``。

用法：
    python tools/pe_i2i_cli.py --image <图1> [--image <图2>] -p "把天空改成晚霞" [--out result.json]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# 项目根加入 sys.path，便于直接 python tools/pe_i2i_cli.py 运行
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from utils.pe_i2i_util import PEI2IEnhancer  # noqa: E402


def _main() -> None:
    ap = argparse.ArgumentParser(description="Qwen-Image-2.1 PE-I2I 提示词增强 CLI")
    ap.add_argument("--image", action="append", default=[], help="参考图，可重复传入")
    ap.add_argument("--instruction", "-p", required=True, help="用户编辑短指令")
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--out", help="可选：把结果 JSON 写入文件")
    args = ap.parse_args()

    enhancer = PEI2IEnhancer(
        log_callback=lambda line, level="info": print(f"[{level}] {line}"),
    )
    result = enhancer.enhance(
        images=[Path(p) for p in args.image],
        instruction=args.instruction,
        seed=args.seed,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.out:
        Path(args.out).write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )


if __name__ == "__main__":
    _main()
