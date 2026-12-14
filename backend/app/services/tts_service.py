"""Qwen3-TTS（qwentts.cpp）音频合成服务封装。

通过命令行直调原位 qwen-tts.exe（CLI 与模型目录保持原位，不迁移、不复制），
文本经 stdin 以 UTF-8 字节传入；产物归项目 outputs/<stamp>/，并收编进作品库 audios/ 目录。

任务模式（对应 CLI 模型 / 音色参数）：
  preset  预设音色朗读（CustomVoice，--speaker）
  design  音色设计（VoiceDesign，--instruct）
  clone   音色克隆（Base，--ref-wav，可选 --ref-text 逐字稿）
"""

from __future__ import annotations

import datetime
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import List, Optional

from .. import config

_PROJECT_ROOT = config.PROJECT_ROOT
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

VALID_MODES = {"preset", "design", "clone"}

# 单次合成硬超时（含模型加载）：CLI 失控/原生挂起时强杀进程，避免长占单 worker、残留孤儿占内存
TTS_TIMEOUT_SEC = 120


def _tail_log_file(task, log_file: Path, n: int = 30) -> None:
    """失败时把磁盘日志末段回灌进任务运行日志（兜底，保证失败也能看到 CLI 输出）。"""
    try:
        if log_file.is_file():
            lines = log_file.read_text(encoding="utf-8", errors="ignore").splitlines()
            for line in lines[-n:]:
                task.add_log(line, "error" if line.strip() else "info")
    except Exception:  # noqa: BLE001
        pass


class TTSError(Exception):
    """qwentts.cpp CLI 执行失败或未产出音频。"""


