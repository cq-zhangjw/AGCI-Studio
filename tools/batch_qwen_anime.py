"""Qwen-Image-2.1 成年动漫女性角色批量测试（竖版 1080×1920，履历留档 + 主页收录）。

合规口径：
- 角色明确为「成年女性」；衣着得体、姿态自然、唯美气质；不做身体曲线聚焦、不暴露、不挑逗。
- 动漫风格多样化（日系赛璐璐 / 新海诚风 / 吉卜力 / 国风插画 / 赛博朋克 / 少女漫画 / 水彩绘本等）。

固定参数：
- 模型：qwen-image-2.1
- 分类：portrait
- 尺寸：1080×1920（竖版）
- 步数：20；每组固定 seed 便于复现

履历与收录：
- 成功批次收录主页（works pin + gallery pin），日志落盘 batch_qwen_anime_log.json
- 失败不中断，逐条记录，可续跑 / 重试

用法（项目根目录，venv python）：
    .venv/Scripts/python.exe tools/batch_qwen_anime.py run [20]
    .venv/Scripts/python.exe tools/batch_qwen_anime.py retry
"""

from __future__ import annotations

import json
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
LOG_FILE = PROJECT_ROOT / "batch_qwen_anime_log.json"

MODEL = "qwen-image-2.1"
CATEGORY = "portrait"
WIDTH, HEIGHT = 1080, 1920
STEPS = 20
SEED_BASE = 20261218

STAMP_RE = re.compile(r"(\d{8}_\d{6})")

# --------------------------------------------------------------------------- #
# 20 组成人动漫女性角色（风格 / 场景 / 服装 / 发型互不重复，衣着得体）
# --------------------------------------------------------------------------- #
PROMPTS: list[dict] = [
    {
        "title": "樱花校服",
        "prompt": "一位成年女性的日系赛璐璐动漫角色立绘，乌黑长直发，穿深色校服外套与及膝百褶长裙，站在春日樱花飘落的校园步道上，姿态自然放松，柔和日光，粉色花瓣点缀，画面清新唯美，竖版全身构图，高质量动漫插画，线条干净，色彩明快。",
    },
    {
        "title": "夏日海边",
        "prompt": "一位成年女性的新海诚风格动漫角色，栗色波浪长发，白色宽松衬衫搭浅蓝牛仔裤，站在夏日海边堤坝上眺望海面，海风轻拂发丝，明亮蓝天与云层，光影通透，氛围清爽治愈，竖版半身构图，细腻动漫插画质感。",
    },
    {
        "title": "林间少女",
        "prompt": "一位成年女性的吉卜力风格动画角色，棕色齐肩短发，穿浅米色棉布连衣裙，手提小藤篮漫步在薄雾林间，阳光透过树叶洒落，清新自然的绿色调，神情温柔恬静，手绘动画质感，竖版全身构图，温暖治愈。",
    },
    {
        "title": "国风汉服",
        "prompt": "一位成年女性的国风插画角色，黑色长发挽成古典发髻配玉簪，穿淡青色交领汉服长裙，立于中式庭院回廊，身旁有翠竹与灯笼，水墨晕染背景，典雅端庄，柔和侧光，竖版全身构图，精致国风动漫插画。",
    },
    {
        "title": "赛博朋克",
        "prompt": "一位成年女性的赛博朋克动漫角色，银白短发，穿深色机能风外套与长裤，站在雨夜霓虹都市街角，彩色广告牌灯光倒映在湿润地面，冷蓝与品红撞色，酷飒利落，电影感光影，竖版半身构图，高质量科幻插画。",
    },
    {
        "title": "咖啡馆少女",
        "prompt": "一位成年女性的少女漫画风格角色，深棕色马尾，穿米白色针织开衫搭半身长裙，坐在靠窗咖啡馆座位，手捧热饮，午后柔光透过玻璃窗，背景是虚化的暖棕室内，神情温柔知性，竖版半身构图，细腻漫画质感。",
    },
    {
        "title": "花海水彩",
        "prompt": "一位成年女性的水彩绘本风格角色，柔顺浅棕长发，穿浅色披肩长裙，置身盛放的野花草地，裙摆在微风中轻扬，柔和粉紫与嫩绿配色，水彩晕染笔触，氛围梦幻田园，竖版全身构图，唯美手绘插画。",
    },
    {
        "title": "复古旗袍",
        "prompt": "一位成年女性的复古动画风格角色，黑色波浪卷发，穿素雅长旗袍与披肩，立于暖调老上海街巷黄昏，路灯与旧式招牌背景，胶片暖褐色调，端庄优雅，竖版半身构图，精致复古动漫插画。",
    },
    {
        "title": "雪地厚涂",
        "prompt": "一位成年女性的厚涂插画风格角色，深灰色高马尾，穿米白羽绒外套围针织围巾，站在飘雪冬日户外，哈出白气，冷蓝雪色与暖肤色调对比，神情沉静坚定，笔触厚重有质感，竖版全身构图，高质量数字绘画。",
    },
    {
        "title": "童话公主",
        "prompt": "一位成年女性的童话绘本风格角色，金色长卷发，穿端庄的淡紫色公主长裙，立于石砌城堡露台，背景是晚霞与远山，柔光环绕，气质高贵温婉，裙摆层次精致，竖版全身构图，梦幻童话插画。",
    },
    {
        "title": "图书馆马尾",
        "prompt": "一位成年女性的校园清新动漫角色，黑色高马尾，穿白衬衫与格纹长裙，坐在安静图书馆窗边翻书，午后自然光斜照书架，浅景深，神情专注沉静，色调明亮干净，竖版半身构图，日系青春动画质感。",
    },
    {
        "title": "和风祭典",
        "prompt": "一位成年女性的和风动漫角色，黑色长发束起，穿素雅夏日浴衣配腰带，站在夜晚祭典街道，远处烟花与灯笼齐放，暖橙灯光映照，轻松愉快氛围，竖版全身构图，精致日系祭典插画。",
    },
    {
        "title": "街头潮流",
        "prompt": "一位成年女性的街头潮流动漫角色，利落短发，穿宽松卫衣与工装长裤、板鞋，倚在城市涂鸦墙旁，姿态松弛随性，明亮白日光线，撞色街头风格，竖版全身构图，现代潮流插画质感。",
    },
    {
        "title": "森林精灵",
        "prompt": "一位成年女性的森林精灵动漫角色，浅绿编发，头戴枝叶花冠，穿素色亚麻长裙，立于苔藓覆盖的古老林间，阳光光束与萤火点缀，清新绿色调，气质空灵自然，竖版全身构图，梦幻奇幻插画。",
    },
    {
        "title": "爵士酒吧",
        "prompt": "一位成年女性的复古爵士风动漫角色，深色波浪卷发，穿端庄的黑色长裙礼服，坐在爵士酒吧钢琴旁，暖黄灯光与暗色木质背景，光影层次柔和，知性优雅氛围，竖版半身构图，复古电影感插画。",
    },
    {
        "title": "星空幻想",
        "prompt": "一位成年女性的星空幻想动漫角色，深蓝长发，穿星纹斗篷长袍，立于月夜山巅仰望银河，星云与流星环绕，冷紫蓝夜空配色，气质神秘沉静，竖版全身构图，宏大唯美科幻奇幻插画。",
    },
    {
        "title": "秋日街巷",
        "prompt": "一位成年女性的秋日动漫角色，栗色中长发，穿卡其色长风衣与长裤短靴，走在铺满落叶的老城街巷，金黄枫叶随风飘落，暖调黄昏光线，神情松弛从容，竖版全身构图，细腻治愈系动画质感。",
    },
    {
        "title": "湖畔夏日",
        "prompt": "一位成年女性的夏日湖畔动漫角色，束起长发，穿浅色防晒罩衫与长裙，坐在湖边木栈道旁，背景是碧绿湖水与远山，明亮夏日自然光，清新透气色调，神情舒展，竖版半身构图，日系清爽插画。",
    },
    {
        "title": "冬日圣诞",
        "prompt": "一位成年女性的冬日温馨动漫角色，棕色长发配毛线帽，穿宽松毛衣与围巾，站在飘雪的圣诞小镇街道，身旁有暖光橱窗与装饰灯串，暖红与米白色调，笑容温暖，竖版半身构图，节日氛围插画。",
    },
    {
        "title": "太空制服",
        "prompt": "一位成年女性的未来科幻动漫角色，利落黑发，穿浅蓝色制服套装，立于太空站观景窗前，窗外是地球与星轨，冷白科技光，气质干练沉静，竖版全身构图，精致硬科幻动漫插画。",
    },
]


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


