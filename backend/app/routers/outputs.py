"""历史输出画廊接口。"""

import datetime
import json
import re
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from .. import config
from ..gallery_store import get_gallery_store
from ..works_store import _stamp_to_iso

router = APIRouter(prefix="/api/outputs", tags=["outputs"])

_STAMP_RE = re.compile(r"^\d{8}_\d{6}$")
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
_VIDEO_EXTS = config.VIDEO_EXTS
_AUDIO_EXTS = config.AUDIO_EXTS
_MEDIA_EXTS = _IMAGE_EXTS | _VIDEO_EXTS | _AUDIO_EXTS


def _parse_prompt_file(prompt_file: Path) -> tuple[str, dict | None]:
    """解析 input_prompt.txt。

    支持三种格式：
      1) 纯提示词文本 → prompt=原文, params=None
      2) "[prompt] X [params] k1: v1 k2: v2 ..." → 拆出纯提示词与参数字典
      3) "X\n\n[params]\nkey: value\n..." → 拆出纯提示词与参数字典
    """

    def kv(s: str) -> dict:
        params: dict = {}
        for line in s.splitlines():
            if ":" in line:
                k, _, v = line.partition(":")
                params[k.strip()] = v.strip()
        return params

    try:
        text = prompt_file.read_text(encoding="utf-8").strip()
    except Exception:  # noqa: BLE001
        return "", None
    if not text:
        return "", None
    if text.startswith("[prompt]"):
        rest = text[len("[prompt]") :].strip()
    else:
        rest = text
    # 换行 [params]（兼容 "X\n\n[params]\nkey: v" 与 "[prompt] X\n\n[params]..."）
    m = re.split(r"\n?\[params\]\s*\n?", rest, maxsplit=1, flags=re.IGNORECASE)
    if len(m) == 2:
        return m[0].strip(), kv(m[1]) or None
    # 单行 "[prompt] X [params] k: v"
    if text.startswith("[prompt]"):
        marker = " [params]"
        if marker in rest:
            p_part, _, param_part = rest.partition(marker)
            prompt = p_part.strip()
            return prompt, kv(param_part) or None
    return rest.strip(), None


