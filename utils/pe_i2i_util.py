# -*- coding: utf-8 -*-
"""PE-I2I 提示词增强封装：Qwen-Image-2.1-PE-I2I · llama.cpp CLI 单次子进程（非 server）。

把一条模糊的图像编辑短指令 + 参考图，扩写成下游编辑模型可直接执行的结构化 JSON
（``rewritten_prompt`` / ``wh_ratio`` / ``ratio_follow``）。

与文生图纯文本优化（``llm_prompt_optimizer``）是两条独立路径：本封装带图输入，
供「姿势迁移 / 多图融合」等带参考图的编辑链路在生成前先做提示词增强。

底层走 ``llama-cli.exe`` 单次子进程：不驻留显存、不起 server，与扩散模型串行共存。
配置从 ``config.yaml -> llm.pe_i2i`` 读取（见 ``utils.paths``）。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Optional, Sequence

from utils import paths

# 思考段 / 交互外壳噪声
_THINK_RE = re.compile(r"<think>[\s\S]*?(</think>|$)")
_JSON_OBJ_RE = re.compile(r"\{[\s\S]*\}")


def _strip_shell_noise(text: str) -> str:
    """剥离 llama-cli 启动横幅、日志行、交互提示符与 thinking 段，只留模型正文。"""
    out_lines: list[str] = []
    for line in text.splitlines():
        line = line.rstrip()
        if not line:
            continue
        # 日志/横幅/命令提示符等外壳行
        if line.startswith((
            "loading", "Loading", "build", "model", "ftype", "modalities",
            "using custom", "available commands", "/image", "/video", "/read",
            "/glob", "/clear", "/regen", "/exit", "Loaded media", ">", "[ Prompt",
            "Exiting", "WARNING", "WARN", "Error:", "error:",
        )):
            continue
        out_lines.append(line)
    body = "\n".join(out_lines)
    body = _THINK_RE.sub("", body)
    return body.strip()


def extract_json(text: str) -> dict:
    """从 CLI 输出里提取最后一个 JSON 对象，解析三字段。

    解析失败时回退：把剩余正文整体塞进 ``rewritten_prompt``，避免流程中断。
    """
    body = _strip_shell_noise(text)
    match = None
    for m in _JSON_OBJ_RE.finditer(body):
        match = m  # 取最后一个 JSON 对象
    if match is None:
        return {"rewritten_prompt": body, "wh_ratio": "", "ratio_follow": ""}
    raw = match.group(0)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {"rewritten_prompt": body, "wh_ratio": "", "ratio_follow": ""}
    return {
        "rewritten_prompt": str(data.get("rewritten_prompt", "") or ""),
        "wh_ratio": str(data.get("wh_ratio", "") or ""),
        "ratio_follow": str(data.get("ratio_follow", "") or ""),
    }


def _build_cmd(
    images: Sequence[Path],
    instruction: str,
    exe: Path,
    model: Path,
    mmproj: Path,
    system_prompt: Path,
    device: str,
    context: int,
    max_tokens: int,
    temperature: float,
    top_p: float,
    top_k: int,
    seed: Optional[int],
) -> list[str]:
    cmd: list[str] = [
        str(exe),
        "-m", str(model),
        "--mmproj", str(mmproj),
        "--device", device,
        "-sysf", str(system_prompt),
        "-p", instruction,
        "-n", str(max_tokens),
        "--temp", str(temperature),
        "--top-p", str(top_p),
        "--top-k", str(top_k),
        "-c", str(context),
        "--no-warmup",
        "--single-turn",
    ]
    for img in images:
        cmd += ["--image", str(img)]
    if seed is not None:
        cmd += ["--seed", str(seed)]
    return cmd


def is_configured() -> bool:
    """PE-I2I 链路是否配齐（exe / 模型 / 视觉塔 / 系统提示词都在）。"""
    return all(
        p is not None and p.is_file()
        for p in (paths.PE_I2I_EXE, paths.PE_I2I_MODEL, paths.PE_I2I_MMPROJ, paths.PE_I2I_SYSTEM_PROMPT)
    )


class PEI2IEnhancer:
    """PE-I2I 提示词增强子进程封装。"""

    def __init__(self, log_callback=None) -> None:
        self.log = log_callback or (lambda line, level="info": None)

    def enhance(
        self,
        images: Sequence[Path | str],
        instruction: str,
        seed: Optional[int] = None,
    ) -> dict:
        """跑一次提示词增强，返回解析后的三字段 dict。

        参考图顺序即 <image1>/<image2> 指代顺序；多图时指令里须用 <image1>/<image2>。
        """
        if not is_configured():
            raise RuntimeError("PE-I2I 链路未配齐（exe/模型/mmproj/系统提示词缺失）")
        img_paths = [Path(p) for p in images]
        for p in img_paths:
            if not p.exists():
                raise FileNotFoundError(f"参考图不存在: {p}")
        if not instruction.strip():
            raise ValueError("编辑指令不能为空")

        cmd = _build_cmd(
            images=img_paths,
            instruction=instruction,
            exe=paths.PE_I2I_EXE,  # type: ignore[arg-type]
            model=paths.PE_I2I_MODEL,  # type: ignore[arg-type]
            mmproj=paths.PE_I2I_MMPROJ,  # type: ignore[arg-type]
            system_prompt=paths.PE_I2I_SYSTEM_PROMPT,  # type: ignore[arg-type]
            device=paths.PE_I2I_DEVICE,
            context=paths.PE_I2I_CONTEXT,
            max_tokens=paths.PE_I2I_MAX_TOKENS,
            temperature=paths.PE_I2I_TEMP,
            top_p=paths.PE_I2I_TOP_P,
            top_k=paths.PE_I2I_TOP_K,
            seed=seed,
        )
        self.log(" ".join(cmd), "debug")

        # 关闭 thinking：PowerShell 会吞命令行 JSON 引号，走环境变量最稳
        env = os.environ.copy()
        env["LLAMA_ARG_CHAT_TEMPLATE_KWARGS"] = json.dumps(
            {"enable_thinking": False}, ensure_ascii=False
        )

        proc = subprocess.Popen(
            cmd,
            cwd=str(paths.PE_I2I_EXE.parent),  # type: ignore[union-attr]
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
        timeout = paths.PE_I2I_TIMEOUT
        try:
            stdout, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, _ = proc.communicate()
            raise RuntimeError(f"PE-I2I 推理超时（>{timeout}s）")
        result = extract_json(stdout)
        # 退出码非 0 时，只要 stdout 已产出可解析 JSON 仍采用（兼容子进程被信号终止等）
        if proc.returncode != 0 and not result.get("rewritten_prompt"):
            raise RuntimeError(
                f"PE-I2I 推理退出码 {proc.returncode}：\n{stdout[-2000:]}"
            )
        self.log(f"PE-I2I 改写结果: {result}", "info")
        return result
