"""下架 ERNIE-Image / ERNIE-Image Turbo：清理任务库、作品库记录与产物文件。

- 任务库（db）：删除 model 命中 ernie 的任务记录。
- 作品库（works）：删除 model / params.model 命中 ernie 的批次记录，
  并回收 db/images、outputs 下对应媒体文件与空目录。
- 仅清理数据，不触碰模型权重目录与代码配置（入口下架另见 config.yaml / paths.py）。

用法（项目根目录，先停后端）：
    .venv/Scripts/python.exe tools/drop_ernie.py
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import config  # noqa: E402
from backend.app.db_store import DbStore  # noqa: E402
from backend.app.works_store import WorksStore  # noqa: E402

TARGETS = ("ernie",)


def _is_ernie(*vals: object) -> bool:
    for v in vals:
        if v and "ernie" in str(v).lower():
            return True
    return False


def main() -> None:
    tasks = DbStore(config.DB_DIR)
    works = WorksStore(config.DB_DIR)

    # 1) 任务库
    task_rows = tasks.load_tasks(100000)
    dropped_tasks = 0
    for r in task_rows:
        pr = r.get("params") or {}
        if _is_ernie(pr.get("model"), r.get("model")):
            tasks.delete_task(r["id"])
            dropped_tasks += 1

    # 2) 作品库
    rows = works.util.query_data(WorksStore._DB, {}, WorksStore._INDEXES)
    dropped_records = 0
    dropped_images = 0
    freed_bytes = 0
    for rec in rows:
        pr = rec.get("params") or {}
        if not _is_ernie(rec.get("model"), pr.get("model")):
            continue
        stamp = rec.get("stamp")
        for image in rec.get("images") or []:
            before = 0
            for p in (works.image_file(stamp, image), works.legacy_file(stamp, image)):
                if p.is_file():
                    before += p.stat().st_size
            works.remove_files(stamp, image)
            dropped_images += 1
            freed_bytes += before
        works.util.delete_data(WorksStore._DB, {"stamp": stamp}, WorksStore._INDEXES)
        dropped_records += 1

    print(f"[drop-ernie] 任务记录删除 {dropped_tasks} 条")
    print(f"[drop-ernie] 作品批次删除 {dropped_records} 个，图片 {dropped_images} 张，"
          f"释放文件 {freed_bytes / 1024 / 1024:.2f} MB")


if __name__ == "__main__":
    main()
