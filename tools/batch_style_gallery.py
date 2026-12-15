"""按作品分类批量文生图（设计感 / 质感 / 美学方向）。

每个分类随机生成 PER_CATEGORY 张；模型、尺寸、提示词均随机组合。
- 模型池：z-image / qwen-image-2.1 / flux-3-klein
- 尺寸池：1024x1024 / 1280x768 / 768x1280 / 1920x1080 / 1080x1920
- 分类词库按 14 个内置分类独立组织；人物分类仅使用合规成年女性、苗条体型、正常衣着。

用法（项目根目录，venv python）：
    .venv/Scripts/python.exe tools/batch_style_gallery.py run [per_category]
    .venv/Scripts/python.exe tools/batch_style_gallery.py retry

成功批次默认收录主页（works pin + gallery pin）；日志落盘 batch_style_log.json，
失败不中断，逐条记录可续跑。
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
LOG_FILE = PROJECT_ROOT / "batch_style_log.json"

MODEL_POOL = ["z-image", "qwen-image-2.1", "flux-3-klein"]
SIZE_POOL = [(1024, 1024), (1280, 768), (768, 1280), (1920, 1080), (1080, 1920)]

STAMP_RE = re.compile(r"(\d{8}_\d{6})")

# 通用美学后缀：构图、光影、材质、配色与画质方向
QUALITY = [
    "构图严谨有设计感，视觉重心明确",
    "光影细腻柔和，明暗层次丰富",
    "材质质感真实，细节清晰",
    "高级配色，色彩和谐克制",
    "唯美氛围，艺术感强",
    "干净通透的画面质感",
    "专业摄影级景深与质感",
    "精致细节，高清渲染",
]

# 各分类词库：主体/场景 + 细节氛围
CATEGORY_POOL: dict[str, dict[str, list[str]]] = {
    "landscape": {
        "subject": [
            "层叠的远山与晨雾笼罩的山谷", "静谧湖泊倒映着雪山与流云", "黄昏海岸的礁石与长浪",
            "辽阔草原上蜿蜒的河流与孤树", "秋日森林铺满金黄落叶", "雨后云雾缭绕的峰林",
            "星空下的高山草甸与流星", "海岸线蜿蜒的白色沙滩", "梯田在晨光中的层叠曲线", "冰川峡谷与碧蓝融水",
        ],
        "detail": [
            "天空有层次丰富的云霞", "远处水汽形成朦胧景深", "光线穿过薄雾形成体积光",
            "湖面如镜反射天光", "植被层次由近及远递进", "冷暖色调自然过渡",
        ],
    },
    "portrait": {
        "subject": [
            "一位成年亚洲女性，身形苗条修长，气质清雅，五官舒展自然",
            "一位成年亚洲女性，身材纤细，神情从容自信",
            "一位成年亚洲女性，体态轻盈，面容温婉",
        ],
        "detail": [
            "柔顺自然的发型，米白色连衣裙或简约衬衫长裤等得体衣着",
            "利落马尾搭配修身西装套装，衣着端庄大方",
            "轻柔针织毛衣搭配半裙，气质恬静",
            "柔和侧光勾勒面部轮廓", "浅景深虚化背景突出人物",
            "神态自然放松，眼神温柔",
        ],
    },
    "animal": {
        "subject": [
            "林间小鹿驻足回望，皮毛纹理清晰", "橘猫蜷缩在窗台暖阳下", "展翅掠过湖面的白色飞鸟",
            "极地海豹伏在浮冰上", "花丛间停驻的蝴蝶，翅膀花纹精致", "草原上奔跑的狐狸",
            "深海中游弋的鲸与光斑", "枝头停歇的彩色鹦鹉", "雪地里的白狐", "溪流边的水鸟低头觅食",
        ],
        "detail": [
            "毛发/羽毛细节纤毫毕现", "眼神清澈有神", "自然环境光影烘托",
            "主体与背景层次分明", "柔和自然光",
        ],
    },
    "architecture": {
        "subject": [
            "现代美术馆的清水混凝土几何立面", "城市黄昏天际线与玻璃幕墙高楼", "山间石拱桥与蜿蜒步道",
            "极简室内空间的白墙、木地板与大窗", "复古教堂的拱顶与彩窗", "海边白色立方体建筑群",
            "工业风砖结构仓库与钢梁", "新中式庭院的白墙灰瓦与月洞门", "桥梁拉索与几何构图", "图书馆中庭的挑高书架",
        ],
        "detail": [
            "线条笔直，结构比例协调", "材质肌理细腻可见", "自然光在墙面投下柔和阴影",
            "空间纵深感强", "冷暖光影对比",
        ],
    },
    "food": {
        "subject": [
            "日式料理摆盘，刺身与饭团错落有致", "法式甜点分层蛋糕与莓果点缀", "晨间餐桌的咖啡、面包与鲜果",
            "暖色火锅沸腾，食材丰富", "意面卷叠搭配香草与奶酪", "茶饮与糕点的雅致组合",
            "水果拼盘的色彩层次", "烘焙面包的酥脆纹理", "中式点心蒸笼特写", "冰淇淋圣代与坚果碎",
        ],
        "detail": [
            "俯拍或 45 度构图，摆盘精致", "食材新鲜有光泽", "柔和侧光突出质感",
            "背景简洁不抢主体", "暖色调食欲感",
        ],
    },
    "sci-fi": {
        "subject": [
            "未来都市摩天楼群与空中轨道", "星际飞船舷窗外的行星与星云", "实验室中的人工智能全息界面",
            "深空探测舱内的仪表与冷光", "外星文明的弧形建筑群落", "赛博机械义体特写",
            "轨道空间站对接场景", "未来城市的高架交通网络", "量子计算装置与蓝色光效", "荒漠中的未来遗迹",
        ],
        "detail": [
            "冷色调为主，点缀霓虹辉光", "金属与玻璃材质反光", "科技细节密集有序",
            "体积光与雾气营造纵深", "冷峻高级的科幻氛围",
        ],
    },
    "fantasy": {
        "subject": [
            "森林深处的精灵与发光藤蔓", "盘旋于山谷之上的巨龙", "云端悬浮的魔法城堡",
            "异世界花丛中的独角兽", "古老图书馆漂浮的魔法符文", "月光下的女巫与坩埚",
            "水晶洞穴中的魔法生物", "漂浮岛屿与瀑布", "神话中的凤凰展翅", "迷雾森林的引路者",
        ],
        "detail": [
            "梦幻柔光与魔法光点", "奇幻色彩层次丰富", "场景充满叙事感",
            "精致奇幻材质", "童话般唯美氛围",
        ],
    },
    "retro": {
        "subject": [
            "老照片质感的复古街景", "民国风照相馆的人物布景", "泛黄胶卷色调的咖啡馆",
            "复古留声机与旧木桌静物", "80 年代风格的老式汽车", "黑白纪实风格的巷弄",
            "复古海报与老式收音机", "旧胶片颗粒感的海边黄昏", "老式打字机与信纸", "怀旧舞厅的暖黄灯光",
        ],
        "detail": [
            "怀旧配色，低饱和暖调", "轻微胶片颗粒与褪色感", "年代感道具细节",
            "柔和复古光线", "沉静怀旧氛围",
        ],
    },
    "minimal": {
        "subject": [
            "大面积留白中的单一几何形体", "极简桌面静物与一枝花", "纯色墙面投下的一道光影",
            "单色静物排列成有序节奏", "空旷空间中的一把椅子", "极简抽象色块构成",
            "白纸上的一根线条与小圆点", "浅灰背景中的陶瓷器皿", "简约台阶与斜射阳光", "干净构图的水波纹理",
        ],
        "detail": [
            "元素精炼，大量留白", "构图克制平衡", "低干扰干净画面",
            "柔和均匀光线", "中性高级配色",
        ],
    },
    "cyberpunk": {
        "subject": [
            "雨夜霓虹映照的未来市井街巷", "义体改造者站在招牌灯下", "高科技低生活的潮湿夜市",
            "霓虹灯牌倒影在积水路面", "拥挤的未来都市楼房与线缆", "全息广告投射在旧建筑立面",
            "雨夜地铁通道的光带", "赛博风格的街头摊贩", "高层贫民窟的彩色灯带", "夜色中的机械义肢特写",
        ],
        "detail": [
            "紫青粉霓虹撞色", "雨夜潮湿反光", "密集招牌与线缆细节",
            "雾气与体积光", "阴暗底层与高亮霓虹对比",
        ],
    },
    "design": {
        "subject": [
            "品牌海报版式，标题与图形构成", "杂志封面的网格排版与留白", "宣传物料的几何图形组合",
            "包装设计的简洁标签与材质", "平面构成中的点线面节奏", "徽章与图形标志设计",
            "Banner 视觉的分层图形", "字体排印与色块构成", "插画风格的品牌主视觉", "极简图形与渐变背景",
        ],
        "detail": [
            "版式规整，层级清晰", "图形元素有序排布", "现代配色协调",
            "留白与视觉重心平衡", "平面设计完成度高",
        ],
    },
    "work": {
        "subject": [
            "现代办公空间里专注工作的职场人物", "会议桌旁讨论项目的团队", "工位上的电脑、笔记与咖啡",
            "商务人士在落地窗前沟通", "设计师在画板前调整方案", "明亮开放的联合办公区",
            "手写记录与笔记本电脑的桌面特写", "团队协作的白板讨论场景", "安静的书房伏案工作", "商务洽谈的握手场景",
        ],
        "detail": [
            "自然光充足，空间整洁", "人物姿态专业自然", "职场氛围从容",
            "桌面道具细节真实", "中性专业配色",
        ],
    },
    "3d": {
        "subject": [
            "圆润卡通风格的 3D 角色造型", "立体材质的几何体堆叠场景", "三维渲染的可爱小动物摆件",
            "哑光黏土质感的立体物件", "3D 气泡与透明玻璃质感", "立体字母与造型组合",
            "卡通化的 3D 家具小场景", "软胶质感的圆润雕塑", "3D 材质的甜品模型", "等距视角的立体小场景",
        ],
        "detail": [
            "三维体积感与柔光照明", "材质细腻有厚度", "柔和阴影与高光",
            "干净背景突出主体", "明快可爱的配色",
        ],
    },
    "anime": {
        "subject": [
            "日系动画风格的少女立于樱花树下", "漫画插画里的城市黄昏街道", "二次元角色在海边眺望落日",
            "动画场景中的林间小道光斑", "动漫风格的星空与城镇", "赛璐璐画风的角色特写",
            "插画感的雨天电车窗外", "二次元角色与咖啡馆场景", "动画风的雪山小镇", "手绘漫画质感的奇幻场景",
        ],
        "detail": [
            "清晰线稿与平涂上色", "动画感光影与氛围", "柔和赛璐璐配色",
            "场景通透有层次", "二次元美术表现",
        ],
    },
}


def _pick(rng: random.Random, seq: list[str]) -> str:
    return seq[rng.randrange(len(seq))]


def build_prompt(rng: random.Random, category: str) -> str:
    pool = CATEGORY_POOL[category]
    parts = [
        _pick(rng, pool["subject"]),
        _pick(rng, pool["detail"]),
        _pick(rng, pool["detail"]),
        _pick(rng, QUALITY),
        _pick(rng, QUALITY),
    ]
    return "，".join(parts) + "，高质量，唯美，美学设计"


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
        cat = rec.get("category", "?")
        summary["by_category"][cat] = summary["by_category"].get(cat, 0) + 1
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


def run(per_category: int = 20, seed: int = 20261215) -> None:
    rng = random.Random(seed)
    items = load_items()
    succeeded_by_cat: dict[str, int] = {}
    for r in items:
        if r.get("status") == "succeeded":
            succeeded_by_cat[r["category"]] = succeeded_by_cat.get(r["category"], 0) + 1

    plan: list[str] = []
    for cat in CATEGORY_POOL:
        missing = max(0, per_category - succeeded_by_cat.get(cat, 0))
        plan.extend([cat] * missing)

    total = len(plan)
    print(f"[run] 每类目标 {per_category} 张，待补 {total} 张", flush=True)

    for idx, category in enumerate(plan, 1):
        w, h = _pick(rng, SIZE_POOL)
        model = _pick(rng, MODEL_POOL)
        prompt = build_prompt(rng, category)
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
    items = load_items()
    if not items:
        raise SystemExit("未找到运行日志，无法定位失败条目")
    targets = [i for i, r in enumerate(items) if r.get("status") != "succeeded"]
    if not targets:
        print("[retry] 无失败条目需要重跑")
        return
    rng = random.Random(20261216)
    print(f"[retry] 待重跑 {len(targets)} 条", flush=True)
    for n, idx in enumerate(targets, 1):
        rec = items[idx]
        category = rec["category"]
        w, h = rec["width"], rec["height"]
        model = rec["model"]
        prompt = build_prompt(rng, category)
        body = {"prompt": prompt, "model": model, "category": category, "width": w, "height": h}
        print(f"[retry {n}/{len(targets)}] #{idx + 1} {category} {w}x{h} {model}", flush=True)
        try:
            res = http_post("/api/tasks/text-to-image", body)
            rec["task_id"] = res["task_id"]
            result = wait_task(res["task_id"])
            rec.update(result)
            if result["status"] == "succeeded":
                rec["pinned"] = pin_outputs(result["outputs"])
        except Exception as exc:  # noqa: BLE001
            rec.update({"status": "error", "outputs": [], "error": f"{type(exc).__name__}: {exc}", "elapsed": None})
            print(f"  失败: {rec['error']}", flush=True)
        save_log(items)

    print("==== 汇总 ====")
    print(json.dumps(rebuild_summary(items), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        per = int(sys.argv[2]) if len(sys.argv) > 2 else 20
        run(per)
    elif cmd == "retry":
        retry_failed()
    else:
        raise SystemExit(f"未知命令: {cmd}")
