"""批量女性人像文生图测试（合规方向）。

主体：成年亚洲女性，身形苗条修长，衣着得体；唯美、有设计感，风格尽量多样。
不包含任何性化身体部位刻画或暴露描写。

用法（项目根目录，venv python）：
    .venv/Scripts/python.exe tools/batch_portrait_test.py run 200   # 跑满 N 组（默认 200）
    .venv/Scripts/python.exe tools/batch_portrait_test.py retry     # 仅重跑失败/异常条目

约束：
    - 模型随机：z-image / qwen-image-2.1 / flux-3-klein
    - 尺寸随机：1024x1024 / 1920x1080 / 1080x1920
    - 提示词由本地多维度词库随机组合（人物主体固定为成年亚洲女性）
    - 成功批次默认收录到主页（记录级 + 图片级 pin）
    - 日志落盘 batch_portrait_log.json，失败不中断，逐条记录可续跑
"""

from __future__ import annotations

import json
import random
import re
import sys
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import config  # noqa: E402
from backend.app.services import decide_service  # noqa: E402
from backend.app.works_store import get_works_store  # noqa: E402
from backend.app.gallery_store import get_gallery_store  # noqa: E402
from utils import categories  # noqa: E402

BASE_URL = "http://127.0.0.1:8000"
LOG_FILE = PROJECT_ROOT / "batch_portrait_log.json"

MODEL_POOL = ["z-image", "qwen-image-2.1", "flux-3-klein"]
SIZE_POOL = [(1024, 1024), (1920, 1080), (1080, 1920)]

STAMP_RE = re.compile(r"(\d{8}_\d{6})")

# ---- 合规词库：成年亚洲女性、苗条修长、得体衣着、唯美多样风格 ----
BASE = "一位成年亚洲女性，身形苗条修长，气质清雅，五官舒展自然"

_HAIR = [
    "乌黑长直发", "栗色波浪卷发", "利落高马尾", "慵懒丸子头", "齐肩短发", "深棕色锁骨发",
    "柔顺黑色长发", "法式慵懒卷", "空气刘海短发", "微卷长发", "编发马尾", "低盘发",
]
_OUTFIT = [
    "米白色收腰连衣裙", "黑色修身西装套装", "浅色牛仔外套搭长裤", "飘逸汉服长裙", "柔软针织毛衣",
    "丝绒长款礼服", "简约白衬衫搭半裙", "素雅立领旗袍", "卡其色长风衣", "蕾丝边丝巾搭配衬衫",
    "新中式立领上衣", "浅色针织开衫", "棉麻衬衫长裙", "简约缎面长裙",
]
_PLACE = [
    "都市街头黄昏", "海边日落沙滩", "古镇青石巷弄", "咖啡馆靠窗座位", "清晨薄雾的林间",
    "城市天台夜景", "樱花纷飞的树下", "安静的书店内", "飘雪的冬日街头", "盛开的花海",
    "现代公寓落地窗前", "雨夜霓虹街巷", "山巅青草地", "美术馆画廊内", "新中式庭院",
    "玻璃花房", "复古书房", "敦煌壁画色调背景", "冬日壁炉旁", "水乡石桥边",
]
_POSE = [
    "侧身回眸浅笑", "低头轻抚发丝", "眺望远方", "侧身倚靠栏杆", "坐姿手捧咖啡",
    "抬手撩拨长发", "背影伫立迎风", "双手交叠身前", "缓步走来", "托腮静坐",
    "轻扶耳侧发饰", "侧身整理衣袖",
]
_LIGHT = [
    "金色逆光勾勒轮廓", "柔和漫射自然光", "黄昏暖调侧光", "雨夜霓虹映照",
    "清晨薄雾柔光", "窗边柔和侧光", "电影感伦勃朗光", "清透天光", "暖色烛光氛围",
    "柔和顶光写真",
]
_STYLE = [
    "85mm 时尚人像大片", "清新日系写真", "港风复古胶片质感", "浅景深虚化背景",
    "电影剧照质感", "高级商业人像", "柔焦唯美氛围", "新中式国风意境", "油画质感人像",
    "水彩朦胧插画感", "极简黑白纪实", "梦幻童话氛围", "未来科技冷调", "国风工笔韵味",
    "敦煌壁画矿物色调", "自然光生活写真", "复古暖调胶片", "杂志封面构图",
]
_MOOD = [
    "气质清冷", "神情温柔", "灵动自然", "知性优雅", "恬静松弛", "飒爽利落",
    "恬静甜美", "从容自信", "纯净清新", "温婉端庄",
]


def _pick(rng: random.Random, seq: list):
    return seq[rng.randrange(len(seq))]


def build_prompt(rng: random.Random) -> str:
    parts = [
        BASE,
        _pick(rng, _HAIR),
        _pick(rng, _OUTFIT),
        _pick(rng, _PLACE),
        _pick(rng, _POSE),
        _pick(rng, _LIGHT),
        _pick(rng, _STYLE),
        _pick(rng, _MOOD),
    ]
    return "，".join(parts) + "，画面唯美，光影细腻，构图有设计感，高质量人像写真"


def decide_category(prompt: str) -> str:
    try:
        return decide_service.classify(prompt)["key"]
    except Exception as exc:  # noqa: BLE001
        print(f"  [decide] 分类失败，回退默认: {exc}", flush=True)
        return categories.default_category()


