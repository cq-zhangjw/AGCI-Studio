"""H3 ncnn-vulkan 视频生成服务封装。

通过命令行直调原位 h3-ncnn-vulkan.exe（CLI 与模型目录保持原位，不迁移、不复制），
产物归项目 outputs/<stamp>/，并收编进作品库。

任务模式（对应 CLI -t）：
  t2va   文生视频（text-to-video）
  fl2va  参考图生视频（image-to-video，首帧 / 首尾帧）
  ref2va 动作迁移（video-motion，--reference-video，预留联调）

进度解析（对齐 run_*/logs/*.log 实际输出）：
  DiT 1/49 3.41 s        → DiT 采样 step/total
  video VAE 1/3          → VAE 解码 step/total
  conditioning 131.92 s / DiT load 98.32 s / DiT total 165.91 s /
  VAE and media output 27.11 s, total 424.99 s  → 耗时与模型加载统计
"""

from __future__ import annotations

import datetime
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional

from .. import config
from utils import paths

_PROJECT_ROOT = config.PROJECT_ROOT
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

FPS = config.H3_FPS

# 任务类型 → CLI -t 模式
VALID_MODES = {"t2va", "fl2va", "ref2va"}

# 进度行正则
_RE_DIT = re.compile(r"DiT\s+(\d+)/(\d+)")
_RE_VAE = re.compile(r"video VAE\s+(\d+)/(\d+)")
_RE_SEC = re.compile(r"([\d.]+)\s*s")
_RE_TOTAL = re.compile(r"total\s+([\d.]+)\s*s")


def _tail_log_file(task, log_file: Path, n: int = 30) -> None:
    """失败时把磁盘日志末段回灌进任务运行日志（兜底，保证失败也能看到 CLI 输出）。"""
    try:
        if log_file.is_file():
            lines = log_file.read_text(encoding="utf-8", errors="ignore").splitlines()
            for line in lines[-n:]:
                task.add_log(line, "error" if line.strip() else "info")
    except Exception:  # noqa: BLE001
        pass


class H3VideoError(Exception):
    """H3 CLI 执行失败或未产出视频。"""


def _stamp() -> str:
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def _align32(v: int) -> int:
    """宽高对齐到 32 的倍数（H3 画布约束），下限 32。"""
    return max(32, int(round(v / 32.0)) * 32)


def _parse_seconds(text: str) -> Optional[float]:
    m = _RE_SEC.search(text)
    return float(m.group(1)) if m else None


