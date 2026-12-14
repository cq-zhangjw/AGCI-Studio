"""音频创作平台接口联合测试（文本朗读 / 音色设计 / 音色克隆 / 小说配音占位）。

用法：
  python tests/test_tts_api.py text-to-speech
  python tests/test_tts_api.py voice-design
  python tests/test_tts_api.py voice-clone
  python tests/test_tts_api.py novel-dub

流程：健康检查 -> 提交任务 -> 轮询至终态 -> 校验产物存在且非空 -> 提示词配对 ->
结果写 tests/results/results_tts_<mode>.json。

说明：qwen-tts.cpp 为 CPU 推理，每次调用独立加载模型；单 worker 串行，
单条短语音约 10~20 秒（含模型加载）。
"""

import json
import sys
import time
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8000"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
REF_WAV = Path(r"E:\my_projects\local-acp-agent\models\qwen3-tts\ref.wav")
RESULTS_DIR = PROJECT_ROOT / "tests" / "results"
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".m4a"}

MODES = ("text-to-speech", "voice-design", "voice-clone", "novel-dub")


def _get_task(client: httpx.Client, task_id: str, retries: int = 5) -> dict:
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
    last = None
    while time.time() < deadline:
        last = _get_task(client, task_id)
        if last["status"] in ("succeeded", "failed", "cancelled"):
            return last
        time.sleep(5)
    raise TimeoutError(f"任务 {task_id} 超时未完成")


def verify_outputs(outputs: list) -> list:
    verified = []
    for url in outputs:
        name = url.rsplit("/", 1)[-1]
        stamp = url.split("/")[3] if len(url.split("/")) > 3 else ""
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
    mode = sys.argv[1] if len(sys.argv) > 1 else "text-to-speech"
    assert mode in MODES, f"未知模式: {mode}"

    client = httpx.Client(base_url=BASE, timeout=30)
    health = client.get("/api/health").json()
    print("[health]", health)

    submitted_prompt = ""
    task_id: str | None = None
    novel_status: int | None = None

    if mode == "novel-dub":
        # 占位接口：应返回 501 NOT_IMPLEMENTED
        res = client.post("/api/tasks/novel-dub")
        novel_status = res.status_code
        print("[novel-dub]", res.status_code, res.json())
        result = {
            "mode": mode,
            "status_code": novel_status,
            "status_ok": res.status_code == 501,
            "response": res.json(),
        }
    elif mode == "text-to-speech":
        submitted_prompt = "你好，欢迎体验本地语音合成，这是一条预设音色朗读测试。"
        body = {
            "prompt": submitted_prompt,
            "category": "work",
            "lang": "chinese",
            "speaker": "ono_anna",
            "temp": 0.7,
            "seed": 42,
            "top_k": 50,
            "top_p": 1.0,
            "rep_pen": 1.05,
        }
        res = client.post("/api/tasks/text-to-speech", json=body)
        res.raise_for_status()
        task_id = res.json()["task_id"]
    elif mode == "voice-design":
        submitted_prompt = "声音设计测试，今天天气不错，适合出门散步。"
        body = {
            "prompt": submitted_prompt,
            "category": "work",
            "lang": "chinese",
            "instruct": "年轻女性，中高音域，温柔亲切，语速稍慢",
            "temp": 0.7,
            "seed": 42,
            "top_k": 50,
            "top_p": 1.0,
            "rep_pen": 1.05,
        }
        res = client.post("/api/tasks/voice-design", json=body)
        res.raise_for_status()
        task_id = res.json()["task_id"]
    else:  # voice-clone
        if not REF_WAV.is_file():
            raise FileNotFoundError(f"参考音频不存在: {REF_WAV}")
        submitted_prompt = "参考音色克隆测试，你好，很高兴认识你。"
        files = {"ref_wav": (REF_WAV.name, REF_WAV.read_bytes(), "audio/wav")}
        data = {
            "prompt": submitted_prompt,
            "lang": "chinese",
            "temp": "0.7",
            "seed": "42",
            "top_k": "50",
            "top_p": "1.0",
            "rep_pen": "1.05",
            "category": "work",
        }
        res = client.post("/api/tasks/voice-clone", files=files, data=data)
        res.raise_for_status()
        task_id = res.json()["task_id"]

    if task_id:
        print("[submitted]", task_id)
        task = wait_terminal(client, task_id)
        print("[status]", task["status"], "progress=", task["progress"])

        verified = verify_outputs(task.get("outputs") or [])
        params = task.get("params") or {}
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
        ok = (
            task["status"] == "succeeded"
            and verified
            and all(v["exists"] and v["is_audio"] and v["size_bytes"] > 0 for v in verified)
            and prompt_matched
        )
    else:
        ok = result["status_ok"]  # type: ignore[assignment]

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_file = RESULTS_DIR / f"results_tts_{mode.replace('-', '_')}.json"
    out_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n===== 测试结果 =====")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"\n结果已保存: {out_file}")

    if not ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
