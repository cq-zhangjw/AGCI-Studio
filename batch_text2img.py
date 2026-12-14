"""批量文生图测试：随机模型 / 提示词 / 尺寸，串行走 sd-cli 子进程。

成功产物按 pinned=True 收编进作品库（主页可见），测试清单写入
``outputs/_batch_t2i/results_<mode>.jsonl``（下划线目录不进产物列表）。

两种模式：
    --mode female  固定「年轻漂亮、纤瘦、胸部丰满的成年亚洲女性」主体，
                   发型 / 风格 / 场景 / 姿态 / 服饰 / 光线 / 氛围 / 构图 / 道具全维随机。
    --mode free    无任何限制的随机主题（风景 / 动物 / 静物 / 建筑 / 科幻 / 花卉…）。

用法：
    .venv\\Scripts\\python.exe batch_text2img.py --mode female --count 100
    .venv\\Scripts\\python.exe batch_text2img.py --mode free --count 100
    .venv\\Scripts\\python.exe batch_text2img.py --mode female --resume
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from utils import paths  # noqa: E402
from backend.app.services import qwen_service  # noqa: E402
from backend.app.works_store import get_works_store  # noqa: E402

BATCH_DIR = ROOT / "outputs" / "_batch_t2i"

# 尺寸池（32 对齐，面积均 < 4,000,000 像素）
SIZES = [(768, 1024), (1024, 1024), (1024, 768), (640, 960), (960, 640), (832, 1152)]

QUALITY = "高清细腻，精致细节，画面干净，光影自然，构图完整"

# --------------------------------------------------------------------------- #
# A. 女性主题：固定身份特性，其余维度充分随机
# --------------------------------------------------------------------------- #

FEMALE_BASE = ("一位二十岁出头的成年亚洲女性，年轻漂亮，五官精致清丽，皮肤白皙细腻，"
               "身材纤瘦苗条、腰肢纤细，胸部丰满，曲线玲珑，气质自然大方")

F_HAIR = [
    "乌黑长直发自然垂落", "利落高马尾", "蓬松大波浪卷发", "齐肩短发内扣",
    "清爽丸子头配碎发", "侧编麻花辫", "半扎发系丝带", "空气刘海齐刘海",
    "低盘发点缀珍珠发饰", "微卷锁骨发", "俏皮双马尾", "长发别至耳后",
]

F_STYLE = [
    "写实人像摄影，85mm 镜头浅景深", "日系清新写真", "韩系画报质感",
    "国风工笔重彩", "新古典油画笔触", "唯美水彩插画", "厚涂数字绘画",
    "复古胶片颗粒质感", "赛博朋克霓虹未来感", "高级时尚杂志大片",
    "治愈系动画画风", "蒸汽波复古色调", "北欧扁平插画", "电影剧照质感",
    "柔和 3D 卡通渲染", "浮世绘版画线条",
]

F_SCENE = [
    "清晨带露的花园小径", "黄昏海边木栈道", "雨后霓虹商业街", "冬日雪后公园",
    "高山草甸云海之上", "古镇青石板小巷", "明亮落地窗书房", "紫藤花垂落的庭院",
    "夜晚湖畔篝火旁", "樱花纷飞的坡道", "竹林清溪之畔", "复古咖啡馆靠窗位",
    "城市天台俯瞰夜景", "秋日银杏大道", "玻璃温室花房", "行驶中的列车窗边",
    "海边白色秋千旁", "书店书架之间", "夕阳下的芦苇荡", "现代极简客厅",
]

F_POSE = [
    "侧身回眸望向镜头", "端坐单手托腮", "倚靠栏杆迎风而立", "双手捧着热咖啡",
    "低头翻看手中书本", "抬手轻撩发丝", "撑透明雨伞缓步前行", "赤脚踩在浅滩",
    "怀抱一束鲜花", "侧身整理耳侧头发", "坐在窗台双腿交叠", "沿小路悠然散步",
    "双手背在身后微笑", "回眸伸手邀约", "静坐弹奏吉他", "对着镜子整理衣领",
]

F_OUTFIT = [
    "浅色吊带连衣裙外搭针织开衫", "修身改良旗袍", "白衬衫配高腰半身长裙",
    "垂坠长风衣内搭打底衫", "宽松卫衣配牛仔裤", "丝绒晚礼服长裙",
    "汉服齐腰襦裙", "西装外套配直筒裤", "薄纱仙女裙", "牛仔外套配短裙",
    "针织毛衣配长裙", "亚麻衬衫套装", "小香风外套配半裙", "运动背心配休闲长裤",
    "蕾丝边白裙", "丝巾披肩配连衣裙",
]

F_LIGHT = [
    "黄金时刻暖逆光勾勒轮廓", "窗边柔和漫射自然光", "清冷月光与城市灯火",
    "摇曳烛光暖调", "林间丁达尔光束", "霓虹彩色辉光", "侧光塑造面部体积",
    "柔光盒般均匀人像光", "阴天柔和散射光", "舞台聚光灯",
]

F_MOOD = [
    "清新元气", "浪漫温柔", "清冷疏离", "优雅知性", "神秘慵懒",
    "治愈安静", "活泼明媚", "高级冷艳", "甜美可爱", "沉静文艺",
]

F_COMP = [
    "半身特写", "全身人像", "侧身剪影", "三分法构图", "居中对称",
    "低角度仰拍", "俯视半身", "远景人物小景", "面部近景", "回眸侧影",
]

F_TIME = [
    "春日清晨", "初夏午后", "盛夏黄昏", "秋日午后", "冬日傍晚",
    "夏夜星空下", "雨后初晴", "黄昏落日时分",
]

F_PROP = [
    "手捧一杯咖啡", "怀抱鲜花", "撑一把透明伞", "手持折扇",
    "佩戴耳坠与细项链", "挎一只小包", "翻开的书本", "一台复古相机",
    "头戴编织草帽", "肩搭丝巾",
]


def compose_female(rng: random.Random) -> str:
    parts = [
        FEMALE_BASE,
        rng.choice(F_HAIR),
        rng.choice(F_STYLE),
        rng.choice(F_TIME),
        rng.choice(F_SCENE),
        rng.choice(F_POSE),
        rng.choice(F_OUTFIT),
        rng.choice(F_PROP),
        rng.choice(F_LIGHT),
        rng.choice(F_MOOD),
        rng.choice(F_COMP),
        QUALITY,
    ]
    return "，".join(parts)


# --------------------------------------------------------------------------- #
# B. 无限制随机主题
# --------------------------------------------------------------------------- #

FREE_SUBJECT = [
    "云海翻涌的雪山群峰", "清晨雾气弥漫的梯田", "极光映照下的冰湖",
    "瀑布穿过原始森林", "沙漠落日下的连绵沙丘", "星空银河下的辽阔草原",
    "碧蓝海岸与嶙峋礁石", "秋日层林尽染的山谷", "雪地里一只红狐",
    "林间薄雾中的雄鹿", "海洋中跃出水面的鲸鱼", "花丛间悬停的蜂鸟",
    "一群列队迁徙的大雁", "窗台趴卧的橘猫", "木质餐桌上的法式甜点与咖啡",
    "静物陶瓷花瓶与干花", "一篮新鲜水果与手工面包", "古旧书桌上的墨水瓶与羽毛笔",
    "未来感摩天大楼天际线", "欧式老城广场", "依山而建的山城阶梯",
    "极简混凝土美术馆", "夜晚灯火通明的古镇", "悬浮在空中的未来城市",
    "深海发光水母群落", "太空站舷窗外的行星", "魔法森林中的发光古树",
    "赛博朋克街巷的全息广告", "盘山公路上的复古跑车", "航行在云海之上的蒸汽飞艇",
    "大片盛放的薰衣草田", "枝头盛开的樱花特写", "温室里的热带兰花园",
    "流动的彩色玻璃流体", "几何色块构成的极简海报", "霓虹光影交织的抽象纹理",
]

FREE_STYLE = [
    "写实风光摄影", "古典油画", "透明水彩", "数字插画", "精致 3D 渲染",
    "电影概念艺术", "木刻版画", "低多边形建模", "极简平面设计",
    "赛博朋克风格", "印象派光影", "黑白胶片质感", "长曝光光轨", "微距摄影",
]

FREE_ENV = [
    "薄雾缭绕", "光影层次丰富", "色彩饱和通透", "构图开阔", "细节繁复精致",
    "氛围宁静悠远", "戏剧性对比强烈", "色调统一和谐",
]

FREE_COMP = ["全景大场景", "主体居中", "三分法构图", "特写镜头", "俯视视角", "纵深透视"]


def compose_free(rng: random.Random) -> str:
    parts = [
        rng.choice(FREE_SUBJECT),
        rng.choice(FREE_STYLE),
        rng.choice(FREE_ENV),
        rng.choice(FREE_COMP),
        QUALITY,
    ]
    return "，".join(parts)


def build_prompt(mode: str, rng: random.Random, used: set[str]) -> str:
    compose = compose_female if mode == "female" else compose_free
    for _ in range(20):
        p = compose(rng)
        if p not in used:
            used.add(p)
            return p
    used.add(p)
    return p


def load_done_indexes(path: Path) -> set[int]:
    done: set[int] = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                if rec.get("status") == "succeeded":
                    done.add(int(rec["index"]))
            except Exception:  # noqa: BLE001
                continue
    return done


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["female", "free"], default="female")
    ap.add_argument("--count", type=int, default=100)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--models", type=str, default="", help="逗号分隔模型 ID；留空用全部就位模型")
    ap.add_argument("--resume", action="store_true", help="跳过清单中已成功的条目")
    args = ap.parse_args()

    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    result_file = BATCH_DIR / f"results_{args.mode}.jsonl"
    seed = args.seed or (114514 if args.mode == "female" else 191981)
    rng = random.Random(seed)

    all_models = list(paths.image_model_configs().keys())
    if args.models:
        wanted = {m.strip() for m in args.models.split(",") if m.strip()}
        models = [m for m in all_models if m in wanted]
    else:
        models = all_models
    if not models:
        print("没有可用模型")
        sys.exit(1)

    done = load_done_indexes(result_file) if args.resume else set()
    ws = get_works_store()
    used_prompts: set[str] = set()

    print(f"[batch] mode={args.mode} 模型池: {models}")
    print(f"[batch] 计划生成 {args.count} 张，已成功 {len(done)} 张（resume={args.resume}）")

    result_fh = result_file.open("a", encoding="utf-8")
    succeeded = failed = 0

    for i in range(args.count):
        if i in done:
            continue
        model = rng.choice(models)
        prompt = build_prompt(args.mode, rng, used_prompts)
        w, h = rng.choice(SIZES)
        seed_val = rng.randint(0, 2**32 - 1)
        sampling = paths.image_sampling(model)
        steps = int(sampling["steps"] or 20)
        cfg = sampling["cfg"]

        rec: dict = {
            "index": i,
            "mode": args.mode,
            "model": model,
            "prompt": prompt,
            "width": w,
            "height": h,
            "seed": seed_val,
            "steps": steps,
            "cfg": cfg,
            "status": "pending",
            "images": [],
            "stamp": "",
            "elapsed_seconds": None,
            "error": None,
        }
        t0 = time.perf_counter()
        try:
            util = qwen_service.get_util(model)
            util.log_callback = lambda line: None  # 批量静默，避免刷屏
            res = util.text_to_image(
                prompt=prompt,
                width=w,
                height=h,
                num_inference_steps=steps,
                seed=seed_val,
                cfg_scale=cfg,
            )
            images = [str(p) for p in res["images"]]
            if not images:
                raise RuntimeError("CLI 未产出图片")
            stamp = None
            for p in images:
                for tok in Path(p).parts:
                    if len(tok) == 15 and tok[:8].isdigit() and "_" in tok:
                        stamp = tok
            if not stamp:
                raise RuntimeError("未能解析产物批次号")
            names = [Path(p).name for p in images]
            ws.ingest_batch(
                stamp=stamp,
                images=names,
                prompt=prompt,
                params={"model": model, "seed": seed_val, "steps": steps, "cfg": cfg,
                        "width": w, "height": h, "mode": args.mode},
                type_="text-to-image",
                model=model,
                pinned=True,
                task_id=f"batch_{'a' if args.mode == 'female' else 'b'}_{i}",
            )
            rec.update(status="succeeded", images=names, stamp=stamp,
                       elapsed_seconds=round(time.perf_counter() - t0, 2))
            succeeded += 1
            print(f"[{i+1}/{args.count}] OK {model:22} {w}x{h} {rec['elapsed_seconds']}s -> {stamp}/{names[0]}")
        except Exception as exc:  # noqa: BLE001
            rec.update(status="failed", error=f"{type(exc).__name__}: {exc}",
                       elapsed_seconds=round(time.perf_counter() - t0, 2))
            failed += 1
            print(f"[{i+1}/{args.count}] FAIL {model:22} {type(exc).__name__}: {exc}")
            traceback.print_exc()

        result_fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        result_fh.flush()

    result_fh.close()
    print(f"[batch] 完成 mode={args.mode}：成功 {succeeded}，失败 {failed}，清单 {result_file}")


if __name__ == "__main__":
    main()
