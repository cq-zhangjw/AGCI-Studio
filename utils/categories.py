"""作品分类配置：唯一事实源为 ``config/categories.json``。

前后端展示、白名单校验、decide 模型候选均从这里读取，避免在多处硬编码分类。
修改 JSON 后调用 :func:`reload`（或重启后端）即可生效；读取失败时回退内置兜底。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from utils import paths

CONFIG_FILE: Path = paths.PROJECT_ROOT / "config" / "categories.json"

# 兜底：JSON 缺失/损坏时的最小分类集（key 与历史库兼容）
_FALLBACK: Dict[str, Any] = {
    "default": "landscape",
    "categories": [
        {"key": "landscape", "label": "风景", "desc": "自然风光与户外景色"},
        {"key": "portrait", "label": "人物", "desc": "以人为主体的肖像与角色"},
        {"key": "animal", "label": "动物", "desc": "现实或虚构动物"},
        {"key": "architecture", "label": "建筑", "desc": "建筑与室内空间"},
        {"key": "food", "label": "美食", "desc": "食物与饮品"},
        {"key": "sci-fi", "label": "科幻", "desc": "未来科技与太空题材"},
        {"key": "fantasy", "label": "奇幻", "desc": "魔法与神话异世界题材"},
        {"key": "retro", "label": "复古", "desc": "复古怀旧风格"},
        {"key": "minimal", "label": "极简", "desc": "极简留白风格"},
        {"key": "cyberpunk", "label": "赛博朋克", "desc": "霓虹灯与未来市井美学"},
        {"key": "design", "label": "设计", "desc": "平面与商业设计"},
        {"key": "work", "label": "工作", "desc": "职场与办公场景"},
        {"key": "3d", "label": "3D", "desc": "三维渲染与立体造型"},
        {"key": "anime", "label": "动漫", "desc": "二次元动漫风格"},
    ],
}

_cache: Optional[Dict[str, Any]] = None
_cache_mtime: Optional[float] = None


def _load() -> Dict[str, Any]:
    global _cache, _cache_mtime
    try:
        mtime = CONFIG_FILE.stat().st_mtime if CONFIG_FILE.exists() else None
        if _cache is not None and mtime == _cache_mtime:
            return _cache
        if CONFIG_FILE.exists():
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            cats = data.get("categories")
            if isinstance(cats, list) and cats:
                _cache = data
                _cache_mtime = mtime
                return _cache
    except Exception:  # noqa: BLE001 —— 配置损坏时回退兜底，不阻断服务
        pass
    _cache = _FALLBACK
    _cache_mtime = None
    return _cache


def reload() -> None:
    """强制下次读取时重新加载配置文件。"""
    global _cache, _cache_mtime
    _cache = None
    _cache_mtime = None


def list_meta() -> List[Dict[str, str]]:
    """返回全部分类元数据列表（保持 JSON 顺序）。"""
    data = _load()
    return [
        {"key": str(c.get("key", "")), "label": str(c.get("label", c.get("key", ""))), "desc": str(c.get("desc", ""))}
        for c in data.get("categories", [])
        if c.get("key")
    ]


def keys() -> set[str]:
    """合法分类 key 集合（白名单校验用）。"""
    return {c["key"] for c in list_meta()}


def label_of(key: Optional[str], fallback: Optional[str] = None) -> str:
    """按 key 取展示名；未命中返回 fallback（默认原 key）。"""
    if not key:
        return fallback or ""
    for c in list_meta():
        if c["key"] == key:
            return c["label"]
    return fallback or key


def meta_of(key: str) -> Optional[Dict[str, str]]:
    for c in list_meta():
        if c["key"] == key:
            return c
    return None


def default_category() -> str:
    data = _load()
    default = str(data.get("default", ""))
    return default if default in keys() else list_meta()[0]["key"]


def is_valid(key: Optional[str]) -> bool:
    return bool(key) and key in keys()


def decide_options() -> List[Tuple[str, str]]:
    """decide 模型候选项：(key, 描述) 列表。"""
    return [(c["key"], c["desc"] or c["label"]) for c in list_meta()]
