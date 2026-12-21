"""端到端测试：LongCat-Image-Edit 参考图编辑（走后端 /api/tasks/edit）。"""
import json
import time
from pathlib import Path

import requests

BASE = "http://127.0.0.1:8000"
ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "outputs" / "longcat_design_01" / "output_01.png"

prompt = "保持海报版式与配色不变，将主标题改为“龙腾四海”"

with REF.open("rb") as f:
    img_bytes = f.read()

resp = requests.post(
    f"{BASE}/api/tasks/edit",
    files={"image": (REF.name, img_bytes, "image/png")},
    data={
        "prompt": prompt,
        "model": "longcat-image-edit",
        "num_inference_steps": "28",
        "width": "1280",
        "height": "720",
    },
    timeout=30,
)
print("submit status:", resp.status_code, resp.text)
resp.raise_for_status()
task_id = resp.json()["task_id"]
print("task_id:", task_id)

deadline = time.time() + 300
last = None
while time.time() < deadline:
    t = requests.get(f"{BASE}/api/tasks/{task_id}", timeout=30).json()
    status = t.get("status")
    if status != last:
        print("status:", status)
        last = status
    if status in ("success", "succeeded", "failed", "done", "completed", "error"):
        print(json.dumps(t, ensure_ascii=False, indent=2))
        break
    time.sleep(3)
else:
    print("TIMEOUT")
