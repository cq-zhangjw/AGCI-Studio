"""一键环境配置服务。

按「安装分组」检查 CLI 引擎与模型权重是否就位；缺失时经 modelscope 命令
从统一下载仓库补齐（仓库目录结构与本地 ``cli/``、``models/`` 一致）。

分组来源：
  - 图像模型：key = 模型 ID，共享 sd.cpp CLI，模型为该模型各 GGUF/组件；
  - video / audio / upscale / llm：各自的 CLI 目录 + 模型目录；
  - decide：分类探针模型（无外部 CLI）。

安装为内存态后台任务：单线程串行执行子进程，逐行回流日志；不进入推理任务队列。
"""

from __future__ import annotations

import datetime
import shutil
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from .. import config
from utils import paths

PROJECT_ROOT = config.PROJECT_ROOT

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


def _entry(local: Path) -> Dict[str, str]:
    return {"local": local, "repo": _rel_to_root(local)}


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
            model_entries.append({"local": m, "repo": repo})
        groups[mid] = {
            "label": paths.image_model_meta(mid)["label"],
            "kind": "image",
            "cli": [_entry(sd_cli)],
            "models": model_entries,
        }

    # 视频 H3
    groups["video"] = {
        "label": "H3 视频",
        "kind": "video",
        "cli": [_entry(paths.H3_EXE.parent)],
        "models": [_entry(paths.H3_MODEL_DIR)],
    }

    # 音频 TTS
    groups["audio"] = {
        "label": "Qwen3-TTS",
        "kind": "audio",
        "cli": [_entry(paths.TTS_ROOT)],
        "models": [_entry(paths.TTS_MODEL_DIR)],
    }

    # 超分 Real-ESRGAN
    groups["upscale"] = {
        "label": "Real-ESRGAN",
        "kind": "upscale",
        "cli": [_entry(paths.REALESRGAN_EXE.parent)],
        "models": [_entry(paths.REALESRGAN_MODEL_DIR)],
    }

    # 共通 LLM ninfer（engine 目录含 exe 与依赖 dll）
    groups["llm"] = {
        "label": "ninfer LLM",
        "kind": "llm",
        "cli": [_entry(paths.NINFER_EXE.parent)],
        "models": [_entry(paths.NINFER_MODEL)],
    }

    # decide 分类探针（无外部 CLI）
    groups["decide"] = {
        "label": "分类探针",
        "kind": "decide",
        "cli": [],
        "models": [
            {"local": paths.DECIDE_MODEL_FILE, "repo": _rel_to_root(paths.DECIDE_MODEL_FILE)},
            {"local": paths.DECIDE_CONFIG_FILE, "repo": _rel_to_root(paths.DECIDE_CONFIG_FILE)},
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


def _resolve_modelscope() -> List[str]:
    """解析 modelscope 可执行命令；PATH 未找到时抛明确错误。"""
    for name in ("modelscope", "modelscope.exe"):
        exe = shutil.which(name)
        if exe:
            return [exe]
    raise RuntimeError("未找到 modelscope 命令，请先安装 modelscope（pip install modelscope）并加入 PATH")


def _run_download(entry: Dict[str, str], log) -> int:
    """执行一次 modelscope 下载，逐行回流日志；返回退出码。"""
    exe = _resolve_modelscope()
    local_rel = _rel_to_root(entry["local"])
    cmd = exe + ["download", paths.SETUP_REPO, entry["repo"], "--local_dir", local_rel]
    log(f"$ {' '.join(cmd)}")
    proc = subprocess.Popen(
        cmd,
        cwd=str(PROJECT_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="ignore",
        bufsize=1,
    )
    for line in proc.stdout:
        log(line.rstrip())
    proc.wait()
    return proc.returncode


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
                rc = _run_download(c, lambda ln: _append_log(rec, ln))
                if rc != 0:
                    raise RuntimeError(f"CLI 下载失败（退出码 {rc}）: {c['repo']}")

        # 阶段 2：补齐模型权重
        rec["stage"] = "model"
        for m in g["models"]:
            if _exists(m["local"]):
                _append_log(rec, f"[skip] 模型已存在: {_rel_to_root(m['local'])}")
                continue
            rc = _run_download(m, lambda ln: _append_log(rec, ln))
            if rc != 0:
                raise RuntimeError(f"模型下载失败（退出码 {rc}）: {m['repo']}")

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
