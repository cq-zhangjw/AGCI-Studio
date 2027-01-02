"""一键环境配置服务。

按「安装分组」检查 CLI 引擎与模型权重是否就位；缺失时经 ``modelscope-hub``
Python SDK 在进程内从统一下载仓库补齐（仓库目录结构与本地 ``cli/``、
``models/`` 一致），不依赖系统 PATH 上的外部 modelscope 命令。

分组来源：
  - 图像模型：key = 模型 ID，共享 sd.cpp CLI，模型为该模型各 GGUF/组件；
  - video / audio / upscale / llm：各自的 CLI 目录 + 模型目录；
  - decide：分类探针模型（无外部 CLI）。

安装为内存态后台任务：单线程串行执行下载，逐行回流日志；不进入推理任务队列。
"""

from __future__ import annotations

import datetime
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from .. import config
from utils import paths

PROJECT_ROOT = config.PROJECT_ROOT

# 复用的 HubApi 实例（下载由安装任务单并发执行，无需再加锁）
_api: Optional[Any] = None

# 内存态安装任务注册表（install_id -> 记录）
_installs: Dict[str, Dict[str, Any]] = {}
_lock = threading.Lock()
_active: Optional[str] = None

# 日志保留上限（行），防止长时间下载撑爆内存
_LOG_LIMIT = 500


def _rel_to_root(p: Path) -> str:
    """项目根相对路径（正斜杠），用于 --local_dir、仓库子路径与日志展示。"""
    try:
        return p.relative_to(PROJECT_ROOT).as_posix()
    except ValueError:
        return str(p).replace("\\", "/")


def _exists(p: Optional[Path]) -> bool:
    return bool(p and p.exists())


def _entry(local: Path, is_dir: bool = False) -> Dict[str, Any]:
    return {"local": local, "repo": _rel_to_root(local), "is_dir": is_dir}


def _build_groups() -> Dict[str, Dict[str, Any]]:
    """组装全部分组：CLI 条目 + 模型条目（local 绝对路径 / repo 仓库子路径）。"""
    groups: Dict[str, Dict[str, Any]] = {}

    # 图像：共享 sd.cpp CLI，模型按各模型组件
    sd_cli = paths.SD_CPP_EXE.parent
    for mid in paths.image_model_configs():
        comp = paths.image_components(mid)
        models = [p for p in comp.values() if p is not None]
        model_entries: List[Dict[str, str]] = []
        for m in models:
            try:
                rel = m.relative_to(paths.SD_CPP_MODEL_DIR).as_posix()
                repo = f"models/image/{rel}"
            except ValueError:
                repo = _rel_to_root(m)
            model_entries.append({"local": m, "repo": repo, "is_dir": False})
        groups[mid] = {
            "label": paths.image_model_meta(mid)["label"],
            "kind": "image",
            "cli": [_entry(sd_cli, is_dir=True)],
            "models": model_entries,
        }

    # 视频 H3
    groups["video"] = {
        "label": "H3 视频",
        "kind": "video",
        "cli": [_entry(paths.H3_EXE.parent, is_dir=True)],
        "models": [_entry(paths.H3_MODEL_DIR, is_dir=True)],
    }

    # 音频 TTS
    groups["audio"] = {
        "label": "Qwen3-TTS",
        "kind": "audio",
        "cli": [_entry(paths.TTS_ROOT, is_dir=True)],
        "models": [_entry(paths.TTS_MODEL_DIR, is_dir=True)],
    }

    # 超分：Real-ESRGAN（ncnn-vulkan）+ Kandinsky ImageSR（sd.cpp DGL）
    _upscale_cli = [_entry(paths.REALESRGAN_EXE.parent, is_dir=True)]
    if paths.KANDINSKY_EXE and paths.KANDINSKY_EXE.parent.exists():
        _upscale_cli.append(_entry(paths.KANDINSKY_EXE.parent, is_dir=True))
    _upscale_models = [_entry(paths.REALESRGAN_MODEL_DIR, is_dir=True)]
    if paths.KANDINSKY_MODEL_DIR:
        _upscale_models.append(_entry(paths.KANDINSKY_MODEL_DIR, is_dir=True))
    groups["upscale"] = {
        "label": "超分引擎",
        "kind": "upscale",
        "cli": _upscale_cli,
        "models": _upscale_models,
    }

    # 共通 LLM ninfer（engine 目录含 exe 与依赖 dll；模型为单个 .ninfer 文件）
    groups["llm"] = {
        "label": "ninfer LLM",
        "kind": "llm",
        "cli": [_entry(paths.NINFER_EXE.parent, is_dir=True)],
        "models": [_entry(paths.NINFER_MODEL, is_dir=False)],
    }

    # decide 分类探针（无外部 CLI，均为单文件）
    groups["decide"] = {
        "label": "分类探针",
        "kind": "decide",
        "cli": [],
        "models": [
            {"local": paths.DECIDE_MODEL_FILE, "repo": _rel_to_root(paths.DECIDE_MODEL_FILE), "is_dir": False},
            {"local": paths.DECIDE_CONFIG_FILE, "repo": _rel_to_root(paths.DECIDE_CONFIG_FILE), "is_dir": False},
        ],
    }

    return groups