def generate(task, mode: str) -> List[Path]:
    """执行一次视频生成，返回产物视频绝对路径列表。

    task.payload 支持字段：
      prompt, width, height, frames, steps, seed, category, ratio
      _image_path         首帧图（fl2va）
      _last_image_path    尾帧图（fl2va，可选）
      _reference_video_path 参考视频（ref2va，预留）
    """
    p = task.payload
    if mode not in VALID_MODES:
        raise H3VideoError(f"不支持的视频模式: {mode}")

    prompt = (p.get("prompt") or "").strip()
    prompt_en = (p.get("prompt_en") or "").strip()
    infer_prompt = prompt_en or prompt
    if not infer_prompt:
        raise H3VideoError("提示词不能为空")

    width = _align32(int(p.get("width", 640) or 640))
    height = _align32(int(p.get("height", 384) or 384))
    steps = int(p.get("steps", 50) or 50)
    seed = int(p.get("seed")) if p.get("seed") is not None else 42
    steps = max(1, min(100, steps))

    # 时长：前端按「秒数」提交 seconds；兼容旧链路直接传 frames。
    # 帧数 = round(秒 × fps)，约束 8~345 帧；seconds 回写为实际帧数折算秒数。
    raw_seconds = p.get("seconds")
    if raw_seconds is not None and str(raw_seconds) != "":
        sec_val = max(8 / FPS, min(345 / FPS, float(raw_seconds)))
        frames = int(round(sec_val * FPS))
    else:
        frames = int(p.get("frames", 56) or 56)
    frames = max(8, min(345, frames))
    duration = round(frames / FPS, 2)

    # 产物目录：outputs/<stamp>/（与图像产物同规范）
    stamp = _stamp()
    run_dir = config.OUTPUT_DIR / stamp
    run_dir.mkdir(parents=True, exist_ok=True)
    out_file = run_dir / "video_001.webm"
    log_file = run_dir / f"{task.id}.log"

    # 提示词 + 参数记录（作品库历史回显用）
    record_lines = [
        f"[prompt] {prompt}",
        f"[prompt_en] {prompt_en}",
        "[params]",
        f"mode: {mode}",
        f"size: {width}x{height}",
        f"frames: {frames}",
        f"duration: {duration}s",
        f"fps: {FPS}",
        f"steps: {steps}",
        f"seed: {seed}",
        f"category: {p.get('category', 'landscape')}",
    ]
    (run_dir / "input_prompt.txt").write_text("\n".join(record_lines), encoding="utf-8")

    # 组装命令（原位 CLI / 原位模型目录）
    cmd: List[str] = [
        str(config.H3_EXE),
        "-t", mode,
        "-p", infer_prompt,
        "-s", f"{width},{height}",
        "-f", str(frames),
        "-l", str(steps),
        "-r", str(seed),
        "-m", str(paths.h3_model_dir()),
        "--vram-budget", str(config.H3_VRAM_BUDGET_MIB),
        "--kv-cache-mib", str(config.H3_KV_CACHE_MIB),
        "-o", str(out_file),
    ]
    if mode == "fl2va":
        if p.get("_image_path"):
            cmd += ["-i", str(p["_image_path"])]
        if p.get("_last_image_path"):
            cmd += ["--last-image", str(p["_last_image_path"])]
    if mode == "ref2va" and p.get("_reference_video_path"):
        cmd += ["--reference-video", str(p["_reference_video_path"])]

    # 参考图快照收编：复制首帧/尾帧到产物目录 _input_original*.png，
    # 便于作品库 ingest 一并归档，历史回看可回填参考帧（复制失败不阻断生成）。
    if mode == "fl2va":
        snapshots: list[tuple[str, str]] = []
        if p.get("_image_path"):
            snapshots.append((str(p["_image_path"]), "_input_original.png"))
        if p.get("_last_image_path"):
            snapshots.append((str(p["_last_image_path"]), "_input_original_1.png"))
        for src_name, dst_name in snapshots:
            try:
                src_path = Path(src_name)
                if src_path.is_file():
                    shutil.copy2(src_path, run_dir / dst_name)
            except OSError:
                pass

    # 耗时/加载统计
    t0 = time.monotonic()
    cond_sec: Optional[float] = None
    dit_load_sec: Optional[float] = None
    total_sec: Optional[float] = None
    proc: Optional[subprocess.Popen] = None

    from ..task_manager import TaskCancelled

    try:
        task.set_progress(0, 1, "loading model")
        log_fh = log_file.open("w", encoding="utf-8", errors="ignore")
        log_fh.write("+ " + " ".join(cmd) + "\n\n")
        log_fh.flush()

        # stderr 合并到 stdout（H3 日志走 stderr 输出）
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="ignore",
            bufsize=1,
        )

        dit_total = steps
        for raw in proc.stdout:
            line = raw.rstrip()
            if line:
                log_fh.write(line + "\n")
                log_fh.flush()
                task.add_log(line)

            # 取消检查点：每个日志行后检查取消标志
            if task.cancel_requested:
                raise TaskCancelled(f"任务 {task.id} 已取消")

            # 加载/ Conditioning 耗时
            if "conditioning" in line:
                cond_sec = _parse_seconds(line)
            elif "DiT load" in line:
                dit_load_sec = _parse_seconds(line)
            elif "loading transformer" in line or "loading text_encoder" in line:
                task.set_progress(0, max(1, dit_total), "loading model")

            # DiT 采样进度
            m = _RE_DIT.search(line)
            if m:
                step, total = int(m.group(1)), int(m.group(2))
                dit_total = total
                task.set_progress(step, total, "采样生成视频")
                continue

            # VAE 解码进度
            m = _RE_VAE.search(line)
            if m:
                step, total = int(m.group(1)), int(m.group(2))
                task.set_progress(step, total, "VAE 解码与封装")
                continue

            if "VAE and media output" in line:
                task.set_progress(1, 1, "合成封装")
            m = _RE_TOTAL.search(line)
            if m:
                total_sec = float(m.group(1))

        return_code = proc.wait()
        if return_code != 0:
            task.add_log(f"H3 CLI 退出码 {return_code}", "error")
            _tail_log_file(task, log_file)
            raise H3VideoError(f"H3 CLI 退出码 {return_code}，详见日志: {log_file.name}")

        if not out_file.is_file():
            task.add_log("H3 CLI 未生成视频产物（输出文件不存在）", "error")
            _tail_log_file(task, log_file)
            raise H3VideoError("H3 CLI 未生成视频产物（输出文件不存在）")

        # 产物元信息写回 payload（供历史展示与统计）
        p["output_size"] = f"{width}x{height}"
        p["frames"] = frames
        p["fps"] = FPS
        p["seconds"] = duration
        p["duration"] = duration
        p["output_file"] = out_file.name
        task.elapsed_seconds = round(total_sec or (time.monotonic() - t0), 2)
        load_sec = (cond_sec or 0) + (dit_load_sec or 0)
        task.model_load_seconds = round(load_sec, 2) if load_sec > 0 else None

        return [out_file]
    except TaskCancelled:
        raise
    except H3VideoError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise H3VideoError(f"视频生成失败: {exc}") from exc
    finally:
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
                proc.wait()
            except Exception:  # noqa: BLE001
                pass
        try:
            log_fh.close()
        except Exception:  # noqa: BLE001
            pass



