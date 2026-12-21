"""LongCat-Image-Edit 扩散权重下载脚本（ModelScope 镜像，断点续传）。

只下载 Edit 专属 diffusion GGUF；文本编码器 / mmproj / VAE 复用
``models/image/longcat-image/`` 下的 T2I 共用件。

存档布局：
    models/image/longcat-image-edit/
        LongCat-Image-Edit-Q5_K_M.gguf   # diffusion（Edit 专属，含图像条件分支）

用法：
    .venv/Scripts/python.exe tools/download_longcat_edit.py
"""

from __future__ import annotations

import sys
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
BASE = "https://www.modelscope.cn/models"

# (repo, remote_path, local_rel)
FILES = [
    (
        "vantagewithai/LongCat-Image-Edit-GGUF",
        "LongCat-Image-Edit-Q5_K_M.gguf",
        "models/image/longcat-image-edit/LongCat-Image-Edit-Q5_K_M.gguf",
    ),
]


def remote_size(url: str) -> int:
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0", "Range": "bytes=0-0"}
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        cr = r.headers.get("Content-Range") or ""
        if "/" in cr:
            return int(cr.rsplit("/", 1)[1])
        return int(r.headers.get("Content-Length") or 0)


def download(repo: str, remote: str, local: Path) -> None:
    url = f"{BASE}/{repo}/resolve/master/{remote}"
    local.parent.mkdir(parents=True, exist_ok=True)
    total = remote_size(url)
    have = local.stat().st_size if local.exists() else 0

    if total and have == total:
        print(f"[skip] {local.name} 已完整 ({have/1e6:.1f} MB)")
        return
    if have > total:
        local.unlink()
        have = 0

    headers = {"User-Agent": "Mozilla/5.0"}
    if have:
        headers["Range"] = f"bytes={have}-"
    req = urllib.request.Request(url, headers=headers)

    print(f"[get ] {local.name}  {have/1e6:.1f}/{total/1e6:.1f} MB")
    mode = "ab" if have else "wb"
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=30) as r, open(local, mode) as f:
        while True:
            chunk = r.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)
            have += len(chunk)
            dt = time.time() - t0
            spd = have / 1e6 / max(dt, 1e-6)
            pct = have / total * 100 if total else 0
            print(f"       {have/1e6:.1f}/{total/1e6:.1f} MB ({pct:.1f}%) {spd:.2f} MB/s", flush=True)

    final = local.stat().st_size
    if total and final != total:
        raise RuntimeError(f"大小不符: {local.name} {final} != {total}")
    print(f"[done] {local.name}  {final/1e6:.1f} MB")


def main() -> int:
    for repo, remote, rel in FILES:
        download(repo, remote, PROJECT_ROOT / rel)
    print("全部完成。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