def check(key: str) -> Dict[str, Any]:
    """检查单个分组的 CLI / 模型就位情况。"""
    groups = _build_groups()
    if key not in groups:
        raise KeyError(f"未知配置分组: {key}")
    g = groups[key]

    cli = [
        {"path": _rel_to_root(c["local"]), "exists": _exists(c["local"])}
        for c in g["cli"]
    ]
    models = [
        {"path": _rel_to_root(m["local"]), "exists": _exists(m["local"])}
        for m in g["models"]
    ]
    ready = all(c["exists"] for c in cli) and all(m["exists"] for m in models)
    missing = [x["path"] for x in cli + models if not x["exists"]]

    return {
        "key": key,
        "label": g["label"],
        "kind": g["kind"],
        "ready": ready,
        "cli": cli,
        "models": models,
        "missing": missing,
    }


def status_all() -> List[Dict[str, Any]]:
    """全部分组就位状态。"""
    return [check(k) for k in _build_groups()]


def _get_api():
    """懒加载并复用 HubApi 实例；依赖缺失时给出明确错误。"""
    global _api
    if _api is None:
        try:
            from modelscope_hub.api import HubApi
        except ImportError as exc:
            raise RuntimeError("缺少下载组件 modelscope-hub，请先安装依赖（pip install modelscope-hub）") from exc
        _api = HubApi()
    return _api


def _progress_callback_cls(log):
    """按文件实例化的进度回调：单个文件下载完成时回灌一行日志。"""
    from modelscope_hub.api import ProgressCallback

    class _Callback(ProgressCallback):
        def end(self) -> None:
            size = self.file_size or 0
            log(f"[file] {self.filename} ({size} bytes)")

    return _Callback


def _run_download(entry: Dict[str, Any], log) -> None:
    """经 modelscope-hub SDK 下载单个条目；目录条目拉取整棵子树。

    ``local_dir`` 取项目根，由 ``allow_patterns`` 限定仓库子树，落盘时保留
    仓库内相对路径，与本地 ``cli/``、``models/`` 布局对齐。
    """
    repo = entry["repo"]
    patterns = [f"{repo}/*"] if entry.get("is_dir") else [repo]
    log(f"$ modelscope download {paths.SETUP_REPO} {repo}{'/' if entry.get('is_dir') else ''}")
    try:
        _get_api().download_repo(
            repo_id=paths.SETUP_REPO,
            repo_type="model",
            local_dir=PROJECT_ROOT,
            allow_patterns=patterns,
            progress_callbacks=[_progress_callback_cls(log)],
            max_workers=4,
        )
    except Exception as exc:  # noqa: BLE001 —— 统一回灌为失败并保留原始信息
        raise RuntimeError(f"下载失败: {repo}（{exc}）") from exc


def _append_log(rec: Dict[str, Any], line: str) -> None:
    rec["logs"].append(line)
    if len(rec["logs"]) > _LOG_LIMIT:
        del rec["logs"][: len(rec["logs"]) - _LOG_LIMIT]


def _run(install_id: str, key: str) -> None:
    rec = _installs[install_id]
    rec["started_at"] = datetime.datetime.now().isoformat()
    try:
        rec["status"] = "running"
        g = _build_groups()[key]

        # 阶段 1：补齐 CLI 引擎
        if g["cli"]:
            rec["stage"] = "cli"
            for c in g["cli"]:
                if _exists(c["local"]):
                    _append_log(rec, f"[skip] CLI 已存在: {_rel_to_root(c['local'])}")
                    continue
                _run_download(c, lambda ln: _append_log(rec, ln))

        # 阶段 2：补齐模型权重
        rec["stage"] = "model"
        for m in g["models"]:
            if _exists(m["local"]):
                _append_log(rec, f"[skip] 模型已存在: {_rel_to_root(m['local'])}")
                continue
            _run_download(m, lambda ln: _append_log(rec, ln))

        rec["status"] = "succeeded"
        _append_log(rec, "[done] 配置完成")
    except Exception as exc:  # noqa: BLE001 —— 统一回灌为失败状态
        rec["status"] = "failed"
        rec["error"] = str(exc)
        _append_log(rec, f"[error] {exc}")
    finally:
        rec["finished_at"] = datetime.datetime.now().isoformat()


def start_install(key: str) -> str:
    """启动一个分组的后台安装任务，返回 install_id。同一时刻仅允许一个安装。"""
    check(key)  # 校验分组合法并补全记录

    global _active
    with _lock:
        if _active is not None:
            raise RuntimeError(f"已有配置任务正在进行（{_active}），请等待完成")
        install_id = uuid.uuid4().hex[:12]
        _installs[install_id] = {
            "status": "pending",
            "stage": "",
            "logs": [],
            "error": None,
            "started_at": None,
            "finished_at": None,
        }
        _active = install_id

    def _wrapped() -> None:
        global _active
        try:
            _run(install_id, key)
        finally:
            with _lock:
                _active = None

    threading.Thread(target=_wrapped, daemon=True).start()
    return install_id


def get_install(install_id: str) -> Optional[Dict[str, Any]]:
    """查询安装任务状态与日志（截断到保留上限）。"""
    rec = _installs.get(install_id)
    if rec is None:
        return None
    return {
        "id": install_id,
        "status": rec["status"],
        "stage": rec["stage"],
        "logs": list(rec["logs"]),
        "error": rec["error"],
        "started_at": rec["started_at"],
        "finished_at": rec["finished_at"],
    }
