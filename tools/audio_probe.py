"""音频产物体检：时长 / 有效语音区间 / 峰值 / RMS / 采样跳变 / 日志残留。

小说配音排查噪音时用的脚本，收敛成常规工具，后续改动 TTS 链路可直接回归。

用法::

    python tools/audio_probe.py outputs/20261221_225549
    python tools/audio_probe.py outputs/20261221_225549/dub_full.wav

判读要点：

- ``jump%``：相邻采样跳变 >12000 的占比。正常语音 0–3%，接近 20% 说明 PCM 被非音频数据污染。
- ``log``：命中 ``[...]`` 结构日志行的条数，非 0 说明 CLI 日志混进了 PCM。
- ``voice``：0.1 s 窗 RMS>800 的首末区间，用来确认段落没有被大段低幅残响撑长。
"""

from __future__ import annotations

import argparse
import array
import re
import sys
import wave
from pathlib import Path

LOG_RE = re.compile(rb"\[[\x20-\x7e\r\n\t]{4,600}?\r?\n")


def _read_wav(path: Path) -> tuple[int, int, array.array]:
    """读 wav，返回 (采样率, 位深, 归一化到 int16 量程的采样)。

    只支持 PCM16 与 IEEE float32 单声道/多声道交错数据；float32 统一映射到
    ±32767 量程，便于与项目里其它 16 bit 产物直接对比指标。
    """
    raw = path.read_bytes()
    if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise ValueError("不是 RIFF/WAVE 文件")
    pos = 12
    fmt = None
    data = b""
    while pos + 8 <= len(raw):
        cid = raw[pos : pos + 4]
        size = int.from_bytes(raw[pos + 4 : pos + 8], "little")
        body = raw[pos + 8 : pos + 8 + size]
        if cid == b"fmt ":
            fmt = body
        elif cid == b"data":
            data = body
        pos += 8 + size + (size & 1)
    if not fmt or not data:
        raise ValueError("缺少 fmt/data 块")
    tag = int.from_bytes(fmt[0:2], "little")
    channels = int.from_bytes(fmt[2:4], "little")
    rate = int.from_bytes(fmt[4:8], "little")
    bits = int.from_bytes(fmt[14:16], "little")
    if tag == 1 and bits == 16:
        a = array.array("h")
        a.frombytes(data[: len(data) // 2 * 2])
        return rate, 16, a
    if tag == 3 and bits == 32:
        f = array.array("f")
        f.frombytes(data[: len(data) // 4 * 4])
        a = array.array("h", (max(-32768, min(32767, int(round(x * 32767)))) for x in f))
        return rate, 32, a
    raise ValueError(f"不支持的格式 tag={tag} bits={bits} channels={channels}")


def probe(path: Path) -> None:
    try:
        sr, bits, data = _read_wav(path)
    except Exception as e:  # noqa: BLE001
        print(f"{path.name:24s} 读取失败: {e}")
        return
    cnt = len(data)
    if not cnt:
        print(f"{path.name:24s} 空文件")
        return
    dur = cnt / sr
    peak = max(abs(x) for x in data)
    rms = (sum(x * x for x in data) / cnt) ** 0.5
    jumps = sum(1 for i in range(1, cnt) if abs(data[i] - data[i - 1]) > 12000)
    logs = len(LOG_RE.findall(data.tobytes())) if bits == 16 else -1
    win = max(1, int(sr * 0.1))
    loud = [
        (sum(x * x for x in data[k : k + win]) / win) ** 0.5 > 800
        for k in range(0, max(1, cnt - win), win)
    ]
    first = loud.index(True) * win / sr if any(loud) else 0.0
    last = (len(loud) - loud[::-1].index(True)) * win / sr if any(loud) else 0.0
    log_s = str(logs) if logs >= 0 else "n/a"
    print(
        f"{path.name:24s} {dur:6.2f}s voice={last - first:6.2f}s [{first:5.2f}-{last:5.2f}] "
        f"peak={peak:5d} rms={rms:6.0f} jump%={jumps * 100 / cnt:5.2f} log={log_s} bits={bits}"
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="音频产物体检")
    ap.add_argument("target", help="wav 文件或包含 wav 的目录")
    args = ap.parse_args()
    target = Path(args.target)
    if target.is_dir():
        files = sorted(target.glob("*.wav"))
        if not files:
            print(f"{target} 下没有 wav")
            return 1
        print(f"# {target}（{len(files)} 个 wav）")
        for f in files:
            probe(f)
    elif target.is_file():
        probe(target)
    else:
        print(f"路径不存在: {target}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
