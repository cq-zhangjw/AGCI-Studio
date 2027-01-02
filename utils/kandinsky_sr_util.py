"""Kandinsky ImageSR 2.0 潜空间超分封装（sd.cpp DGL 运行时，Vulkan 后端）。

通过调用含 DGL 运行时的 `sd-cli.exe`（子进程）执行 `.dgl` 脚本，
复用模型目录内的 dit（GGUF）+ FLUX 系 VAE，对输入图做 1x / 2x / 4x 超分。

与 Real-ESRGAN 的区别：
    - Real-ESRGAN 为纯 CNN（ncnn-vulkan，秒级）；
    - Kandinsky ImageSR 为 DiT 潜空间超分，经 DGL 脚本分 tile 采样，
      单图 2x 约 7~13s（RTX 3080），细节恢复更强。

输出约定（与 Real-ESRGAN 封装保持一致）：
    outputs/<YYYYMMDD_hhmmss>/
        ├── _input_original.png  # 原图副本（历史对比回显）
        ├── input_prompt.txt     # 本次参数记录
        └── output_01.png        # 超分结果

用法：
    from utils.kandinsky_sr_util import KandinskySRUtil

    util = KandinskySRUtil()
    r = util.upscale_image("inputs/a.png", factor=2, creativity=4)
"""

from __future__ import annotations

import datetime
import subprocess
import time
from pathlib import Path
from typing import Callable, List, Optional, Union

from PIL import Image

from utils import paths

_OUTPUT_ROOT_DEFAULT = paths.PROJECT_ROOT / "outputs"

# 脚本允许的放大倍数（与 upscale.dgl 内 calibrated_timestep 表对齐：1/2/4）
_ALLOWED_FACTORS = (1, 2, 4)


class KandinskySRUtil:
    """Kandinsky ImageSR 超分封装（懒加载无状态，subprocess 调用）。"""

    def __init__(self, output_root: Union[str, Path] = _OUTPUT_ROOT_DEFAULT) -> None:
        self.model_dir = paths.KANDINSKY_MODEL_DIR
        self.output_root = Path(output_root)
        self.exe = paths.KANDINSKY_EXE
        if self.exe is None or not self.exe.exists():
            raise FileNotFoundError(f"Kandinsky sd-cli 不存在: {self.exe}")
        self.script = paths.KANDINSKY_SCRIPT
        self.dit = paths.KANDINSKY_DIT
        self.vae = paths.KANDINSKY_VAE
        if self.script is None or not self.script.exists():
            raise FileNotFoundError(f"DGL 脚本不存在: {self.script}")
        if self.dit is None or not self.dit.exists():
            raise FileNotFoundError(f"Kandinsky dit 权重不存在: {self.dit}")
        if self.vae is None or not self.vae.exists():
            raise FileNotFoundError(f"Kandinsky VAE 不存在: {self.vae}")
        # 可选日志回调：回灌 CLI 输出到任务运行日志（service 层注入）
        self.log_callback: Optional[Callable[[str, Optional[str]], None]] = None

    # ------------------------------------------------------------------ #
    # 输出组织
    # ------------------------------------------------------------------ #
    def _make_run_dir(self, run_dir: Optional[Union[str, Path]]) -> Path:
        if run_dir is None:
            stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            run_dir = self.output_root / stamp
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir

    def _save_record(self, run_dir: Path, inputs: List[Union[str, Path]], params: Optional[dict] = None) -> Path:
        lines = ["[input files]"]
        lines += [f"- {p}" for p in inputs]
        lines.append("")
        if params:
            lines += ["[params]", "\n".join(f"{k}: {v}" for k, v in params.items())]
        record = run_dir / "input_prompt.txt"
        record.write_text("\n".join(lines), encoding="utf-8")
        return record

    # ------------------------------------------------------------------ #
    # 对外 API
    # ------------------------------------------------------------------ #
    def upscale_image(
        self,
        image: Union[str, Path, Image.Image],
        factor: int = 2,
        creativity: int = 4,
        output_dir: Optional[Union[str, Path]] = None,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> dict:
        """Kandinsky ImageSR 超分。返回 ``{"run_dir", "record", "images"}``。

        progress_callback(step, total, phase)：3 阶段（loading/sampling/saving）。
        """
        if factor not in _ALLOWED_FACTORS:
            raise ValueError(f"不支持的倍数: {factor}，支持 1/2/4")
        if not (0 <= creativity <= 8):
            raise ValueError(f"creativity 取值范围 0~8，当前: {creativity}")

        def _emit(step: int, phase: str):
            if progress_callback is not None:
                progress_callback(step, 3, phase)

        _emit(1, "loading")

        # 输入落盘（PIL Image 或路径；统一转 RGB png 供 DGL image::load）
        tmp_in = (self.output_root / "_kandinsky_input_tmp.png").resolve()
        if isinstance(image, (str, Path)):
            src = Path(image)
            if src.suffix.lower() != ".png":
                Image.open(src).convert("RGB").save(tmp_in)
                src = tmp_in
            in_path = src
            in_label = str(image)
        else:
            image.convert("RGB").save(tmp_in)
            in_path = tmp_in
            in_label = "PIL.Image"

        run_dir = self._make_run_dir(output_dir)
        out_path = (run_dir / "output_01.png").resolve()
        in_path = Path(in_path).resolve()

        # 原图副本（_ 前缀不参与产物列表）：供放大历史点击后对比回显
        try:
            Image.open(in_path).convert("RGB").save(run_dir / "_input_original.png")
        except Exception:  # noqa: BLE001
            pass

        cmd = [
            str(self.exe),
            "-M", "dgl",
            "--script", str(self.script),
            "--autodl", "off",
            "--dgl-arg", f"dit_path={self.dit}",
            "--dgl-arg", f"vae_path={self.vae}",
            "--dgl-arg", f"input_path={in_path}",
            "--dgl-arg", f"output_path={out_path}",
            "--dgl-arg", f"upscale_factor={factor}",
            "--dgl-arg", f"creativity={creativity}",
        ]

        _emit(2, "sampling")
        t0 = time.perf_counter()
        proc = subprocess.run(
            cmd, cwd=self.model_dir, capture_output=True, text=True,
            encoding="utf-8", errors="replace",
        )
        elapsed = time.perf_counter() - t0
        _emit(3, "saving")

        if self.log_callback is not None:
            for out_line in (proc.stdout or "").splitlines():
                self.log_callback(out_line)
            for err_line in (proc.stderr or "").splitlines():
                self.log_callback(err_line, "error")

        if proc.returncode != 0:
            raise RuntimeError(f"Kandinsky 超分失败({proc.returncode}): {proc.stderr[-500:]}")
        if not out_path.exists():
            raise RuntimeError(f"Kandinsky 未产出文件: {out_path}")

        in_size = Image.open(in_path).size if not isinstance(image, Image.Image) else image.size
        out_img = Image.open(out_path).convert("RGB")
        out_size = out_img.size

        # 清理临时输入
        if tmp_in.exists():
            tmp_in.unlink()

        params = {
            "engine": "kandinsky",
            "model": self.dit.name,
            "factor": factor,
            "creativity": creativity,
            "input_size": f"{in_size[0]}x{in_size[1]}",
            "output_size": f"{out_size[0]}x{out_size[1]}",
            "elapsed_seconds": round(elapsed, 2),
        }
        record = self._save_record(run_dir, [in_label], params)
        return {"run_dir": run_dir, "record": record, "images": [out_path]}
