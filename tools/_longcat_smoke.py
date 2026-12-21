"""LongCat-Image 冒烟测试：经后端封装层跑一条短步数文生图。"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.services import qwen_service  # noqa: E402


def main() -> int:
    util = qwen_service.get_util("longcat-image")
    res = util.text_to_image(
        prompt="一只红色陶瓷茶壶放在浅色木质桌面上，午后柔和阳光，背景干净，写实摄影，画面右上角写着“LongCat”",
        width=512,
        height=384,
        num_inference_steps=12,
        seed=43,
        output_dir="outputs/_longcat_smoke",
    )
    print("IMAGES:", res["images"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
