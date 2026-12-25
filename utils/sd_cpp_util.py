"""stable-diffusion.cpp (GGUF) 通用 CLI 推理封装。

通过调用官方预编译的 `sd-cli.exe`（子进程）执行任意 GGUF 模型推理，
零 torch / transformers 依赖，天然规避 sd-server HTTP 路由在 Windows
预编译版上的崩溃问题。

支持模型形态：
    - 文生图        （无参考图）
    - 单图编辑      （1 张参考图 `-r`）
    - 多图融合      （多张参考图 `-r`，Qwen-Image 系列最多 10 张，FLUX 系列按模型支持）

输出约定（与 utils/qwen_21_util.py 保持一致）：
    outputs/<YYYYMMDD_hhmmss>/
        ├── input_prompt.txt   # 本次生成的提示词（及参数记录）
        └── output_01.png      # 生成图片

用法示例：
    from utils.sd_cpp_util import SdCppUtil

    util = SdCppUtil(
        diffusion_model="models/gguf/qwen_image_2.1-Q8_0.gguf",
        llm="models/gguf/Qwen3VL-8B-Instruct-Q4_K_M.gguf",
        llm_vision="models/gguf/mmproj-Qwen3VL-8B-Instruct-F16.gguf",
        vae="models/gguf/qwen_image_2.1_vae_bf16.safetensors",
        default_cfg_scale=2.5,
    )
    out = util.text_to_image("a red fox in the snow", seed=42)
    out = util.edit_image("merge both images", images=["a.png", "b.png"])

进度说明：
    采样进度行（`| 3/20 - 2.01s/it`）逐行解析 → progress_callback 按
    真实 step 回调；传 preview_interval=N 时额外启用 sd-cli `--preview vae`，
    中途预览图落盘后回调带 preview_path（前端可显示生成过程）。
"""

from __future__ import annotations

import datetime
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional, Union

from PIL import Image

from utils import image_resize, paths

_PROJECT_ROOT = paths.PROJECT_ROOT
_DEFAULT_OUTPUT_ROOT = _PROJECT_ROOT / "outputs"

# 已知 GGUF 组件文件名 -> 自动发现用（按 key 提供给 _auto_model_paths）
# 模型目录统一为 models/gguf（FLUX.2 与 Qwen-Image-2.1 均已迁移）
KNOWN_MODEL_FILES: dict[str, List[str]] = {
    "diffusion_model": [
        "qwen_image_2.1-Q8_0.gguf",
        "qwen_image_2.1-Q4_K.gguf",
        "qwen-image-2512-Q4_K_M.gguf",
        "qwen-image-2.1-turbo-Q8_0.gguf",
        "flux-2-klein-9b-Q8_0.gguf",
        "flux-3-image-klein-Q8_0.gguf",
        "z-image-Q8_0.gguf",
        "z-image-turbo-Q8_0.gguf",
        "MOSS-Image-Base-Q8_0.gguf",
        "MOSS-Image-SFT-Q8_0.gguf",
        "LongCat-Image-Q5_K_M.gguf",
        "longcat_edit_bfl_format-Q4_K_M.gguf",
    ],
    "llm": [
        "Qwen2.5-VL-7B-Instruct-UD-Q4_K_XL.gguf",
        "Qwen2.5-VL-7B-Instruct-Q4_K_M.gguf",
        "Qwen3VL-8B-Instruct-Q4_K_M.gguf",
        "Qwen3-8B-Q4_K_M.gguf",
        "Qwen3.5-9B-Q8_0.gguf",
        "Qwen3-4B-Q8_0.gguf",
        "Qwen3VL-4B-Instruct-Q8_0.gguf",
        "ministral-3-3b.safetensors",
    ],
    "llm_vision": ["mmproj-Qwen3VL-8B-Instruct-F16.gguf", "mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf", "mmproj-F16.gguf"],
    "vae": [
        "qwen_image_vae.safetensors",
        "qwen_image_2.1_vae_bf16.safetensors",
        "flux2-vae.safetensors",
        "ae.safetensors",
        "diffusion_pytorch_model.safetensors",
    ],
}

# 自动发现搜索目录（单一模型根目录，来自 config.yaml 的 image.sd-cli.model_dir）
_MODEL_SEARCH_DIRS = [paths.SD_CPP_MODEL_DIR]

