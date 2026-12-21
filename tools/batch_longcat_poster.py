"""LongCat-Image 中文海报批量测试（横版 1920×1080，履历留档 + 主页收录）。

固定参数：
- 模型：longcat-image
- 分类：poster
- 尺寸：1920×1080（横版）
- 步数：28；每组固定 seed 便于复现
- 提示词：20 组互不重复的中文海报主题（国风 / 商业 / 文化 / 科技 / 餐饮 / 音乐 / 节气等），
  自然语言描述，中文标题文字放入引号，写明配色、版式、光线与设计风格。

履历与收录：
- 成功批次收录主页（works pin + gallery pin），日志落盘 batch_longcat_poster_log.json
- 失败不中断，逐条记录，可续跑 / 重试

用法（项目根目录，venv python）：
    .venv/Scripts/python.exe tools/batch_longcat_poster.py run [20]
    .venv/Scripts/python.exe tools/batch_longcat_poster.py retry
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
LOG_FILE = PROJECT_ROOT / "batch_longcat_poster_log.json"

MODEL = "longcat-image"
CATEGORY = "poster"
WIDTH, HEIGHT = 1920, 1080
STEPS = 28
SEED_BASE = 20260101

STAMP_RE = re.compile(r"(\d{8}_\d{6})")

# --------------------------------------------------------------------------- #
# 20 组中文海报主题（标题文字、配色、版式、风格互不重复）
# --------------------------------------------------------------------------- #
PROMPTS: list[dict] = [
    {
        "title": "国潮新春",
        "prompt": "国潮风格新春贺岁海报，红金配色，背景是层叠的写意山水与祥云纹样，画面上方主标题用大号书法字写着“龙腾新春”，下方副标题写着“瑞气盈门 · 阖家安康”，右下角点缀梅花与红灯笼，排版对称庄重，留白得当，高端商业海报设计，写实细腻，高清渲染，横版构图。",
    },
    {
        "title": "城市生活节",
        "prompt": "明亮撞色的城市生活节海报，彩色几何色块拼贴与手绘小图标错落排布，主标题用活泼粗体写着“城市生活节”，副标题写着“市集 · 音乐 · 手作 · 美食”，色彩明快饱和，版式轻松有趣，现代平面设计感，干净背景，高清横版海报。",
    },
    {
        "title": "东方茶文化",
        "prompt": "东方茶文化海报，米白大面积留白，水墨晕染的远山与一枝舒展茶叶，画面左侧竖排书法标题“茶不语”，右下角小字副标题“一叶知秋 · 静品山间”，旁边一只青瓷茶杯，极简雅致，柔光纸张质感，高级杂志排版，高清横版。",
    },
    {
        "title": "AI 新生发布会",
        "prompt": "未来科技产品发布会海报，深蓝近黑背景，青色霓虹光轨与电路纹理从画面两侧汇聚，中央无衬线大字标题“AI 新生”，下方副标题“2026 年度产品发布”，冷光科技感，字体锐利层级分明，现代商务发布会视觉，高清横版。",
    },
    {
        "title": "山间清饮",
        "prompt": "新中式茶饮品牌海报，青绿山水渐变背景，前景原木桌面摆一杯清茶与鲜嫩茶芽，画面右侧竖排书法标题“山间清饮”，左上角小字副标题“明前新茶 · 手工窨制”，柔和侧光，浅景深，东方意境，商业摄影级质感，高清横版海报。",
    },
    {
        "title": "声浪之夜",
        "prompt": "独立音乐现场海报，暗调舞台背景，聚光灯束与红蓝霓虹交错，画面中央动感粗体标题“声浪之夜”，下方副标题“Live House · 周五 21:00”，排版带倾斜动势，夜色氛围，演出海报设计感，高清横版。",
    },
    {
        "title": "节气立秋",
        "prompt": "二十四节气立秋海报，暖金橙色调，飘落的梧桐叶与朦胧远山，画面偏右留白处书法标题“立秋”，下方小字副标题“一叶知秋 · 暑去凉来”，构图疏朗诗意，柔和秋日光线，国风雅致，高清横版节气海报。",
    },
    {
        "title": "共护地球",
        "prompt": "环保公益海报，清新绿调，一双手捧起一株嫩芽与半颗蓝色地球，背景是柔和虚化的绿野与天光，主标题加粗写着“共护地球”，副标题“每一份选择，都在改变未来”，画面温暖通透，公益宣传设计，高清横版。",
    },
    {
        "title": "风尚志封面",
        "prompt": "黑白极简时尚杂志封面，米白纸张质感，左侧超大刊名衬线粗体“风尚志”，右侧纵向导读与期号小字“2026 冬季刊 · 城市与女性”，细线分隔，留白克制，编辑设计感强，高级杂志排版，高清横版封面。",
    },
    {
        "title": "深空回响",
        "prompt": "科幻电影海报，深邃星空星云与一艘航行的飞船掠过画面，冷暖星云对比，中央电影感标题“深空回响”，下方副标题“逃离孤寂 · 奔赴未知”，光影宏大，海报级构图，电影质感，高清横版。",
    },
    {
        "title": "人间烟火封面",
        "prompt": "散文集书籍封面设计，暖纸米色背景，市井烟火气的暖色调插画：小店招牌、蒸笼热气与老街屋檐，封面主标题手写感大字“人间烟火”，下方副标题“写给日常的温柔笔记”，装帧感强，温和治愈，高清横版封面。",
    },
    {
        "title": "向新而行",
        "prompt": "品牌年度战略发布会海报，紫蓝渐变背景与上扬的光带轨迹，现代无衬线大标题“向新而行”，副标题“2026 品牌战略发布会”，商务大气，光线由暗向亮延展，构图进取，高清横版发布会视觉。",
    },
    {
        "title": "墨韵书法展",
        "prompt": "当代书法艺术展海报，宣纸米白底色，黑墨飞白笔触贯穿画面，主标题大字“墨韵”，副标题“当代书法艺术展 · 美术馆一层”，大量留白，展陈设计感，黑白灰层次，东方极简，高清横版展览海报。",
    },
    {
        "title": "浪涌夏天",
        "prompt": "夏日海岛音乐节海报，蓝橙撞色，翻涌的海浪、椰树与沙滩剪影，画面上方活力标题“浪涌夏天”，副标题“沙滩音乐季 · 7 月 18 日”，色彩明亮热烈，版式轻松跳跃，夏日氛围，高清横版海报。",
    },
    {
        "title": "雪道追风",
        "prompt": "冬季滑雪运动海报，冷白与冰蓝色调，雪道上飞驰的滑雪者扬起雪雾，画面强烈速度感，主标题动感粗体“雪道追风”，副标题“极限滑雪 · 冬日雪场”，构图倾斜有张力，冷冽光线，运动海报设计，高清横版。",
    },
    {
        "title": "有间小屋",
        "prompt": "家居生活美学海报，暖木色与午后阳光，温馨客厅一角：布艺沙发、绿植与原木茶几，画面留白处主标题“有间小屋”，副标题“把日子过成喜欢的样子”，柔光暖调，生活方式杂志质感，高清横版。",
    },
    {
        "title": "几何之间",
        "prompt": "当代平面设计展海报，撞色色块（朱红、藏蓝、明黄、米白）与几何线条构成画面，构成主义排版，主标题“几何之间”，副标题“当代平面设计展”，构图理性现代，色块边界清晰，设计感强烈，高清横版。",
    },
    {
        "title": "瞬间永恒",
        "prompt": "纪实摄影艺术展海报，暗调背景，一束侧光打在老式相机与胶片光影上，主标题衬线大字“瞬间永恒”，副标题“纪实摄影作品展 · 影像馆”，明暗对比强烈，暗调高级，展览海报设计，高清横版。",
    },
    {
        "title": "月满中秋",
        "prompt": "中秋节日海报，深蓝夜空一轮圆月高悬，桂树剪影与轻薄云雾，画面中央偏上书法标题“月满中秋”，下方副标题“月圆人团圆 · 千里共婵娟”，古典诗意，暖月光晕，东方节日氛围，高清横版海报。",
    },
    {
        "title": "暖胃夜食",
        "prompt": "深夜食堂餐饮海报，暖黄灯光与升腾热气，街头小食摊与冒着热气的锅碗，市井温情氛围，画面主标题“暖胃夜食”，副标题“深夜食堂 · 陪你到凌晨”，暖色调烟火气，食欲感强，海报排版亲切，高清横版。",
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