@router.get("")
def list_outputs(
    limit: int = Query(50, ge=1, le=1000),
    pinned: int = Query(0, ge=0, le=1),
    category: Optional[str] = Query(None),
    type: Optional[str] = Query(None),
):
    """历史输出画廊。

    主数据源：db 作品库（works 记录，图片在 db/images，pinned 状态在 images_pinned）；
    兼容数据源：outputs/ 历史批次（未收编的遗留目录）。
    """
    from ..works_store import get_works_store

    ws = get_works_store()
    runs = []
    total = 0  # 完整匹配数（不随 limit 截断，供前端统计展示）
    seen_stamps: set[str] = set()
    # type 支持逗号分隔多类型（如图像/视频分开拉取）
    types = {t.strip() for t in (type or "").split(",") if t.strip()}

    # 1) db 作品库（正式产物）：一次取足（500 上限覆盖当前规模），收集后统一截断，total 为真实完整数
    # 注意：这里不能在 DB 层做 pinned_only 过滤。未收录（pinned=False）的批次若被过滤掉，
    # 其 stamp 不会登记进 seen_stamps，遗留 outputs 分支就会把它当作“未收编目录”按默认收录语义重新捞上主页。
    # 因此先取全部已收编记录并登记 stamp，是否展示交给下方内存里的 pins 过滤。
    for rec in ws.list_records(1000, pinned_only=False):
        stamp = str(rec.get("stamp", ""))
        if not stamp:
            continue
        # 已收编批次一律先登记，避免遗留分支重复展示（无论是否收录到主页）
        seen_stamps.add(stamp)
        if types and str(rec.get("type", "")) not in types:
            continue
        if category and rec.get("category") != category:
            continue
        images_all = [i for i in (rec.get("images") or []) if "_preview" not in i and ws.resolve_image(stamp, i)]
        if not images_all:
            continue
        img_pin: dict = rec.get("images_pinned") or {}
        # 默认收录状态取记录级 pinned（新生成默认 False → 不收录，手动 ★ 后 True）
        default_pin = bool(rec.get("pinned", True))
        pins = [img_pin.get(i, default_pin) for i in images_all]
        shown = images_all if not pinned else [i for i, ok in zip(images_all, pins) if ok]
        if not shown:
            continue
        total += 1
        # 原图/参考音频副本（编辑/放大存 _input_original[_N].png，音色克隆存 _input_original.wav，_ 前缀不进产物列表）
        sources: list[str] = []
        for snap_ext in (".png", ".wav", ".mp3"):
            first = f"_input_original{snap_ext}"
            if ws.resolve_image(stamp, first) or (config.OUTPUT_DIR / stamp / first).is_file():
                sources.append(first)
            for idx in range(1, 10):
                cand = f"_input_original_{idx}{snap_ext}"
                if ws.resolve_image(stamp, cand) or (config.OUTPUT_DIR / stamp / cand).is_file():
                    sources.append(cand)
                else:
                    break
        source = sources[0] if sources else ""
        runs.append(
            {
                "stamp": stamp,
                "type": rec.get("type", ""),
                "path": f"/api/outputs/{stamp}",
                "images": shown,
                "pinned": pins if not pinned else [True] * len(shown),
                "prompt": rec.get("prompt", ""),
                "params": rec.get("params") or None,
                "category": rec.get("category", "landscape"),
                "created_at": rec.get("created_at", ""),
                "source": source,
                "sources": sources,
                "task_id": rec.get("task_id") or None,
            }
        )

    # 2) 遗留 outputs/ 批次（未收编；无类型标记，type 过滤时跳过）
    if types:
        return {"runs": _attach_marks(runs[:limit]), "total": total}
    output_dir = config.OUTPUT_DIR
    if output_dir.is_dir():
        unpinned_all = get_gallery_store().unpinned_set()
        for d in sorted(output_dir.iterdir(), reverse=True):
            if not d.is_dir() or not _STAMP_RE.match(d.name) or d.name in seen_stamps:
                continue
            images = sorted(
                p.name
                for p in d.iterdir()
                if p.suffix.lower() in _MEDIA_EXTS
                and not p.name.startswith("_")
                and "_preview" not in p.name
            )
            if not images:
                continue
            pins = [(img, (d.name, img) not in unpinned_all) for img in images]
            if pinned:
                images = [img for img, ok in pins if ok]
                if not images:
                    continue
            total += 1
            prompt = ""
            params = None
            prompt_file = d / "input_prompt.txt"
            if prompt_file.exists():
                prompt, params = _parse_prompt_file(prompt_file)
            runs.append(
                {
                    "stamp": d.name,
                    "type": "legacy",
                    "path": f"/api/outputs/{d.name}",
                    "images": images,
                    "pinned": [ok for _, ok in pins] if not pinned else [True] * len(images),
                    "prompt": prompt,
                    "params": params,
                    "created_at": _stamp_to_iso(d.name),
                    "task_id": None,
                }
            )
            if len(runs) >= limit:
                break
    return {"runs": _attach_marks(runs[:limit]), "total": total}


@router.get("/{stamp}/log")
def output_log(stamp: str):
    """单批次的运行记录：input_prompt.txt（尺寸/步数/耗时/合成参数）+ 产物清单。

    任务内存里的实时日志走 /api/tasks/{id}；这里给历史记录一个不依赖任务生命周期的兜底。
    """
    if not _STAMP_RE.match(stamp):
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "无效批次"})
    run_dir = config.OUTPUT_DIR / stamp
    if not run_dir.is_dir():
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "批次不存在"})
    lines = [f"# {stamp}"]
    prompt_file = run_dir / "input_prompt.txt"
    if prompt_file.is_file():
        try:
            lines.append("")
            lines.extend(prompt_file.read_text(encoding="utf-8").strip().splitlines())
        except Exception:  # noqa: BLE001
            pass
    files = sorted(p.name for p in run_dir.iterdir() if p.is_file())
    if files:
        lines.append("")
        lines.append("[files]")
        lines.extend(f"- {name}" for name in files)
    return {"stamp": stamp, "lines": lines}


def _read_marks(stamp: str):
    """读取图像精修的标注存档（框坐标 + 描述 + 用户手写提示词）。"""
    path = config.OUTPUT_DIR / stamp / "marks.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def _attach_marks(runs: list[dict]) -> list[dict]:
    for run in runs:
        stamp = run.get("stamp")
        if stamp:
            run["marks"] = _read_marks(str(stamp))
    return runs
    try:
        dt = datetime.datetime.strptime(stamp, "%Y%m%d_%H%M%S")
        return dt.isoformat(timespec="seconds")
    except ValueError:
        return stamp