def _stamp() -> str:
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def generate(task, mode: str) -> List[Path]:
    """执行一次语音合成，返回产物音频绝对路径列表。

    task.payload 支持字段：
      prompt     朗读文本（stdin 传入）
      lang       语言标签（默认 chinese）
      speaker    预设音色名（preset 必填）
      instruct   音色描述（design 必填）
      temp / seed / top_k / top_p / rep_pen  采样参数
      category   分类（主页筛选）
      _ref_wav_path  参考音频（clone 必填）
      _ref_text_path 参考逐字稿（clone，可选）
    """
    p = task.payload
    if mode not in VALID_MODES:
        raise TTSError(f"不支持的 TTS 模式: {mode}")

    prompt = (p.get("prompt") or "").strip()
    if not prompt:
        raise TTSError("朗读文本不能为空")
    if len(prompt) > 2000:
        raise TTSError("朗读文本过长（≤2000 字），长文本请走小说配音（待开发）")

    lang = str(p.get("lang") or "chinese").lower()
    if lang not in config.TTS_LANGS:
        lang = "chinese"

    speaker = str(p.get("speaker") or "").strip()
    instruct = str(p.get("instruct") or "").strip()
    ref_wav = p.get("_ref_wav_path")
    ref_text = p.get("_ref_text_path")

    if mode == "preset" and not speaker:
        raise TTSError("预设音色模式需要选择音色（speaker）")
    if mode == "design" and not instruct:
        raise TTSError("音色设计模式需要填写音色描述（instruct）")
    if mode == "clone" and not ref_wav:
        raise TTSError("音色克隆模式需要上传参考音频（ref-wav）")

    tts_block = config.TTS_MODELS[mode]
    model_file = tts_block["model"]
    codec_file = tts_block["codec"]
    if not model_file or not model_file.is_file():
        raise TTSError(f"TTS 模型文件不存在: {model_file}")
    if not codec_file or not codec_file.is_file():
        raise TTSError(f"Codec 模型文件不存在: {codec_file}")
    if mode == "clone" and ref_wav and not Path(ref_wav).is_file():
        raise TTSError(f"参考音频不存在: {ref_wav}")

    temp = _clamp(float(p.get("temp", 0.7) or 0.7), 0.0, 2.0)
    top_k = int(_clamp(float(p.get("top_k", 50) or 50), 0, 100))
    top_p = _clamp(float(p.get("top_p", 1.0) or 1.0), 0.0, 1.0)
    rep_pen = _clamp(float(p.get("rep_pen", 1.05) or 1.05), 0.5, 2.0)
    seed_raw = p.get("seed")
    seed = int(seed_raw) if seed_raw is not None and str(seed_raw) != "" else -1

    # 产物目录：outputs/<stamp>/（与图像/视频产物同规范）
    stamp = _stamp()
    run_dir = config.OUTPUT_DIR / stamp
    run_dir.mkdir(parents=True, exist_ok=True)
    out_file = run_dir / "speech_001.wav"
    log_file = run_dir / f"{task.id}.log"

    record_lines = [
        f"[prompt] {prompt}",
        "[params]",
        f"mode: {mode}",
        f"model: {model_file.name}",
        f"lang: {lang}",
        f"speaker: {speaker or '-'}",
        f"instruct: {instruct or '-'}",
        f"temp: {temp}",
        f"seed: {seed}",
        f"top_k: {top_k}",
        f"top_p: {top_p}",
        f"rep_pen: {rep_pen}",
        f"category: {p.get('category', 'work')}",
    ]
    (run_dir / "input_prompt.txt").write_text("\n".join(record_lines), encoding="utf-8")

    # 组装命令（原位 CLI / 原位模型）
    cmd: List[str] = [
        str(config.TTS_EXE),
        "--model", str(model_file),
        "--codec", str(codec_file),
        "--lang", lang,
        "--temp", str(temp),
        "--top-k", str(top_k),
        "--top-p", str(top_p),
        "--rep-pen", str(rep_pen),
    ]
    if seed >= 0:
        cmd += ["--seed", str(seed)]
    if mode == "preset":
        cmd += ["--speaker", speaker]
    elif mode == "design":
        cmd += ["--instruct", instruct]
    elif mode == "clone":
        cmd += ["--ref-wav", str(ref_wav)]
        if ref_text:
            cmd += ["--ref-text", str(ref_text)]
    cmd += ["-o", str(out_file)]

    # 克隆参考音频快照收编：复制到产物目录 _input_original.wav，便于历史回看回填参考音色
    if mode == "clone" and ref_wav:
        try:
            src_path = Path(ref_wav)
            if src_path.is_file():
                shutil.copy2(src_path, run_dir / "_input_original.wav")
        except OSError:
            pass

    t0 = time.monotonic()
    total_sec: Optional[float] = None
    proc: Optional[subprocess.Popen] = None

    from ..task_manager import TaskCancelled

    try:
        task.set_progress(0, 1, "loading model")
        log_fh = log_file.open("w", encoding="utf-8", errors="ignore")
        log_fh.write("+ " + " ".join(cmd) + "\n\n")
        log_fh.flush()

        # stderr 合并到 stdout；文本以 UTF-8 字节经 stdin 传入，避免 shell 编码破坏中文
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=str(config.TTS_ROOT),
            env=_env_with_tts_path(),
            bufsize=0,
        )
        assert proc.stdin is not None
        proc.stdin.write(prompt.encode("utf-8"))
        proc.stdin.close()

        # 后台线程 drain CLI 输出（写日志 + 进度）；主线程 wait(timeout) 做硬超时，
        # 失控 / 原生挂起时强杀进程，避免长占单 worker、残留孤儿占内存。
        cancel_flag = {"cancel": False}

        def _drain() -> None:
            if proc.stdout is None:
                return
            for raw in proc.stdout:
                line = raw.decode("utf-8", errors="ignore").rstrip()
                if line:
                    log_fh.write(line + "\n")
                    log_fh.flush()
                    task.add_log(line)
                if task.cancel_requested:
                    cancel_flag["cancel"] = True
                low = line.lower()
                if "loading" in low or "load" in low:
                    task.set_progress(0, 1, "loading model")
                elif "built" in low or "synthesize" in low or "generat" in low:
                    task.set_progress(1, 2, "合成语音")

        drainer = threading.Thread(target=_drain, daemon=True)
        drainer.start()

        try:
            proc.wait(timeout=TTS_TIMEOUT_SEC)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            task.add_log(f"语音合成超时（{TTS_TIMEOUT_SEC}s），已终止进程", "error")
            _tail_log_file(task, log_file)
            raise TTSError(f"语音合成超时（{TTS_TIMEOUT_SEC}s），已终止进程，详见日志: {log_file.name}")
        drainer.join(timeout=2)

        if cancel_flag["cancel"]:
            raise TaskCancelled(f"任务 {task.id} 已取消")

        return_code = proc.returncode
        if return_code != 0:
            task.add_log(f"qwen-tts 退出码 {return_code}", "error")
            _tail_log_file(task, log_file)
            raise TTSError(f"qwen-tts 退出码 {return_code}，详见日志: {log_file.name}")

        if not out_file.is_file() or out_file.stat().st_size == 0:
            task.add_log("qwen-tts 未生成音频产物（输出文件不存在或为空）", "error")
            _tail_log_file(task, log_file)
            raise TTSError("qwen-tts 未生成音频产物（输出文件不存在或为空）")

        total_sec = time.monotonic() - t0

        # 产物元信息写回 payload（历史展示与统计）
        p["output_file"] = out_file.name
        p["format"] = "wav16"
        p["sample_rate"] = 24000
        p["output_size"] = f"{out_file.stat().st_size} B"
        task.elapsed_seconds = round(total_sec, 2)
        task.model_load_seconds = None

        return [out_file]
    except TaskCancelled:
        raise
    except TTSError:
        raise
    except Exception as exc:  # noqa: BLE001
        task.add_log(f"语音合成失败: {exc}", "error")
        raise TTSError(f"语音合成失败: {exc}") from exc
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


def _env_with_tts_path():
    """把 CLI 目录加入 PATH，保证 ggml*.dll / 运行时 DLL 可被加载。"""
    import os

    env = dict(os.environ)
    root = str(config.TTS_ROOT)
    existing = env.get("PATH", "")
    if root not in existing.split(";"):
        env["PATH"] = root + ";" + existing
    return env
