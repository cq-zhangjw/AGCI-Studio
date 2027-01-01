# -*- coding: utf-8 -*-
"""PE 提示词增强封装：Qwen-Image-2.1-PE 系列 · llama.cpp CLI 单次子进程（非 server）。

两条独立路径：

- **PE-I2I（带参考图）**：把编辑短指令 + 参考图扩写成结构化编辑 JSON
  （``rewritten_prompt`` / ``wh_ratio`` / ``ratio_follow``），供「姿势迁移 / 多图融合」。
- **PE-T2I（纯文本）**：把文生图短词扩写成结构化英文长提示词 + 宽高比
  （``rewritten_prompt`` / ``wh_ratio``），供文生图链路前置。

底层走 ``llama-cli.exe`` 单次子进程：不驻留显存、不起 server，与扩散模型串行共存。
配置从 ``config.yaml -> llm.llama-cli.model_config`` 读取（见 ``utils.paths``）。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Optional, Sequence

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
    """从 CLI 输出里提取最后一个 JSON 对象，解析提示词字段。

    解析失败时回退：把剩余正文整体塞进 ``rewritten_prompt``，避免流程中断。
    字段缺失（如 T2I 无 ``ratio_follow``）回退为空串。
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


# --------------------------------------------------------------------------- #
# 各变体配置（从 utils.paths 读 config.yaml 解析结果）
# --------------------------------------------------------------------------- #

def _variant_config() -> dict[str, dict[str, Any]]:
    return {
        "i2i": {
            "label": "PE-I2I",
            "exe": paths.PE_CLI_EXE,
            "model": paths.PE_I2I_MODEL,
            "mmproj": paths.PE_I2I_MMPROJ,
            "system_prompt": paths.PE_I2I_SYSTEM_PROMPT,
            "device": paths.PE_I2I_DEVICE,
            "context": paths.PE_I2I_CONTEXT,
            "max_tokens": paths.PE_I2I_MAX_TOKENS,
            "temperature": paths.PE_I2I_TEMP,
            "top_p": paths.PE_I2I_TOP_P,
            "top_k": paths.PE_I2I_TOP_K,
            "timeout": paths.PE_I2I_TIMEOUT,
        },
        "t2i": {
            "label": "PE-T2I",
            "exe": paths.PE_CLI_EXE,
            "model": paths.PE_T2I_MODEL,
            "mmproj": None,  # 纯文本模型，无视觉塔
            "system_prompt": paths.PE_T2I_SYSTEM_PROMPT,
            "device": paths.PE_T2I_DEVICE,
            "context": paths.PE_T2I_CONTEXT,
            "max_tokens": paths.PE_T2I_MAX_TOKENS,
            "temperature": paths.PE_T2I_TEMP,
            "top_p": paths.PE_T2I_TOP_P,
            "top_k": paths.PE_T2I_TOP_K,
            "timeout": paths.PE_T2I_TIMEOUT,
        },
    }


def _configured(variant: str) -> bool:
    cfg = _variant_config()[variant]
    needed: list[Optional[Path]] = [cfg["exe"], cfg["model"], cfg["system_prompt"]]
    if cfg["mmproj"] is not None:
        needed.append(cfg["mmproj"])
    return all(p is not None and p.is_file() for p in needed)


def _build_cmd(
    cfg: dict[str, Any],
    images: Sequence[Path],
    instruction: str,
    seed: Optional[int],
) -> list[str]:
    cmd: list[str] = [
        str(cfg["exe"]),
        "-m", str(cfg["model"]),
        "--device", cfg["device"],
        "-sysf", str(cfg["system_prompt"]),
        "-p", instruction,
        "-n", str(cfg["max_tokens"]),
        "--temp", str(cfg["temperature"]),
        "--top-p", str(cfg["top_p"]),
        "--top-k", str(cfg["top_k"]),
        "-c", str(cfg["context"]),
        "--no-warmup",
        "--single-turn",
    ]
    if cfg["mmproj"] is not None:
        cmd += ["--mmproj", str(cfg["mmproj"])]
    for img in images:
        cmd += ["--image", str(img)]
    if seed is not None:
        cmd += ["--seed", str(seed)]
    return cmd


def _run(
    variant: str,
    images: Sequence[Path | str],
    instruction: str,
    seed: Optional[int],
    log,
) -> dict:
    cfg = _variant_config()[variant]
    label = cfg["label"]
    if not _configured(variant):
        raise RuntimeError(f"{label} 链路未配齐（exe/模型/系统提示词缺失）")
    img_paths = [Path(p) for p in images]
    for p in img_paths:
        if not p.exists():
            raise FileNotFoundError(f"参考图不存在: {p}")
    if not instruction.strip():
        raise ValueError("提示词不能为空")

    cmd = _build_cmd(cfg, img_paths, instruction, seed)
    log(" ".join(cmd), "debug")

    # 关闭 thinking：PowerShell 会吞命令行 JSON 引号，走环境变量最稳
    env = os.environ.copy()
    env["LLAMA_ARG_CHAT_TEMPLATE_KWARGS"] = json.dumps(
        {"enable_thinking": False}, ensure_ascii=False
    )

    proc = subprocess.Popen(
        cmd,
        cwd=str(cfg["exe"].parent),  # type: ignore[union-attr]
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    timeout = cfg["timeout"]
    try:
        stdout, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        stdout, _ = proc.communicate()
        raise RuntimeError(f"{label} 推理超时（>{timeout}s）")
    result = extract_json(stdout)
    # 退出码非 0 时，只要 stdout 已产出可解析 JSON 仍采用（兼容子进程被信号终止等）
    if proc.returncode != 0 and not result.get("rewritten_prompt"):
        raise RuntimeError(
            f"{label} 推理退出码 {proc.returncode}：\n{stdout[-2000:]}"
        )
    log(f"{label} 改写结果: {result}", "info")
    return result


# --------------------------------------------------------------------------- #
# 对外封装
# --------------------------------------------------------------------------- #

def is_configured() -> bool:
    """PE-I2I 链路是否配齐（exe / 模型 / 视觉塔 / 系统提示词都在）。"""
    return _configured("i2i")


def is_t2i_configured() -> bool:
    """PE-T2I 链路是否配齐（exe / 模型 / 系统提示词都在）。"""
    return _configured("t2i")


class PEI2IEnhancer:
    """PE-I2I 提示词增强子进程封装（带参考图）。"""

    def __init__(self, log_callback=None) -> None:
        self.log = log_callback or (lambda line, level="info": None)

    def enhance(
        self,
        images: Sequence[Path | str],
        instruction: str,
        seed: Optional[int] = None,
    ) -> dict:
        """跑一次提示词增强，返回解析后的字段 dict。

        参考图顺序即 <image1>/<image2> 指代顺序；多图时指令里须用 <image1>/<image2>。
        """
        return _run("i2i", images, instruction, seed, self.log)


class PET2IEnhancer:
    """PE-T2I 提示词增强子进程封装（纯文本，无参考图）。"""

    def __init__(self, log_callback=None) -> None:
        self.log = log_callback or (lambda line, level="info": None)

    def enhance(
        self,
        instruction: str,
        seed: Optional[int] = None,
    ) -> dict:
        """跑一次纯文本提示词增强，返回 ``{rewritten_prompt, wh_ratio, ratio_follow}``。"""
        return _run("t2i", [], instruction, seed, self.log)
