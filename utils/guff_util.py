"""NInfer v3 子进程推理封装（纯文本 LLM：提示词优化 / 随机提示词 / 中译英）。

引擎与模型已归集到项目内：CLI 位于 cli/ninfer/engine/，模型位于 models/llm/；
路径常量来自 utils/paths.py（与旧 llama.cpp 封装同一位置）。

- 单次推理：每次调用起独立 ninfer.exe 子进程，不驻留显存；
- 规避 Windows argv 中文编码：messages 以 UTF-8 临时文件经 --messages 传入；
- 参考启动参数：start_3080_Abliterated.ps1（去掉 server 专属的 host/port/
  model-id/state-slots/kv-mib 等参数）。
"""

import json
import os
import random
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Iterator

from utils import paths

SCRIPT_DIR = paths.PROJECT_ROOT

# 引擎 / 模型原位目录（来自 config.yaml，见 utils.paths）
NINFER_DIR = paths.NINFER_DIR

# CLI 可执行文件（对应旧 llama-cli.exe 的位置）
LLAMA_CLI_PATH = paths.NINFER_EXE

# 模型单文件（对应旧 GGUF 模型的位置）
MODEL_PATH = paths.NINFER_MODEL

# 覆盖容器内损坏的 chat_template.jinja（内嵌模板存在非法 UTF-8 字节）
CHAT_TEMPLATE_PATH = SCRIPT_DIR / "utils" / "chat_templates" / "qwen3.jinja"

# 3080 20G 纯文本任务调优参数（取自 start_3080_Abliterated.ps1，去除 server 专属项）
_NINFER_EXTRA_ARGS = [
    "--device", "0",
    "--max-context", "65536",
    "--kv-capacity", "auto",
    "--kv-dtype", "int8",
    "--spec", "dflash2",
    "--draft-tokens", "4",
    "--lookup-ngram", "3",
    "--prefill-cublas",
    "--prefill-chunk", "4096",
    "--mlp-a8-decode",
    "--gdn-state-fp16",
    "--no-thinking",
]


def extract_ninfer_answer(stdout: str) -> str:
    """从 stdout 剥离 <think>...</think> 思考段，返回正文答案。"""
    if not stdout:
        return ""
    text = stdout
    # 成对闭合的思考段
    text = re.sub(r"<think>[\s\S]*?</think>", "", text)
    # 未闭合（被 max-new 截断）的思考段：从 <think> 起到结尾
    text = re.sub(r"<think>[\s\S]*$", "", text)
    return text.strip()


def _build_cmd(
    msg_file: str,
    max_token: int,
    temperature: float | None,
    vision: bool,
    seed: int | None,
) -> list[str]:
    """组装单次 ninfer.exe 命令行（非流式 / 流式共用）。"""
    cmd = [
        str(LLAMA_CLI_PATH),
        str(MODEL_PATH),
        "--messages",
        msg_file,
        "--max-new",
        str(max_token),
    ]
    if vision:
        cmd += ["--vision", "--vision-residency", "overlay", "--vision-max-merged", "12288"]
    else:
        cmd += ["--chat-template", str(CHAT_TEMPLATE_PATH)]
    cmd += _NINFER_EXTRA_ARGS
    if temperature is not None:
        cmd += ["--temperature", str(temperature)]
    # 未显式指定种子时随机一个，避免同 prompt 反复产出确定性文本
    resolved_seed = seed if seed is not None else random.randint(0, 2**31 - 1)
    cmd += ["--seed", str(resolved_seed)]
    return cmd


def _strip_think_stream(lines: Iterator[str]) -> Iterator[str]:
    """流式剥离跨行 <think>...</think> 段，逐行产出正文增量。

    维护 ``in_think`` 状态以兼容思考段跨多行 / 未闭合（被 max-new 截断）的情况。
    """
    in_think = False
    for line in lines:
        if in_think:
            if "</think>" in line:
                in_think = False
                line = line.split("</think>", 1)[1]
            else:
                continue
        while "<think>" in line:
            before, after = line.split("<think>", 1)
            if "</think>" in after:
                _, after = after.split("</think>", 1)
                line = before + after
            else:
                in_think = True
                line = before
                break
        if line:
            yield line