def _submit(prompt: str, seed: int) -> dict:
    body = {
        "prompt": prompt,
        "model": MODEL,
        "category": CATEGORY,
        "width": WIDTH,
        "height": HEIGHT,
        "num_inference_steps": STEPS,
        "seed": seed,
    }
    res = http_post("/api/tasks/text-to-image", body)
    return res


def run(total: int = 20) -> None:
    items = load_items()
    done = {r.get("title") for r in items if r.get("status") == "succeeded"}
    plan = [p for p in PROMPTS if p["title"] not in done]
    plan = plan[:max(0, total - len(done))]
    print(f"[run] 目标 {total} 组，已成功 {len(done)}，待提交 {len(plan)} 组", flush=True)

    for n, spec in enumerate(plan, 1):
        seed = SEED_BASE + n
        rec = {
            "category": CATEGORY,
            "model": MODEL,
            "width": WIDTH,
            "height": HEIGHT,
            "title": spec["title"],
            "prompt": spec["prompt"],
            "seed": seed,
        }
        print(f"[{n}/{len(plan)}] {spec['title']} {WIDTH}x{HEIGHT}", flush=True)
        try:
            res = _submit(spec["prompt"], seed)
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
    print(f"[retry] 待重跑 {len(targets)} 条", flush=True)
    for n, idx in enumerate(targets, 1):
        rec = items[idx]
        print(f"[retry {n}/{len(targets)}] #{idx + 1} {rec.get('title')}", flush=True)
        try:
            res = _submit(rec["prompt"], rec.get("seed") or SEED_BASE + idx)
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
        save_log(items)

    print("==== 汇总 ====")
    print(json.dumps(rebuild_summary(items), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        total = int(sys.argv[2]) if len(sys.argv) > 2 else 20
        run(total)
    elif cmd == "retry":
        retry_failed()
    else:
        raise SystemExit(f"未知命令: {cmd}")
