"""系统运行状态探测：GPU（nvidia-smi 子进程）、CPU、内存（psutil）。

设计约束：推理走外部 CLI 子进程，进程内不驻留 CUDA 上下文；这里只做轻量系统指标采集，
所有探测均兜底返回 None，不允许抛异常影响接口。
"""

from __future__ import annotations

import shutil
import subprocess
from typing import Optional

try:  # psutil 为轻量依赖；缺失时 CPU / 内存指标降级为 None
    import psutil
except Exception:  # noqa: BLE001
    psutil = None  # type: ignore


def _nvidia_smi() -> Optional[str]:
    """返回 nvidia-smi 首行查询结果；不可用或失败返回 None。"""
    exe = shutil.which("nvidia-smi") or shutil.which("nvidia-smi.exe")
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [
                exe,
                "--query-gpu=name,memory.total,memory.used,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        line = (proc.stdout or "").strip().splitlines()
        return line[0] if line else None
    except Exception:  # noqa: BLE001
        return None


def gpu_info() -> dict:
    """GPU 显存 / 利用率。无 NVIDIA 驱动或采集失败时 available=False。"""
    empty = {
        "available": False,
        "name": None,
        "total_mb": None,
        "used_mb": None,
        "percent": None,
        "util": None,
        "max_allocated_mb": None,
    }
    line = _nvidia_smi()
    if not line:
        return empty
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 4:
        return empty
    try:
        name = parts[0] or None
        total_mb = float(parts[1])
        used_mb = float(parts[2])
        util = float(parts[3])
        percent = round(used_mb / total_mb * 100, 1) if total_mb > 0 else None
        return {
            "available": True,
            "name": name,
            "total_mb": int(total_mb),
            "used_mb": int(used_mb),
            "percent": percent,
            "util": round(util, 1),
            "max_allocated_mb": None,
        }
    except ValueError:
        return empty


def cpu_info() -> dict:
    """CPU 占用率（百分比）与逻辑核数。psutil 缺失时字段为 None。"""
    if psutil is None:
        return {"percent": None, "cores": None}
    try:
        # interval>0 在调用期间采样；首次调用也能得到非零值
        percent = psutil.cpu_percent(interval=0.2)
        return {"percent": round(percent, 1), "cores": psutil.cpu_count(logical=True)}
    except Exception:  # noqa: BLE001
        return {"percent": None, "cores": None}


def memory_info() -> dict:
    """系统内存总量 / 已用（MB）与占用百分比。psutil 缺失时字段为 None。"""
    if psutil is None:
        return {"total_mb": None, "used_mb": None, "percent": None}
    try:
        vm = psutil.virtual_memory()
        return {
            "total_mb": int(vm.total / 1024 / 1024),
            "used_mb": int(vm.used / 1024 / 1024),
            "percent": round(vm.percent, 1),
        }
    except Exception:  # noqa: BLE001
        return {"total_mb": None, "used_mb": None, "percent": None}


def system_info() -> dict:
    """聚合系统状态。"""
    return {"gpu": gpu_info(), "cpu": cpu_info(), "memory": memory_info()}