def _run_messages(
    messages: list[dict],
    max_token: int,
    temperature: float | None,
    vision: bool,
    seed: int | None = None,
) -> subprocess.Popen:
    """落盘 messages 临时文件并启动子进程，返回已启动的 Popen 句柄。"""
    msg_file = tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    )
    json.dump(messages, msg_file, ensure_ascii=False)
    msg_file.flush()
    msg_file.close()

    cmd = _build_cmd(msg_file.name, max_token, temperature, vision, seed)
    proc = subprocess.Popen(
        cmd,
        cwd=str(LLAMA_CLI_PATH.parent),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    # 把临时文件名挂在句柄上，便于 finally 清理
    proc._agci_msg_file = msg_file.name  # type: ignore[attr-defined]
    return proc


def _cleanup_proc(proc: subprocess.Popen) -> None:
    """终止残留子进程并删除 messages 临时文件。"""
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    msg_file = getattr(proc, "_agci_msg_file", None)
    if msg_file:
        try:
            os.unlink(msg_file)
        except OSError:
            pass


def run_llama_cpp_messages(
    messages: list[dict],
    max_token: int = 2048,
    temperature: float | None = None,
    vision: bool = False,
    seed: int | None = None,
) -> str:
    """完整 messages（OpenAI 结构，可含 text / image_url 分段）单次推理。

    :param messages:   OpenAI 风格消息列表；content 可为字符串或分段数组
    :param max_token: 最大生成 token 数（--max-new）
    :param temperature: 采样温度；不传用模型默认
    :param vision:     是否启用内嵌视觉塔（图文问答）。开启时使用模型内嵌
                       chat 模板（外部覆盖模板缺少媒体占位符会报错）
    :param seed:       采样种子；不传则每次随机，传同值可复现结果
    :return: 正文答案文本（已剥离 <think> 段）
    """
    proc = _run_messages(messages, max_token, temperature, vision, seed)
    try:
        stdout, _stderr = proc.communicate()
        return extract_ninfer_answer(stdout)
    finally:
        _cleanup_proc(proc)


def run_llama_cpp_messages_stream(
    messages: list[dict],
    max_token: int = 2048,
    temperature: float | None = None,
    vision: bool = False,
    seed: int | None = None,
) -> Iterator[str]:
    """流式版本：逐行读取子进程 stdout，产出正文增量片段。

    用法与 :func:`run_llama_cpp_messages` 一致；消费方中断迭代（关闭生成器）
    时，finally 会 terminate 残留子进程并清理临时文件。
    """
    proc = _run_messages(messages, max_token, temperature, vision, seed)
    try:
        for chunk in _strip_think_stream(proc.stdout):  # type: ignore[arg-type]
            yield chunk
    finally:
        _cleanup_proc(proc)


def run_llama_cpp(
    max_token: int = 2048,
    prompt: str = "hello",
    reasoning: bool = False,
    temperature: float | None = None,
    seed: int | None = None,
) -> str:
    """单次 ninfer.exe 纯文本推理；返回正文答案文本。

    :param max_token: 最大生成 token 数（--max-new）
    :param prompt:    拼好的指令文本（作为 user 消息）
    :param reasoning: 兼容旧签名；ninfer 纯文本任务固定关闭思考
    :param temperature: 采样温度；不传则用模型默认值
    :param seed:      采样种子；不传则每次随机，传同值可复现结果
    """
    messages = [{"role": "user", "content": prompt}]
    return run_llama_cpp_messages(
        messages, max_token=max_token, temperature=temperature, vision=False, seed=seed
    )


if __name__ == "__main__":
    answer = run_llama_cpp(max_token=128, prompt="用一句话介绍黄山。")
    print(answer)
