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


def probe(path: Path) -> None:
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        frames = w.getnframes()
        pcm = w.readframes(frames)
    data = array.array("h")
    data.frombytes(pcm[: len(pcm) // 2 * 2])
    cnt = len(data)
    if not cnt:
        print(f"{path.name:24s} 空文件")
        return
    dur = cnt / sr
    peak = max(abs(x) for x in data)
    rms = (sum(x * x for x in data) / cnt) ** 0.5
    jumps = sum(1 for i in range(1, cnt) if abs(data[i] - data[i - 1]) > 12000)
    logs = len(LOG_RE.findall(pcm))
    win = max(1, int(sr * 0.1))
    loud = [
        (sum(x * x for x in data[k : k + win]) / win) ** 0.5 > 800
        for k in range(0, max(1, cnt - win), win)
    ]
    first = loud.index(True) * win / sr if any(loud) else 0.0
    last = (len(loud) - loud[::-1].index(True)) * win / sr if any(loud) else 0.0
    print(
        f"{path.name:24s} {dur:6.2f}s voice={last - first:6.2f}s [{first:5.2f}-{last:5.2f}] "
        f"peak={peak:5d} rms={rms:6.0f} jump%={jumps * 100 / cnt:5.2f} log={logs}"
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
