"""批量文生图测试脚本。

用法（项目根目录，venv python）：
    # 1. 清库（需先停止后端服务，避免 MooFile 句柄占用）
    .venv/Scripts/python.exe tools/batch_image_test.py reset

    # 2. 启动后端服务后，串行跑 200 组（100 女性丰满 + 100 随机）
    .venv/Scripts/python.exe tools/batch_image_test.py run

    # 3. 仅重跑日志中失败/异常的条目（沿用原分类/模型/尺寸，随机组重新生成提示词）
    .venv/Scripts/python.exe tools/batch_image_test.py retry

条件：
    - 尺寸三选一：1920×1080 / 1024×1024 / 1080×1920
    - 模型从已配置且权重齐全的图像模型中随机
    - 女性组固定「年轻漂亮、纤瘦、胸部丰满的亚洲女性」，多维度词库组合差异化
    - 提示词由本地 LLM 生成，作品分类由 decide 模型按提示词判断（置信度最高项）
    - 日志落盘 batch_run_log.json，失败不中断，单张超时兜底
"""

from __future__ import annotations

import json
import random
import sys
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app import config  # noqa: E402
from backend.app.services import decide_service  # noqa: E402
from utils import categories, paths  # noqa: E402

BASE_URL = "http://127.0.0.1:8000"
LOG_FILE = PROJECT_ROOT / "batch_run_log.json"

SIZE_POOL = [(1920, 1080), (1024, 1024), (1080, 1920)]

# ---- 女性组多维度词库（保证 100 条组合差异化，避免提示词雷同）----
FEMALE_BASE = "一位年轻漂亮、纤瘦、胸部丰满的亚洲女性"
_HAIR = [
    "乌黑长直发", "栗色波浪卷发", "高马尾", "慵懒丸子头", "齐肩短发", "深棕色锁骨发",
    "柔顺黑色长发", "法式慵懒卷", "空气刘海短发", "微卷长发",
]
_OUTFIT = [
    "白色吊带连衣裙", "黑色修身西装套装", "浅色牛仔外套", "飘逸汉服长裙", "柔软针织毛衣",
    "丝绒晚礼服", "简约运动背心", "素雅旗袍", "卡其色风衣", "蕾丝吊带衫",
]
_PLACE = [
    "都市街头黄昏", "海边日落沙滩", "古镇青石巷弄", "咖啡馆靠窗座位", "清晨薄雾的林间",
    "城市天台夜景", "樱花纷飞的树下", "安静的书店内", "飘雪的冬日街头", "盛开的花海",
    "现代公寓落地窗前", "雨夜霓虹街巷", "山巅青草地", "度假泳池边", "美术馆画廊内",
]
_POSE = [
    "侧身回眸浅笑", "低头轻抚发丝", "眺望远方", "侧身倚靠栏杆", "坐姿手捧咖啡",
    "抬手撩拨长发", "背影伫立迎风", "双手交叠身前", "缓步走来", "托腮静坐",
]
_LIGHT = [
    "金色逆光勾勒轮廓", "柔和漫射自然光", "黄昏暖调侧光", "雨夜霓虹映照",
    "清晨薄雾柔光", "窗边柔和侧光", "电影感伦勃朗光", "清透天光", "暖色烛光氛围",
]
_STYLE = [
    "85mm 人像特写", "全身时尚大片构图", "清新日系写真", "港风复古胶片质感",
    "浅景深虚化背景", "电影剧照质感", "高级商业人像", "柔焦唯美氛围", "细腻皮肤质感",
]
_MOOD = [
    "气质清冷", "神情温柔", "灵动自然", "知性优雅", "恬静松弛", "飒爽利落",
    "甜美可人", "成熟妩媚", "纯净清新", "从容自信",
]


def _pick(rng: random.Random, seq: list):
    return seq[rng.randrange(len(seq))]