def http_post(path: str, body: dict) -> dict:
    req = urllib.request.Request(
        BASE_URL + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def http_get(path: str) -> dict:
    with urllib.request.urlopen(BASE_URL + path, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def wait_task(task_id: str, timeout: int = 600) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(2)
        d = http_get(f"/api/tasks/{task_id}")
        st = d.get("status")
        if st in ("succeeded", "failed", "cancelled"):
            return {
                "status": st,
                "outputs": d.get("outputs") or [],
                "error": d.get("error"),
                "elapsed": d.get("elapsed_seconds"),
            }
    return {"status": "timeout", "outputs": [], "error": "轮询超时", "elapsed": None}


def pin_outputs(outputs: list[str], retries: int = 6, interval: float = 1.5) -> int:
    """把成功批次的图片收录到主页（works pin + gallery pin）。返回收录张数。

    入库（_ingest_works）与本脚本轮询之间存在调度/写盘延迟，set_pinned 查不到记录时
    间隔重试，直到 works 记录写入后再 pin。
    """
    ws = get_works_store()
    gs = get_gallery_store()
    pinned = 0
    for out in outputs:
        s = str(out).replace("\\", "/")
        m = STAMP_RE.search(s)
        if not m:
            continue
        stamp = m.group(1)
        image = s.rsplit("/", 1)[-1]
        ok = False
        for _ in range(retries):
            if ws.set_pinned(stamp, image, True):
                gs.pin(stamp, image)
                ok = True
                break
            time.sleep(interval)
        if ok:
            pinned += 1
    return pinned


def rebuild_summary(items: list[dict]) -> dict:
    summary = {"total": len(items), "succeeded": 0, "failed": 0, "by_category": {}, "by_model": {}, "by_size": {}}
    for rec in items:
        if rec.get("status") == "succeeded":
            summary["succeeded"] += 1
        else:
            summary["failed"] += 1
        summary["by_category"][rec.get("category", "?")] = summary["by_category"].get(rec.get("category", "?"), 0) + 1
        summary["by_model"][rec.get("model", "?")] = summary["by_model"].get(rec.get("model", "?"), 0) + 1
        size = f"{rec.get('width')}x{rec.get('height')}"
        summary["by_size"][size] = summary["by_size"].get(size, 0) + 1
    return summary


def save_log(items: list[dict]) -> None:
    LOG_FILE.write_text(
        json.dumps({"summary": rebuild_summary(items), "items": items}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def run(total: int, seed: int = 20261215) -> None:
    rng = random.Random(seed)
    items: list[dict] = []
    if LOG_FILE.exists():
        old = json.loads(LOG_FILE.read_text(encoding="utf-8"))
        items = old.get("items", [])
    done = {r.get("task_id") for r in items if r.get("status") == "succeeded"}
    print(f"[run] 计划 {total} 组，已成功 {len(done)} 组", flush=True)

    for idx in range(1, total + 1):
        w, h = _pick(rng, SIZE_POOL)
        model = _pick(rng, MODEL_POOL)
        prompt = build_prompt(rng)
        category = decide_category(prompt)
        body = {"prompt": prompt, "model": model, "category": category, "width": w, "height": h}
        rec = {"category": category, "model": model, "width": w, "height": h, "prompt": prompt}
        print(f"[{idx}/{total}] {category} {w}x{h} {model}", flush=True)
        try:
            res = http_post("/api/tasks/text-to-image", body)
            task_id = res["task_id"]
            rec["task_id"] = task_id
            result = wait_task(task_id)
            rec.update(result)
            if result["status"] == "succeeded":
                rec["pinned"] = pin_outputs(result["outputs"])
        except Exception as exc:  # noqa: BLE001
            rec.update({"status": "error", "outputs": [], "error": f"{type(exc).__name__}: {exc}", "elapsed": None})
            print(f"  失败: {rec['error']}", flush=True)

        items.append(rec)
        save_log(items)

    print("==== 汇总 ====")
    print(json.dumps(rebuild_summary(items), ensure_ascii=False, indent=2))


def retry_failed() -> None:
    if not LOG_FILE.exists():
        raise SystemExit("未找到运行日志，无法定位失败条目")
    data = json.loads(LOG_FILE.read_text(encoding="utf-8"))
    items = data["items"]
    targets = [i for i, r in enumerate(items) if r.get("status") != "succeeded"]
    if not targets:
        print("[retry] 无失败条目需要重跑")
        return
    rng = random.Random(20261216)
    print(f"[retry] 待重跑 {len(targets)} 条", flush=True)
    for n, idx in enumerate(targets, 1):
        rec = items[idx]
        w, h = rec["width"], rec["height"]
        model = rec["model"]
        prompt = build_prompt(rng)
        category = decide_category(prompt)
        rec.update({"prompt": prompt, "category": category})
        body = {"prompt": prompt, "model": model, "category": category, "width": w, "height": h}
        print(f"[retry {n}/{len(targets)}] #{idx + 1} {category} {w}x{h} {model}", flush=True)
        try:
            res = http_post("/api/tasks/text-to-image", body)
            rec["task_id"] = res["task_id"]
            result = wait_task(rec["task_id"])
            rec.update(result)
            if result["status"] == "succeeded":
                rec["pinned"] = pin_outputs(result["outputs"])
        except Exception as exc:  # noqa: BLE001
            rec.update({"status": "error", "outputs": [], "error": f"{type(exc).__name__}: {exc}", "elapsed": None})
            print(f"  失败: {rec['error']}", flush=True)
        save_log(items)
    print("==== 重跑后汇总 ====")
    print(json.dumps(rebuild_summary(items), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 200
        run(n)
    elif cmd == "retry":
        retry_failed()
    else:
        print(__doc__)
