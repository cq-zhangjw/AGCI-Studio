"""一键把作品库现有记录全部收录到主页。

- 记录级 pinned 置 True；图片级 images_pinned 每张图置 True。
- 不改变「新生成默认不收录」的产品策略；仅批量修正历史记录。
- 建议先停止后端服务再执行，避免 moofile 句柄 / 内存缓存冲突。

用法（项目根目录，venv python）：
    .venv/Scripts/python.exe tools/pin_all.py
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import config  # noqa: E402
from backend.app.works_store import WorksStore  # noqa: E402


def main() -> None:
    ws = WorksStore(config.DB_DIR)
    rows = ws.util.query_data(WorksStore._DB, {}, WorksStore._INDEXES)
    updated = 0
    images = 0
    with ws._lock:
        for rec in rows:
            imgs = list(rec.get("images") or [])
            if not imgs:
                continue
            img_pin = {im: True for im in imgs}
            rec["images_pinned"] = img_pin
            rec["pinned"] = True
            ws.util.delete_data(WorksStore._DB, {"stamp": rec["stamp"]}, WorksStore._INDEXES)
            ws.util.insert_data(WorksStore._DB, [rec], WorksStore._INDEXES)
            updated += 1
            images += len(imgs)
    print(f"[pin-all] 收录批次 {updated} 个，图片 {images} 张")


if __name__ == "__main__":
    main()