_RE_SAMPLING_MS = re.compile(r"sampling completed, taking\s+([\d.]+)s")
_RE_GENERATE_MS = re.compile(r"generate_image completed in\s+([\d.]+)s")
# 采样进度行（stdout 每步一行）：`  |====>    | 3/20 -   2.01s/it`
# 用 `- X.XXs/it` 后缀与模型加载进度条（`72/397 - 1.32GB/s`）区分
_RE_SAMPLING_STEP = re.compile(r"(\d+)/(\d+)\s+-\s+[\d.]+\s*s/it")


class SdCppUtil:
    """stable-diffusion.cpp 通用推理封装（子进程模式，无状态）。"""

    def __init__(
        self,
        diffusion_model: Optional[Union[str, Path]] = None,
        llm: Optional[Union[str, Path]] = None,
        llm_vision: Optional[Union[str, Path]] = None,
        vae: Optional[Union[str, Path]] = None,
        tokenizer: Optional[Union[str, Path]] = None,
        cli_path: Optional[Union[str, Path]] = None,
        device: str = "cuda",
        cpu_offload: bool = False,
        default_steps: int = 20,
        default_cfg_scale: Optional[float] = None,
        default_sampler: Optional[str] = None,
        default_flow_shift: Optional[float] = None,
        default_sigmas: Optional[str] = None,
        output_root: Union[str, Path] = _DEFAULT_OUTPUT_ROOT,
        extra_args: Optional[dict] = None,
        diffusion_fa: bool = False,
        lora_dir: Optional[Union[str, Path]] = None,
        lora: Optional[str] = None,
    ) -> None:
        """初始化。

        Args:
            diffusion_model: 主扩散模型 GGUF 路径；None 时在 models/gguf 自动发现
            llm: 文本编码器 GGUF 路径（Qwen-Image 系需 Qwen3-VL，FLUX 系需 Qwen3-4B）
            llm_vision: 视觉塔 mmproj（编辑/多图参考必需；纯文本编码器可省略）
            vae: VAE safetensors 路径（必须与主模型 latent 通道配套）
            cli_path: sd-cli.exe 路径；None 时默认 cli/sd_cpp/bin/sd-cli.exe
            device: "cuda" 或 "cpu"（cuda 自动 fit，20G 显存下 Q8 可全载）
            cpu_offload: 是否加 --offload-to-cpu（显存紧张时使用）
            default_steps: 默认采样步数
            default_cfg_scale: 默认 CFG；None 时不传（用 CLI 内置默认）
            output_root: 输出根目录
            extra_args: 追加固定 CLI 参数 dict（如 {"--batch-count": 1}）
        """
        self.sd_cpp_root = _PROJECT_ROOT / "sd_cpp"
        self.diffusion_model = self._resolve_component(
            "diffusion_model", diffusion_model
        )
        self.llm = self._resolve_component("llm", llm)
        self.llm_vision = self._resolve_component("llm_vision", llm_vision)
        self.vae = self._resolve_component("vae", vae)
        self.tokenizer = self._resolve_component("tokenizer", tokenizer)
        self.cli_path = Path(cli_path) if cli_path else paths.SD_CPP_EXE
        self.device = device
        self.cpu_offload = cpu_offload
        self.default_steps = default_steps
        self.default_cfg_scale = default_cfg_scale
        self.default_sampler = default_sampler
        self.default_flow_shift = default_flow_shift
        self.default_sigmas = default_sigmas
        self.output_root = Path(output_root)
        self.extra_args = dict(extra_args or {})
        self.diffusion_fa = bool(diffusion_fa)
        # LoRA 挂载：lora_dir 为目录，lora 为 `名字:权重` 规格（落到 prompt 的 <lora:名字:权重>）
        self.lora_dir = self._resolve_component("lora_dir", lora_dir)
        self.lora = str(lora) if lora else None
        # 可选日志回调：逐行回灌 CLI 合并输出到任务运行日志（service 层注入）
        self.log_callback: Optional[Callable[[str, Optional[str]], None]] = None
        if not self.cli_path.exists():
            raise FileNotFoundError(f"sd-cli 不存在: {self.cli_path}")

    # ------------------------------------------------------------------ #
    # 内部：路径解析
    # ------------------------------------------------------------------ #
    def _resolve_component(
        self, key: str, value: Optional[Union[str, Path]]
    ) -> Optional[str]:
        if value is not None and str(value) != "":
            p = Path(value)
            if not p.is_absolute():
                p = _PROJECT_ROOT / p
            return str(p)
        # 可选组件（llm_vision / mmproj）不做自动发现兜底：不同模型视觉塔不通用，
        # 配置留空即表示该模型不需要；自动发现仅用于必需组件。
        if key in ("llm_vision", "tokenizer"):
            return None
        # 自动发现：models/gguf 与 sd_cpp/models（按 _MODEL_SEARCH_DIRS 顺序）
        for model_dir in _MODEL_SEARCH_DIRS:
            for name in KNOWN_MODEL_FILES.get(key, []):
                cand = model_dir / name
                if cand.exists():
                    return str(cand)
        return None

    def _require_components(self) -> List[str]:
        missing = [k for k in ("diffusion_model", "llm", "vae") if getattr(self, k) is None]
        if missing:
            raise FileNotFoundError(
                f"缺少必需组件: {missing}，请显式传入或在 models/gguf 放置对应文件"
            )
        return [self.diffusion_model, self.llm, self.vae]

    # ------------------------------------------------------------------ #
    # 内部：命令构建 / 运行 / 日志解析
    # ------------------------------------------------------------------ #
    def _build_command(
        self,
        prompt: str,
        images: Optional[List[str]],
        width: int,
        height: int,
        steps: int,
        seed: Optional[int],
        negative_prompt: Optional[str],
        cfg_scale: Optional[float],
        output_path: Path,
        extra: dict,
    ) -> List[str]:
        self._require_components()
        cmd = [str(self.cli_path)]
        cmd += ["--diffusion-model", self.diffusion_model]
        cmd += ["--llm", self.llm]
        if self.llm_vision:
            cmd += ["--llm_vision", self.llm_vision]
        cmd += ["--vae", self.vae]
        if self.tokenizer:
            cmd += ["--tokenizer", self.tokenizer]
        if self.cpu_offload:
            cmd += ["--offload-to-cpu"]
        if self.lora_dir and self.lora:
            cmd += ["--lora-model-dir", str(self.lora_dir)]
        # LoRA 通过 prompt 前缀激活；prompt 里已自带 <lora:...> 时不重复拼接
        prompt_text = prompt
        if self.lora and "<lora:" not in prompt:
            prompt_text = f"<lora:{self.lora}> {prompt}"
        cmd += ["-p", prompt_text]
        cmd += ["-H", str(int(height)), "-W", str(int(width))]
        cmd += ["--steps", str(int(steps))]
        if cfg_scale is not None:
            cmd += ["--cfg-scale", str(float(cfg_scale))]
        if self.default_sampler:
            cmd += ["--sampling-method", str(self.default_sampler)]
        if self.default_flow_shift is not None:
            cmd += ["--flow-shift", str(float(self.default_flow_shift))]
        if self.default_sigmas:
            cmd += ["--sigmas", str(self.default_sigmas)]
        if seed is not None:
            cmd += ["--seed", str(int(seed))]
        if negative_prompt:
            cmd += ["-n", negative_prompt]
        for img in images or []:
            cmd += ["-r", img]  # 参考图（单图编辑 / 多图融合共用）
        if self.diffusion_fa:
            cmd += ["--diffusion-fa"]  # diffusion 层 flash attention（无值开关）
        for k, v in {**self.extra_args, **extra}.items():
            cmd += [str(k), str(v)]
        cmd += ["-o", str(output_path)]
        return cmd

    @staticmethod
    def _parse_log(text: str) -> dict:
        m_s = _RE_SAMPLING_MS.search(text)
        m_g = _RE_GENERATE_MS.search(text)
        return {
            "sampling_seconds": float(m_s.group(1)) if m_s else None,
            "generate_seconds": float(m_g.group(1)) if m_g else None,
        }

    def _run_cli(
        self,
        cmd: List[str],
        progress_callback: Optional[Callable[[int, int, Optional[str]], None]],
        total_steps: int,
    ) -> str:
        """启动子进程并捕获合并输出；逐行解析真实采样进度回调。

        回调签名 progress_callback(step, total, preview_path=None)：
        - 采样进度行（`| 3/20 - 2.01s/it`）→ 每步回调真实 step；
        - preview 路径由调用方（generate 的监控线程）另行回调。
        """
        env = os.environ.copy()
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        assert proc.stdout is not None
        chunks: List[str] = []
        try:
            for line in proc.stdout:
                chunks.append(line)
                if self.log_callback is not None:
                    self.log_callback(line.rstrip())
                if progress_callback is not None:
                    m = _RE_SAMPLING_STEP.search(line)
                    if m:
                        progress_callback(int(m.group(1)), int(m.group(2)))
        except BaseException:
            # 回调异常（如任务取消 TaskCancelled）：终止 CLI 子进程，避免 GPU 被僵尸进程占用（docs/41 §1）
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass
            proc.wait()
            raise
        proc.wait()
        text = "".join(chunks)
        if proc.returncode != 0:
            if self.log_callback is not None:
                for err_line in text.splitlines()[-25:]:
                    self.log_callback(err_line, "error")
            raise RuntimeError(
                f"sd-cli 退出码 {proc.returncode}:\n"
                + "\n".join(text.splitlines()[-25:])
            )
        if progress_callback is not None:
            progress_callback(total_steps, total_steps)
        return text

    # ------------------------------------------------------------------ #
    # 内部：输出落盘（与 qwen_21_util 保持同构）
    # ------------------------------------------------------------------ #
    def _cleanup_stale_previews(self) -> None:
        """清理历史残留的中途预览图（崩溃 / 中断遗留），避免过程图堆积被作品库误收录。"""
        if not self.output_root.exists():
            return
        for old in self.output_root.glob("*/*_preview_*.png"):
            try:
                old.unlink(missing_ok=True)
            except OSError:
                pass

    def _make_run_dir(self, run_dir: Optional[Union[str, Path]]) -> Path:
        if run_dir is None:
            stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            run_dir = self.output_root / stamp
        run_dir = Path(run_dir)
        # 每次新生成前回收上一次及历史残留的中途预览图
        self._cleanup_stale_previews()
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir

    def _save_prompt_record(
        self,
        run_dir: Path,
        prompt: str,
        images: Optional[List[Image.Image]],
        params: Optional[dict],
    ) -> Path:
        lines = ["[prompt]", prompt, ""]
        if images:
            lines += [
                "[input images]",
                "\n".join(f"- {i}: {img.size} mode={img.mode}" for i, img in enumerate(images)),
                "",
            ]
        if params:
            lines += ["[params]", "\n".join(f"{k}: {v}" for k, v in params.items()), ""]
        record = run_dir / "input_prompt.txt"
        record.write_text("\n".join(lines), encoding="utf-8")
        return record

    # ------------------------------------------------------------------ #
    # 对外 API
    # ------------------------------------------------------------------ #
    def generate(
        self,
        prompt: str,
        images: Optional[Union[str, Path, Image.Image, List[Union[str, Path, Image.Image]]]] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
        num_inference_steps: Optional[int] = None,
        seed: Optional[int] = None,
        negative_prompt: Optional[str] = None,
        cfg_scale: Optional[float] = None,
        output_dir: Optional[Union[str, Path]] = None,
        prefix: str = "output",
        progress_callback: Optional[Callable[[int, int, Optional[str]], None]] = None,
        **extra,
    ) -> dict:
        """统一生成入口（签名对齐 utils/qwen_21_util.py 的 generate）。

        - images 为 None        -> 文生图
        - images 为单图/多图    -> 编辑/多图融合（全部作为参考图 `-r` 传入）
        - width/height 为 None 时：默认 1024；编辑模式继承第一张输入图尺寸
        - cfg_scale 为 None 时使用构造时的 default_cfg_scale

        progress_callback(step, total, preview_path=None)：
        采样过程中按真实步数回调；若传 preview_interval=N（配合 sd-cli
        `--preview vae`），中途预览图落盘时会带 preview_path 回调。

        返回 {"run_dir": Path, "prompt_record": Path, "images": List[Path]}
        """
        # 参考图规范化（转 RGB；超界参考图先等比缩小到安全边界，避免大图撑爆显存）
        input_imgs: List[Image.Image] = []
        ref_paths: List[str] = []
        ref_meta: Optional[dict] = None  # 主参考图（第一张）元数据，供结果还原原尺寸
        if images is not None:
            img_list = images if isinstance(images, (list, tuple)) else [images]
            for idx, item in enumerate(img_list):
                if isinstance(item, (str, Path)):
                    img = Image.open(str(item)).convert("RGB")
                else:
                    img = item.convert("RGB")
                img, meta = image_resize.shrink_to_bounds(
                    img, max_side=paths.IMAGE_REF_MAX_SIDE
                )
                if idx == 0:
                    ref_meta = meta
                input_imgs.append(img)
                # 统一落临时文件供 CLI 读取（缩小版必须经临时文件，不再直引原路径）
                tmp = self.output_root / "_sd_cpp_tmp" / f"ref_{len(ref_paths)}.png"
                tmp.parent.mkdir(parents=True, exist_ok=True)
                img.save(tmp)
                ref_paths.append(str(tmp))
            if width is None and height is None:
                w, h = input_imgs[0].size
                width, height = w, h

        if width is None:
            width = 1024
        if height is None:
            height = 1024
        # 生成尺寸规划：目标长边超界时，底层先按 <=边界 的等比小尺寸生成，
        # 产出后再超分还原到目标尺寸；显示 / 存储统一使用目标尺寸。
        plan = image_resize.plan_generation_size(width, height, paths.IMAGE_REF_MAX_SIDE)
        target_w, target_h = plan["target"]
        gen_w, gen_h = plan["gen"]
        steps = self.default_steps if num_inference_steps is None else int(num_inference_steps)
        cfg = self.default_cfg_scale if cfg_scale is None else cfg_scale

        run_dir = self._make_run_dir(output_dir)
        out_path = run_dir / f"{prefix}_01.png"

        # 可选预览进度（preview_interval>0 时启用）：sd-cli 落盘中途预览图，
        # 后台线程监控新文件并回调 progress_callback(step, total, preview_path)
        preview_interval = int(extra.pop("preview_interval", 0) or 0)
        cmd_extra = dict(extra)
        preview_pattern = None
        if preview_interval > 0:
            cmd_extra["--preview"] = "vae"
            cmd_extra["--preview-interval"] = str(preview_interval)
            preview_pattern = run_dir / f"{prefix}_preview_%03d.png"
            cmd_extra["--preview-path"] = str(preview_pattern)

        cmd = self._build_command(
            prompt=prompt,
            images=ref_paths,
            width=gen_w,
            height=gen_h,
            steps=steps,
            seed=seed,
            negative_prompt=negative_prompt,
            cfg_scale=cfg,
            output_path=out_path,
            extra=cmd_extra,
        )

        t_start = time.perf_counter()

        # 监控线程：轮询 preview 落盘（子进程运行期间），新文件 -> 回调带路径
        stop_watch = threading.Event()
        watcher: Optional[threading.Thread] = None

        def _watch_previews() -> None:
            if preview_pattern is None:
                return
            seen: list[str] = []
            while not stop_watch.is_set():
                candidates = sorted(run_dir.glob(f"{prefix}_preview_*.png"))
                for p in candidates:
                    key = p.name
                    if key in seen:
                        continue
                    seen.append(key)
                    try:
                        idx = int(key.rsplit("_", 1)[1].split(".")[0])
                    except ValueError:  # noqa: PERF203
                        continue
                    if progress_callback is not None:
                        est_step = min((idx + 1) * preview_interval, steps)
                        progress_callback(est_step, steps, str(p))
                    # 覆盖式：只保留最新一张中途预览，其余立即删除（目录不留过程图）
                    for old in seen[:-1]:
                        old_path = run_dir / old
                        if old_path.is_file():
                            try:
                                old_path.unlink()
                            except OSError:
                                pass
                time.sleep(0.4)

        if preview_interval > 0 and progress_callback is not None:
            watcher = threading.Thread(target=_watch_previews, name="preview-watch", daemon=True)
            watcher.start()

        try:
            log_text = self._run_cli(cmd, progress_callback, steps)
        finally:
            stop_watch.set()
            if watcher is not None:
                watcher.join(timeout=1.0)
        # 任务结束：清理全部中途预览图（最终产物 output_01.png 已落盘，
        # 中间图不留目录，避免被作品库/主页误收编）
        if preview_pattern is not None:
            try:
                for old in run_dir.glob(f"{prefix}_preview_*.png"):
                    old.unlink(missing_ok=True)
            except OSError:
                pass
        elapsed = time.perf_counter() - t_start
        timing = self._parse_log(log_text)

        # 还原目标尺寸：优先把被缩小的参考图还原原始尺寸；否则大尺寸生成还原到目标尺寸。
        # 此处超分仅为产物后处理，直接调用 RealESRGANUtil，不经过 upscale_service，
        # 因此不会作为 upscale 任务进入超分历史记录。
        ref_resized = bool(ref_meta and ref_meta["resized"])
        restore_to = (
            ref_meta["original_size"]
            if ref_resized
            else (plan["target"] if plan["upscale"] else None)
        )

        params = {
            "width": restore_to[0] if restore_to else target_w,
            "height": restore_to[1] if restore_to else target_h,
            "gen_width": gen_w,
            "gen_height": gen_h,
            "upscaled": restore_to is not None,
            "num_inference_steps": steps,
            "seed": seed,
            "cfg_scale": cfg,
            "model": self.diffusion_model,
            "backend": "stable-diffusion.cpp (sd-cli)",
            "device": self.device,
            "cpu_offload": self.cpu_offload,
            "elapsed_seconds": round(elapsed, 2),
            "steps_per_second": round(steps / elapsed, 2) if elapsed else None,
        }
        if timing.get("sampling_seconds"):
            params["sampling_seconds"] = round(timing["sampling_seconds"], 2)
        if ref_meta is not None:
            params["ref_original_size"] = f"{ref_meta['original_size'][0]}x{ref_meta['original_size'][1]}"
            params["ref_target_size"] = f"{ref_meta['target_size'][0]}x{ref_meta['target_size'][1]}"
            params["ref_resized"] = ref_meta["resized"]

        saved = [out_path] if out_path.exists() else []
        if saved and restore_to:
            try:
                from utils.realesrgan_util import RealESRGANUtil
                sr_util = RealESRGANUtil(output_root=self.output_root)
                restored = image_resize.upscale_back(
                    saved[0],
                    restore_to,
                    upscale_util=sr_util,
                    output_dir=run_dir,
                )
                restored.save(saved[0])
                # 超分工具自带的输入小图副本（_ 前缀）仅为放大历史对比回显，
                # 生成/编辑产物场景无需保留，删除以免被作品库收编为快照。
                snap = run_dir / "_input_original.png"
                if snap.exists():
                    snap.unlink(missing_ok=True)
                params["restored_to_target"] = True
            except Exception:  # noqa: BLE001
                params["restored_to_target"] = False

        record = self._save_prompt_record(run_dir, prompt, input_imgs or None, params)
        return {"run_dir": run_dir, "prompt_record": record, "images": saved}

    def text_to_image(
        self,
        prompt: str,
        width: int = 1024,
        height: int = 1024,
        num_inference_steps: Optional[int] = None,
        seed: Optional[int] = None,
        negative_prompt: Optional[str] = None,
        output_dir: Optional[Union[str, Path]] = None,
        **kwargs,
    ) -> dict:
        """文生图。返回 {"run_dir", "prompt_record", "images"}。"""
        return self.generate(
            prompt=prompt,
            images=None,
            width=width,
            height=height,
            num_inference_steps=num_inference_steps,
            seed=seed,
            negative_prompt=negative_prompt,
            output_dir=output_dir,
            **kwargs,
        )

    def edit_image(
        self,
        prompt: str,
        image: Union[str, Path, Image.Image, List[Union[str, Path, Image.Image]]],
        width: Optional[int] = None,
        height: Optional[int] = None,
        num_inference_steps: Optional[int] = None,
        seed: Optional[int] = None,
        negative_prompt: Optional[str] = None,
        output_dir: Optional[Union[str, Path]] = None,
        **kwargs,
    ) -> dict:
        """图像编辑 / 多图融合（单图或列表，全部作为参考图）。"""
        return self.generate(
            prompt=prompt,
            images=image,
            width=width,
            height=height,
            num_inference_steps=num_inference_steps,
            seed=seed,
            negative_prompt=negative_prompt,
            output_dir=output_dir,
            **kwargs,
        )

    def reset(self) -> None:
        """子进程模式无持久状态，保留以兼容旧接口（no-op）。"""
        return None

    @staticmethod
    def gpu_memory_info() -> str:
        """返回 nvidia-smi 显存快照（不依赖 torch）。"""
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=10,
            )
            used_mb, total_mb = [int(x) for x in out.stdout.strip().split(",")[:2]]
            return f"used={used_mb}MiB total={total_mb}MiB"
        except Exception:
            return "nvidia-smi not available"


def aspect_size(ratio: str) -> tuple[int, int]:
    """按官方宽高比表返回 (width, height)。"""
    if ratio not in ASPECT_RATIOS:
        raise ValueError(f"unsupported ratio {ratio!r}, choose from {list(ASPECT_RATIOS)}")
    return ASPECT_RATIOS[ratio]


# 官方推荐宽高比（Qwen-Image-2.1 原生 2K，与 qwen_21_util 一致）
ASPECT_RATIOS: dict[str, tuple[int, int]] = {
    "1:1": (2048, 2048),
    "4:3": (2400, 1792),
    "3:4": (1792, 2400),
    "3:2": (2528, 1696),
    "2:3": (1696, 2528),
    "16:9": (2752, 1536),
    "9:16": (1536, 2752),
}
