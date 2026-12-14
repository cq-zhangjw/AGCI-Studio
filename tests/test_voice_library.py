"""我的音色库联合测试：保存音色 -> 列表 -> 快照访问 -> 用我的音色朗读 -> 删除校验。

流程：
  1. 健康检查；取一条已有 voice-design 产物作为源音频；
  2. POST /api/voices 保存为「我的音色」；
  3. GET /api/voices 校验列表，GET preview_url 校验快照可访问且非空；
  4. POST /api/tasks/text-to-speech 带 voice_id 提交朗读，轮询至终态，校验产物存在非空、参数回填；
  5. DELETE /api/voices/{id} 校验删除，再重建一条保留供前端确认。

结果写 tests/results/results_voice_library.json。
"""

import json
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = PROJECT_ROOT / "tests" / "results"
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".m4a"}


def get_task(client: httpx.Client, task_id: str, retries: int = 5) -> dict:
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


def wait_terminal(client: httpx.Client, task_id: str, timeout: int = 600) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        last = get_task(client, task_id)
        if last["status"] in ("succeeded", "failed", "cancelled"):
            return last
        time.sleep(5)
    raise TimeoutError(f"任务 {task_id} 超时未完成")


def verify_outputs(outputs: list) -> list:
    verified = []
    for url in outputs:
        name = url.rsplit("/", 1)[-1]
        parts = url.split("/")
        stamp = parts[3] if len(parts) > 3 else ""
        file_path = PROJECT_ROOT / "outputs" / stamp / name
        ext = Path(name).suffix.lower()
        verified.append(
            {
                "url": url,
                "stamp": stamp,
                "file": str(file_path),
                "exists": file_path.is_file(),
                "ext": ext,
                "is_audio": ext in AUDIO_EXTS,
                "size_bytes": file_path.stat().st_size if file_path.is_file() else 0,
            }
        )
    return verified


def main() -> None:
    client = httpx.Client(base_url=BASE, timeout=30)
    result: dict = {"steps": {}, "all_passed": False}

    health = client.get("/api/health").json()
    print("[health]", health)
    result["steps"]["health"] = health

    # 1. 找一条音色设计产物
    design = client.get("/api/outputs", params={"limit": 20, "type": "voice-design"}).json()["runs"]
    if not design:
        raise RuntimeError("缺少 voice-design 历史产物，请先在音色设计生成一条")
    src = design[0]
    source_stamp, source_file = src["stamp"], src["images"][0]
    instruct = (src.get("params") or {}).get("instruct")
    print("[source]", source_stamp, source_file)
    result["steps"]["source"] = {"stamp": source_stamp, "file": source_file, "instruct": instruct}

    # 2. 保存音色
    save_body = {
        "name": "测试·温柔女声",
        "source_stamp": source_stamp,
        "source_file": source_file,
        "instruct": instruct,
        "lang": "chinese",
    }
    save_res = client.post("/api/voices", json=save_body)
    save_res.raise_for_status()
    voice = save_res.json()
    voice_id = voice["id"]
    print("[saved]", voice_id, voice["name"])
    result["steps"]["save"] = {"status_code": save_res.status_code, "voice": voice}

    # 3. 列表 + 快照访问
    voices = client.get("/api/voices").json()["voices"]
    listed = [v for v in voices if v["id"] == voice_id]
    preview = client.get(voice["preview_url"])
    result["steps"]["list"] = {
        "count": len(voices),
        "listed": len(listed) == 1,
        "preview_status": preview.status_code,
        "preview_bytes": len(preview.content),
        "preview_ok": preview.status_code == 200 and len(preview.content) > 0,
    }
    print("[list]", result["steps"]["list"])

    # 4. 用我的音色朗读
    body = {
        "prompt": "你好，这是一条使用我的音色库合成的朗读测试。",
        "category": "work",
        "lang": "chinese",
        "voice_id": voice_id,
        "temp": 0.7,
        "seed": 42,
        "top_k": 50,
        "top_p": 1.0,
        "rep_pen": 1.05,
    }
    res = client.post("/api/tasks/text-to-speech", json=body)
    res.raise_for_status()
    task_id = res.json()["task_id"]
    print("[submitted]", task_id)
    task = wait_terminal(client, task_id)
    print("[status]", task["status"], "elapsed=", task.get("elapsed_seconds"))

    verified = verify_outputs(task.get("outputs") or [])
    params = task.get("params") or {}
    result["steps"]["speak"] = {
        "task_id": task_id,
        "status": task["status"],
        "elapsed_seconds": task.get("elapsed_seconds"),
        "voice_id_param": params.get("voice_id"),
        "ref_wav_param": params.get("_ref_wav_path"),
        "outputs": verified,
        "outputs_ok": all(v["exists"] and v["is_audio"] and v["size_bytes"] > 0 for v in verified),
    }

    # 5. 删除校验
    del_res = client.delete(f"/api/voices/{voice_id}")
    del_res.raise_for_status()
    after_del = client.get("/api/voices").json()["voices"]
    result["steps"]["delete"] = {
        "status_code": del_res.status_code,
        "removed": all(v["id"] != voice_id for v in after_del),
    }
    print("[delete]", result["steps"]["delete"])

    # 重建一条保留，供前端朗读页「我的音色」选用确认
    rebuild = client.post("/api/voices", json=save_body).json()
    result["steps"]["rebuild"] = {"voice": rebuild}

    checks = [
        result["steps"]["list"]["listed"],
        result["steps"]["list"]["preview_ok"],
        task["status"] == "succeeded",
        result["steps"]["speak"]["outputs_ok"],
        result["steps"]["speak"]["voice_id_param"] == voice_id,
        bool(result["steps"]["speak"]["ref_wav_param"]),
        result["steps"]["delete"]["removed"],
    ]
    result["all_passed"] = all(checks)

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / "results_voice_library.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[result]", out, "all_passed=", result["all_passed"])


if __name__ == "__main__":
    main()