def build_female_prompt(rng: random.Random) -> str:
    parts = [
        FEMALE_BASE,
        _pick(rng, _HAIR),
        _pick(rng, _OUTFIT),
        _pick(rng, _PLACE),
        _pick(rng, _POSE),
        _pick(rng, _LIGHT),
        _pick(rng, _STYLE),
        _pick(rng, _MOOD),
    ]
    return "，".join(parts) + "，画面唯美，光影细腻，高质量人像写真"


# 提示词最短有效长度：低于该值视为 LLM 空输出，触发重试；仍为空则跳过该条，不提交（后端 min_length=1）
MIN_PROMPT_LEN = 8


def gen_random_prompt(llm_service, target_model: str, retries: int = 3) -> str:
    """调用本地 LLM 生成适配目标模型的随机提示词；空/过短时重试，仍无效返回空串。"""
    for attempt in range(1, retries + 1):
        rp = llm_service.random_prompt(style="", with_text=False, target_model=target_model)
        prompt = (rp.get("prompt") or "").strip()
        if len(prompt) >= MIN_PROMPT_LEN:
            return prompt
        print(f"  [prompt] 第 {attempt}/{retries} 次返回空/过短，重试…", flush=True)
        time.sleep(2)
    return ""


def decide_category(prompt: str) -> str:
    """用 decide 模型按提示词判断分类；失败回退默认分类。"""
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


def reset_db() -> None:
    """清空任务/统计/作品库与历史批次产物（保留本脚本与日志）。"""
    removed = []
    for d in config.DB_DIR.glob("db_*"):
        if d.is_dir():
            import shutil
            shutil.rmtree(d, ignore_errors=True)
            removed.append(str(d.relative_to(PROJECT_ROOT)))
    # outputs 批次目录（保留 _uploads）
    if config.OUTPUT_DIR.is_dir():
        for d in config.OUTPUT_DIR.iterdir():
            if d.is_dir() and d.name != "_uploads":
                import shutil
                shutil.rmtree(d, ignore_errors=True)
                removed.append(str(d.relative_to(PROJECT_ROOT)))
    print(f"[reset] 已清理 {len(removed)} 个目录")
    for r in removed:
        print("  -", r)


def wait_task(task_id: str, timeout: int = 600) -> dict:
    """轮询任务至终态；返回 {status, outputs, error, elapsed}。"""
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


def rebuild_summary(items: list[dict]) -> dict:
    """根据全部条目重算汇总（成功/失败、分类分布、模型分布）。"""
    summary = {"total": len(items), "succeeded": 0, "failed": 0, "by_category": {}, "by_model": {}}
    for rec in items:
        if rec.get("status") == "succeeded":
            summary["succeeded"] += 1
        else:
            summary["failed"] += 1
        cat = rec.get("category", "?")
        mdl = rec.get("model", "?")
        summary["by_category"][cat] = summary["by_category"].get(cat, 0) + 1
        summary["by_model"][mdl] = summary["by_model"].get(mdl, 0) + 1
    return summary


