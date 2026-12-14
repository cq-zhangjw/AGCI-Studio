"""视频创作平台接口联合测试（文生视频 / 参考图生视频）。

用法：
  python tests/test_video_api.py text-to-video
  python tests/test_video_api.py image-to-video

流程：健康检查 -> 提交任务 -> 轮询至终态 -> 校验产物存在 -> 结果写 tests/results_video_*.json
说明：H3 CLI 每次调用独立加载模型，单 worker 串行，单次生成约 5~6 分钟（含模型加载）。
"""

import json
import sys
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REF = Path(
    r"E:\h3-ncnn-vulkan-20261201-windows\h3-ncnn-vulkan-20261201-windows\tests\assets\kf1.png"
)
RESULTS_DIR = PROJECT_ROOT / "tests" / "results"


def _get_task(client: httpx.Client, task_id: str, retries: int = 5) -> dict:
    """轮询 GET，兼容瞬时断连（Server disconnected / 连接重置）。"""
    last_exc: Exception | None = None
    for _ in range(retries):
        try:
            r = client.get(f"/api/tasks/{task_id}")
            r.raise_for_status()
            return r.json()
        except (httpx.TransportError, httpx.RemoteProtocolError, OSError) as exc:
            last_exc = exc
            time.sleep(3)
    raise last_exc  # type: ignore[misc]


def wait_terminal(client: httpx.Client, task_id: str, timeout: int = 900) -> dict:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = _get_task(client, task_id)
        if last["status"] in ("succeeded", "failed", "cancelled"):
            return last
        time.sleep(5)
    raise TimeoutError(f"任务 {task_id} 超时未完成")


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "image-to-video"
    assert mode in ("text-to-video", "image-to-video"), mode

    client = httpx.Client(base_url=BASE, timeout=30)
    health = client.get("/api/health").json()
    print("[health]", health)

    submitted_prompt = ""
    if mode == "text-to-video":
        submitted_prompt = "雪山脚下的平静湖泊，清晨薄雾弥漫，阳光缓缓洒在水面，镜头轻微向前推进。"
        body = {
            "prompt": submitted_prompt,
            "category": "landscape",
            "width": 640,
            "height": 384,
            "seconds": 1.0,
            "steps": 5,
            "seed": 42,
            "ratio": "16:9",
        }
        res = client.post("/api/tasks/text-to-video", json=body)
    else:
        ref = Path(DEFAULT_REF)
        if not ref.is_file():
            raise FileNotFoundError(f"参考图不存在: {ref}")
        files = {"image": (ref.name, ref.read_bytes(), "image/png")}
        submitted_prompt = "红色陶瓷茶壶置于浅色桌面，白色蒸汽从壶嘴缓缓升起，光线柔和自然。"
        data = {
            "prompt": submitted_prompt,
            "width": "640",
            "height": "384",
            "seconds": "1.0",
            "steps": "5",
            "seed": "42",
            "category": "food",
        }
        res = client.post("/api/tasks/image-to-video", files=files, data=data)

    res.raise_for_status()
    submitted = res.json()
    task_id = submitted["task_id"]
    print("[submitted]", submitted)

    task = wait_terminal(client, task_id)
    print("[status]", task["status"], "progress=", task["progress"])

    # 校验产物文件
    outputs = task.get("outputs") or []
    verified = []
    for url in outputs:
        name = url.rsplit("/", 1)[-1]
        # outputs 路径形如 /api/outputs/<stamp>/<file>
        stamp = url.split("/")[3] if len(url.split("/")) > 3 else ""
        file_path = PROJECT_ROOT / "outputs" / stamp / name
        verified.append(
            {
                "url": url,
                "stamp": stamp,
                "file": str(file_path),
                "exists": file_path.is_file(),
                "size_bytes": file_path.stat().st_size if file_path.is_file() else 0,
            }
        )

    params = task.get("params") or {}
    # 配对校验：落库提示词必须与提交一致，防止提示词/产物错位
    prompt_matched = str(params.get("prompt", "")) == submitted_prompt
    result = {
        "mode": mode,
        "task_id": task_id,
        "status": task["status"],
        "submitted_prompt": submitted_prompt,
        "prompt_matched": prompt_matched,
        "created_at": task["created_at"],
        "finished_at": task.get("finished_at"),
        "elapsed_seconds": task.get("elapsed_seconds"),
        "model_load_seconds": task.get("model_load_seconds"),
        "params": params,
        "outputs": verified,
        "error": task.get("error"),
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = RESULTS_DIR / f"results_video_{mode.replace('-', '_')}.json"
    out_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n===== 测试结果 =====")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"\n结果已保存: {out_file}")

    if task["status"] != "succeeded" or not all(v["exists"] for v in verified) or not prompt_matched:
        sys.exit(1)


if __name__ == "__main__":
    main()
