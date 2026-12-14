"""我的音色库封装。

把「音色设计」产出的音频沉淀为可复用音色：
  - 元数据：<works_root>/voices/voices.json（名字、来源批次、描述、语言、时间）
  - 快照：<works_root>/voices/<id>/voice.<ext>，作为后续朗读的参考音频（base 模式 ref-wav）

CLI 边界：音色设计产物本身不能被 customvoice 的 --speaker 直接引用；
复用该音色时走 base 模式 + --ref-wav，以快照为参考合成（与音色克隆同一链路）。
"""

from __future__ import annotations

import datetime
import json
import shutil
import threading
import uuid
from pathlib import Path
from typing import List, Optional

from .. import config

_lib: Optional["VoiceLibrary"] = None


def get_voice_library() -> "VoiceLibrary":
    global _lib
    if _lib is None:
        _lib = VoiceLibrary()
    return _lib


class VoiceLibrary:
    def __init__(self) -> None:
        from ..works_store import get_works_store

        self._lock = threading.Lock()
        self._dir = get_works_store().root / "voices"
        self._dir.mkdir(parents=True, exist_ok=True)
        self._meta = self._dir / "voices.json"

    def _load(self) -> List[dict]:
        if not self._meta.is_file():
            return []
        try:
            data = json.loads(self._meta.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (json.JSONDecodeError, OSError):
            return []

    def _save(self, rows: List[dict]) -> None:
        self._meta.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _with_preview(row: dict) -> dict:
        row["preview_url"] = f"/api/voices/{row['id']}/file"
        return row

    def list(self) -> List[dict]:
        return [self._with_preview(dict(r)) for r in self._load()]

    def get(self, voice_id: str) -> Optional[dict]:
        for row in self._load():
            if row.get("id") == voice_id:
                return dict(row)
        return None

    def snapshot_path(self, voice_id: str) -> Optional[Path]:
        row = self.get(voice_id)
        if not row:
            return None
        p = self._dir / voice_id / row.get("file", "voice.wav")
        return p if p.is_file() else None

    def save(self, name: str, source_stamp: str, source_file: str,
             instruct: Optional[str], source_text: Optional[str], lang: Optional[str]) -> dict:
        from ..works_store import get_works_store

        name = (name or "").strip()
        if not name:
            raise ValueError("音色名称不能为空")

        store = get_works_store()
        src = store.resolve_image(source_stamp, source_file)
        if not src or not src.is_file():
            legacy = config.OUTPUT_DIR / source_stamp / source_file
            if legacy.is_file():
                src = legacy
            else:
                raise ValueError(f"找不到源音频: {source_stamp}/{source_file}")

        voice_id = uuid.uuid4().hex[:12]
        vdir = self._dir / voice_id
        vdir.mkdir(parents=True, exist_ok=True)
        ext = src.suffix.lower() or ".wav"
        snap = vdir / f"voice{ext}"
        # 独立复制一份音频快照：音色库后续只引用本副本，删除历史作品/任务不影响已保存音色。
        # 复制后校验字节数一致，避免软链 / 截断导致副本残缺。
        shutil.copy2(src, snap)
        src_size = src.stat().st_size
        snap_size = snap.stat().st_size if snap.is_file() else 0
        if snap_size != src_size or snap_size <= 0:
            shutil.rmtree(vdir, ignore_errors=True)
            raise ValueError("音色快照复制失败，副本校验未通过")

        row = {
            "id": voice_id,
            "name": name,
            "source_stamp": source_stamp,
            "source_file": source_file,
            "instruct": (instruct or "").strip(),
            "source_text": (source_text or "").strip(),
            "lang": lang or "chinese",
            "file": snap.name,
            "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
        }
        with self._lock:
            rows = self._load()
            rows.insert(0, row)
            self._save(rows)
        return self._with_preview(dict(row))

    def delete(self, voice_id: str) -> None:
        with self._lock:
            rows = self._load()
            kept = [r for r in rows if r.get("id") != voice_id]
            if len(kept) == len(rows):
                raise ValueError("音色不存在或已删除")
            self._save(kept)
        shutil.rmtree(self._dir / voice_id, ignore_errors=True)
