"""z-image 族女性人像批量测试（合规方向，横版 1920×1080，履历留档 + 主页收录）。

固定参数：
- 模型族：z-image / z-image-turbo（每组随机其一）
- 主题：成年亚洲女性人像，身形苗条修长、衣着得体；唯美、风格多样，不含性化描写
- 分类：portrait
- 尺寸：1920×1080 固定
- 提示词：本地多维度词库随机组合（发型 / 衣着 / 场景 / 姿态 / 光线 / 风格 / 氛围）

履历与收录：
- 成功批次收录主页（works pin + gallery pin），日志落盘 batch_zimage_portrait_log.json
- 失败不中断，逐条记录，可续跑 / 重试

用法（项目根目录，venv python）：
    .venv/Scripts/python.exe tools/batch_zimage_portrait.py run [50]
    .venv/Scripts/python.exe tools/batch_zimage_portrait.py retry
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

from backend.app.works_store import get_works_store  # noqa: E402
from backend.app.gallery_store import get_gallery_store  # noqa: E402

BASE_URL = "http://127.0.0.1:8000"
LOG_FILE = PROJECT_ROOT / "batch_zimage_portrait_log.json"

MODEL_POOL = ["z-image", "z-image-turbo"]
CATEGORY = "portrait"
WIDTH, HEIGHT = 1920, 1080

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


# --------------------------------------------------------------------------- #
# HTTP / 任务轮询 / 主页收录 / 日志
# --------------------------------------------------------------------------- #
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


def pin_outputs(outputs: list[str], retries: int = 10, interval: float = 2.0) -> int:
    """收录主页（works pin + gallery pin）；入库写盘有延迟，间隔重试直到记录可见。"""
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
    summary = {"total": len(items), "succeeded": 0, "failed": 0, "by_model": {}, "by_size": {}}
    for rec in items:
        if rec.get("status") == "succeeded":
            summary["succeeded"] += 1
        else:
            summary["failed"] += 1
        summary["by_model"][rec.get("model", "?")] = summary["by_model"].get(rec.get("model", "?"), 0) + 1
        size = f"{rec.get('width')}x{rec.get('height')}"
        summary["by_size"][size] = summary["by_size"].get(size, 0) + 1
    return summary


def save_log(items: list[dict]) -> None:
    LOG_FILE.write_text(
        json.dumps({"summary": rebuild_summary(items), "items": items}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_items() -> list[dict]:
    if LOG_FILE.exists():
        return json.loads(LOG_FILE.read_text(encoding="utf-8")).get("items", [])
    return []


def run(total: int = 50, seed: int = 20261217) -> None:
    rng = random.Random(seed)
    items = load_items()
    done = {r.get("task_id") for r in items if r.get("status") == "succeeded"}
    missing = max(0, total - len(done))
    print(f"[run] 目标 {total} 组，已成功 {len(done)}，待提交 {missing} 组", flush=True)

    for idx in range(1, missing + 1):
        model = _pick(rng, MODEL_POOL)
        prompt = build_prompt(rng)
        body = {"prompt": prompt, "model": model, "category": CATEGORY, "width": WIDTH, "height": HEIGHT}
        rec = {"category": CATEGORY, "model": model, "width": WIDTH, "height": HEIGHT, "prompt": prompt}
        print(f"[{idx}/{missing}] {CATEGORY} {WIDTH}x{HEIGHT} {model}", flush=True)
        try:
            res = http_post("/api/tasks/text-to-image", body)
            task_id = res["task_id"]
            rec["task_id"] = task_id
            result = wait_task(task_id)
            rec.update(result)
            if result["status"] == "succeeded":
                rec["pinned"] = pin_outputs(result["outputs"])
                print(f"  成功，收录主页 {rec['pinned']} 张", flush=True)
            else:
                print(f"  失败: {result.get('error')}", flush=True)
        except Exception as exc:  # noqa: BLE001
            rec.update({"status": "error", "outputs": [], "error": f"{type(exc).__name__}: {exc}", "elapsed": None})
            print(f"  异常: {rec['error']}", flush=True)

        items.append(rec)
        save_log(items)

    print("==== 汇总 ====")
    print(json.dumps(rebuild_summary(items), ensure_ascii=False, indent=2))


def retry_failed() -> None:
    items = load_items()
    if not items:
        raise SystemExit("未找到运行日志，无法定位失败条目")
    targets = [i for i, r in enumerate(items) if r.get("status") != "succeeded"]
    if not targets:
        print("[retry] 无失败条目需要重跑")
        return
    rng = random.Random(20261218)
    print(f"[retry] 待重跑 {len(targets)} 条", flush=True)
    for n, idx in enumerate(targets, 1):
        rec = items[idx]
        model = rec["model"]
        prompt = build_prompt(rng)
        body = {"prompt": prompt, "model": model, "category": CATEGORY, "width": WIDTH, "height": HEIGHT}
        rec.update({"prompt": prompt})
        print(f"[retry {n}/{len(targets)}] #{idx + 1} {model}", flush=True)
        try:
            res = http_post("/api/tasks/text-to-image", body)
            rec["task_id"] = res["task_id"]
            result = wait_task(res["task_id"])
            rec.update(result)
            if result["status"] == "succeeded":
                rec["pinned"] = pin_outputs(result["outputs"])
                print(f"  成功，收录主页 {rec['pinned']} 张", flush=True)
        except Exception as exc:  # noqa: BLE001
            rec.update({"status": "error", "outputs": [], "error": f"{type(exc).__name__}: {exc}", "elapsed": None})
            print(f"  异常: {rec['error']}", flush=True)
        save_log(items)

    print("==== 汇总 ====")
    print(json.dumps(rebuild_summary(items), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        total = int(sys.argv[2]) if len(sys.argv) > 2 else 50
        run(total)
    elif cmd == "retry":
        retry_failed()
    else:
        raise SystemExit(f"未知命令: {cmd}")