def retry_failed(seed: int = 20261215) -> None:
    """读取运行日志，把所有非 succeeded 条目沿用原分类/模型/尺寸重新生成并提交。"""
    if not LOG_FILE.exists():
        raise SystemExit("未找到运行日志，无法定位失败条目")
    data = json.loads(LOG_FILE.read_text(encoding="utf-8"))
    items = data["items"]
    targets = [i for i, rec in enumerate(items) if rec.get("status") != "succeeded"]
    if not targets:
        print("[retry] 无失败条目需要重跑")
        return
    print(f"[retry] 待重跑 {len(targets)} 条", flush=True)

    from backend.app.services import llm_service
    llm_service.ensure_ready()
    rng = random.Random(seed)

    for n, idx in enumerate(targets, 1):
        rec = items[idx]
        group = rec.get("group", "random")
        model = rec["model"]
        w, h = rec["width"], rec["height"]
        if group == "female":
            prompt = build_female_prompt(rng)
        else:
            prompt = gen_random_prompt(llm_service, model)
        category = decide_category(prompt)
        rec["prompt"] = prompt
        rec["category"] = category
        body = {"prompt": prompt, "model": model, "category": category, "width": w, "height": h}
        print(f"[retry {n}/{len(targets)}] #{idx + 1} {group} {category} "
              f"{w}x{h} {model}", flush=True)
        try:
            if len(prompt.strip()) < MIN_PROMPT_LEN:
                raise ValueError("LLM 仍返回空/过短提示词，跳过提交")
            res = http_post("/api/tasks/text-to-image", body)
            rec["task_id"] = res["task_id"]
            rec.update(wait_task(rec["task_id"]))
        except Exception as exc:  # noqa: BLE001
            rec.update({"status": "error", "outputs": [], "error": f"{type(exc).__name__}: {exc}", "elapsed": None})
            print(f"  失败: {rec['error']}", flush=True)

        LOG_FILE.write_text(
            json.dumps({"summary": rebuild_summary(items), "items": items}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    print("==== 重跑后汇总 ====")
    print(json.dumps(rebuild_summary(items), ensure_ascii=False, indent=2))


def run(female_n: int, random_n: int, seed: int = 20261214) -> None:
    rng = random.Random(seed)
    models = list(paths.image_model_configs().keys())
    if not models:
        raise SystemExit("未找到可用图像模型配置")

    from backend.app.services import llm_service
    llm_service.ensure_ready()

    items: list[dict] = []
    # 任务序列：先 female_n 条女性人像，再 random_n 条随机；随机提示词随用随生成，避免预生成阻塞出图。
    plan: list[dict] = (
        [{"group": "female"} for _ in range(female_n)]
        + [{"group": "random"} for _ in range(random_n)]
    )
    total = len(plan)
    print(f"[run] 计划生成 {total} 组（female={female_n}, random={random_n}）")

    summary = {"total": total, "succeeded": 0, "failed": 0, "by_category": {}, "by_model": {}}

    for idx, slot in enumerate(plan, 1):
        w, h = _pick(rng, SIZE_POOL)
        model = _pick(rng, models)
        if slot["group"] == "female":
            prompt = build_female_prompt(rng)
        else:
            prompt = gen_random_prompt(llm_service, model)
        category = decide_category(prompt)
        task_def = {
            "group": slot["group"],
            "category": category,
            "model": model,
            "width": w,
            "height": h,
            "prompt": prompt,
        }
        body = {
            "prompt": prompt,
            "model": model,
            "category": category,
            "width": w,
            "height": h,
        }
        rec = dict(task_def)
        try:
            if len(prompt.strip()) < MIN_PROMPT_LEN:
                raise ValueError("LLM 返回空/过短提示词，跳过提交")
            res = http_post("/api/tasks/text-to-image", body)
            task_id = res["task_id"]
            rec["task_id"] = task_id
            print(f"[{idx}/{total}] {task_def['group']} {category} "
                  f"{w}x{h} {model} -> {task_id}", flush=True)
            result = wait_task(task_id)
            rec.update(result)
        except Exception as exc:  # noqa: BLE001
            rec.update({"status": "error", "outputs": [], "error": f"{type(exc).__name__}: {exc}", "elapsed": None})
            print(f"[{idx}/{total}] 提交异常: {rec['error']}", flush=True)

        if rec["status"] == "succeeded":
            summary["succeeded"] += 1
        else:
            summary["failed"] += 1
        summary["by_category"][category] = summary["by_category"].get(category, 0) + 1
        summary["by_model"][model] = summary["by_model"].get(model, 0) + 1
        items.append(rec)

        # 每条落盘，防止中途中断丢失记录
        LOG_FILE.write_text(
            json.dumps({"summary": summary, "items": items}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    print("==== 汇总 ====")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "reset":
        reset_db()
    elif cmd == "run":
        female_n = int(sys.argv[2]) if len(sys.argv) > 2 else 100
        random_n = int(sys.argv[3]) if len(sys.argv) > 3 else 100
        run(female_n, random_n)
    elif cmd == "retry":
        retry_failed()
    else:
        print(__doc__)
