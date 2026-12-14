"""引擎 / 模型路径排查脚本。

用法：
    .venv\\Scripts\\python.exe check_paths.py

逐项检查 config.yaml 配置的 CLI 可执行文件与模型文件是否存在，
便于定位「模型没找到」类问题。
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from utils import paths  # noqa: E402


def main() -> int:
    items = paths.health_check()
    missing = [i for i in items if not i["exists"]]

    for i in items:
        flag = "OK  " if i["exists"] else "MISS"
        print(f"{flag} {i['group']:9} {i['name']:18} {i['path']}")

    print()
    if missing:
        print(f"共 {len(missing)} 项缺失：请在 config.yaml 中修正对应路径，或将模型放到该路径。")
        return 1

    print("全部 CLI 与模型文件均已就位。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
