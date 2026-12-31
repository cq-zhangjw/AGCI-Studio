"""批量职业女性写真测试：单模型、横/竖随机、串行，成功即 pin 进主页。

- 主体：二十多岁成年亚洲女性，偏瘦修长、自然曲线，真实肤质不磨皮。
- 维度：职业 / 写真风格 / 姿态 / 发型 / 穿搭 / 光线 / 氛围 / 构图全维随机；场景与职业绑定。
- 风格基调：纪实胶片、环境生活感、光影层次，避免磨皮塑料感与干净棚拍感。
- 尺寸：1920×1080 与 1080×1920 等概率随机。
- 产物清单：``outputs/_batch_t2i/results_portrait_v2.jsonl``（下划线目录不进产物列表）。
- 成功批次由 ``works_store.ingest_batch(pinned=True)`` 收编，主页可见。

用法：
    # 先出 1 张样例验证链路
    .venv\\Scripts\\python.exe batch_portrait.py --sample 1 --model z-image-turbo

    # 跑满 200 张
    .venv\\Scripts\\python.exe batch_portrait.py --count 200 --model z-image-turbo

    # 断点续跑（跳过清单中已成功的条目）
    .venv\\Scripts\\python.exe batch_portrait.py --count 200 --resume --model z-image-turbo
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
RESULT_FILE = BATCH_DIR / "results_portrait_v2.jsonl"

# 横/竖两档（面积均 < 4,000,000 像素）
SIZES = [(1920, 1080), (1080, 1920)]

# 主体固定片段：真实肤质、不磨皮；保留偏瘦修长与自然曲线，去掉白皙细腻/精致无瑕
BODY = ("二十多岁的成年亚洲女性，五官自然舒展，身形偏瘦修长、体态匀称，曲线自然，"
        "真实皮肤质感，面部可见细微毛孔与自然纹理，带少量皮肤小瑕疵，不磨皮不美颜，"
        "衣着得体端庄，气质松弛自然")

# 纪实环境 + 生活痕迹 + 胶片颗粒；去掉“画面干净/精致细节/高质量写真”等精修导向词
QUALITY = ("真实纪实摄影，环境带自然生活痕迹，轻微胶片颗粒，景深自然，光影有明暗层次，"
           "抓拍感，未经过度修饰")

NEGATIVE = (
    "low quality, blurry, watermark, text, logo, extra fingers, deformed hands, "
    "bad anatomy, oversaturated, jpeg artifacts, distorted face, bad proportions, "
    "plastic skin, over-smoothed, airbrushed, wax figure, doll face, 3d render, cgi, "
    "glossy skin, heavy retouching, perfect symmetry, uncanny, seamless studio backdrop, "
    "low neckline, deep V, revealing clothes, see-through, exposed midriff, bikini, lingerie, cleavage"
)

# 职业 + 对应穿搭 + 绑定场景（场景与身份一致，避免职业与场景串味）
JOBS = [
    ("都市职场白领", "剪裁利落的西装套装，内搭白衬衫，低跟皮鞋", "落地窗前的办公室"),
    ("新闻记者", "干练风衣，手持采访本与录音笔", "城市街头采访点"),
    ("小学教师", "针织开衫搭配及膝半裙，温婉亲切", "明亮教室"),
    ("外科女医生", "白大褂内搭刷手服，颈挂听诊器", "医院走廊"),
    ("咖啡师", "黑色围裙配白衬衫，正在做手冲咖啡", "咖啡馆吧台"),
    ("花艺师", "棉麻长裙，怀抱花束", "花店深处"),
    ("书店店员", "文艺衬衫搭配长裙", "书店书架之间"),
    ("画廊策展人", "极简黑色西装，驻足观画", "画廊白墙前"),
    ("舞蹈演员", "贴身练功服，立于把杆旁", "练功房落地镜前"),
    ("瑜伽教练", "紧身运动套装", "瑜伽馆木质地板"),
    ("时装模特", "高级定制礼服", "纯色影棚背景"),
    ("摄影师", "背心配牛仔，手持胶片相机", "户外街景"),
    ("插画师", "宽松毛衣，坐在画板前", "画室画板前"),
    ("建筑设计师", "衬衫配西裤，面前是图纸与建筑模型", "图纸与模型工作台"),
    ("钢琴教师", "丝质衬衫", "琴房钢琴旁"),
    ("民宿主理人", "亚麻衬衫套装", "民宿庭院"),
    ("甜品师", "白色厨师服，吧台前裱花", "吧台裱花台"),
    ("珠宝设计师", "佩戴精致首饰，俯看工作台", "珠宝工作台"),
    ("茶艺师", "素雅茶服，面前摆放茶具", "茶室茶桌前"),
    ("空乘人员", "制服丝巾", "机场登机口"),
    ("旅行博主", "户外冲锋衣", "山景观景台"),
    ("餐厅主厨", "双排扣厨师服", "后厨"),
    ("买手店导购", "时尚套装，站在衣架旁", "买手店衣架旁"),
    ("芭蕾舞者", "纱质舞裙", "练功房把杆旁"),
    ("网球运动员", "运动短裙", "网球场边"),
    ("女科学家", "白大褂，实验室工作台前", "实验室工作台"),
    ("程序员", "卫衣配牛仔裤", "笔记本工位前"),
    ("香氛调香师", "长裙，桌面排列香氛瓶", "香氛工作台"),
    ("陶艺师", "围裙，坐在陶轮前", "陶轮工作台前"),
    ("民谣歌手", "针织毛衣，怀抱吉他", "露天小舞台"),
]

STYLES = [
    "日系胶片写真", "港风复古人像", "文艺复古胶片", "电影感剧照",
    "户外自然光写真", "自然主义晨雾", "宝丽来快照", "街头纪实抓拍",
    "新中式写意", "黑白高对比人像", "都市夜景霓虹", "韩系生活化画报",
]

POSES = [
    "侧身回眸看向镜头", "自然站立双手放松", "低头整理手边物件", "缓步走入场景",
    "倚靠栏杆侧身", "抬手整理耳侧发丝", "低头翻看手中物件", "站在把杆旁舒展手臂",
]

HAIR = [
    "乌黑长直发自然垂落", "利落高马尾", "蓬松大波浪卷发", "锁骨发微卷",
    "齐肩短发内扣", "清爽丸子头配碎发", "侧编麻花辫", "低盘发点缀发饰",
    "半扎发系丝带", "空气刘海齐肩发",
]

LIGHT = [
    "黄金时刻暖逆光勾勒轮廓", "单侧伦勃朗硬光", "林间丁达尔光束",
    "窗边侧光在墙面留下自然阴影", "夜景霓虹混合光", "烛光暖调",
    "阴天柔和散射光", "窗边柔和漫射自然光",
]

MOOD = [
    "自然松弛", "文艺安静", "清冷疏离", "温柔知性",
    "温柔亲切", "优雅干练",
]

COMP = [
    "全身人像", "环境人物小景", "三分法构图", "侧身回眸",
    "半身特写", "低角度仰拍",
]

TEMPLATES = [
    "{style}：{body}，{job}，{outfit}，{pose}，{scene}，{hair}，{light}，{mood}，{comp}，{quality}",
    "电影感画面：{body}，{job}，身着{outfit}，{pose}，{scene}，{light}，{mood}，{comp}，{quality}",
    "纪实人像：{body}，{job}，{outfit}，{pose}，{scene}，{hair}，{light}，{mood}，纪实抓拍构图，{quality}",
    "东方氛围写真：{body}，{job}，{outfit}，{pose}，{scene}，{light}，{mood}，{comp}，{quality}",
    "{style}：一位{job}，{body}，{outfit}，{pose}，{scene}，{hair}，{light}，{comp}，{quality}",
    "生活纪实：{body}，{job}，{outfit}，{pose}，{scene}，{light}，{mood}，{comp}，{quality}",
]


def compose_prompt(rng: random.Random, used: set[str]) -> str:
    for _ in range(30):
        job, outfit, scene = JOBS[rng.randrange(len(JOBS))]
        tpl = TEMPLATES[rng.randrange(len(TEMPLATES))]
        prompt = tpl.format(
            style=STYLES[rng.randrange(len(STYLES))],
            body=BODY, job=job, outfit=outfit, scene=scene,
            pose=POSES[rng.randrange(len(POSES))],
            hair=HAIR[rng.randrange(len(HAIR))],
            light=LIGHT[rng.randrange(len(LIGHT))],
            mood=MOOD[rng.randrange(len(MOOD))],
            comp=COMP[rng.randrange(len(COMP))],
            quality=QUALITY,
        )
        if prompt not in used:
            used.add(prompt)
            return prompt
    used.add(prompt)
    return prompt


def load_done_indexes() -> set[int]:
    done: set[int] = set()
    if RESULT_FILE.exists():
        for line in RESULT_FILE.read_text(encoding="utf-8").splitlines():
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
    ap.add_argument("--count", type=int, default=200)
    ap.add_argument("--sample", type=int, default=0, help="只出前 N 张样例（调试用）")
    ap.add_argument("--model", type=str, default="z-image", help="模型 ID；本地 z-image 标准版 / z-image-turbo")
    ap.add_argument("--seed", type=int, default=20261228)
    ap.add_argument("--resume", action="store_true", help="跳过清单中已成功的条目")
    args = ap.parse_args()

    models = list(paths.image_model_configs().keys())
    if args.model not in models:
        print(f"模型 {args.model} 不在配置内；可用：{models}")
        sys.exit(1)

    BATCH_DIR.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)
    done = load_done_indexes() if args.resume else set()
    ws = get_works_store()
    used_prompts: set[str] = set()

    target = args.sample or args.count
    sampling = paths.image_sampling(args.model)
    steps = int(sampling["steps"] or 20)
    cfg = sampling["cfg"]

    print(f"[batch] 模型={args.model} 步数={steps} cfg={cfg} 计划 {target} 张，已成功 {len(done)}（resume={args.resume}）")

    fh = RESULT_FILE.open("a", encoding="utf-8")
    succeeded = failed = 0

    for i in range(target):
        if i in done:
            continue
        prompt = compose_prompt(rng, used_prompts)
        w, h = rng.choice(SIZES)
        seed_val = rng.randint(0, 2**32 - 1)

        rec: dict = {
            "index": i,
            "model": args.model,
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
            util = qwen_service.get_util(args.model)
            util.log_callback = lambda line: None  # 批量静默，避免刷屏
            res = util.text_to_image(
                prompt=prompt,
                width=w,
                height=h,
                num_inference_steps=steps,
                seed=seed_val,
                negative_prompt=NEGATIVE,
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
                params={"model": args.model, "seed": seed_val, "steps": steps,
                        "cfg": cfg, "width": w, "height": h, "batch": "portrait"},
                type_="text-to-image",
                model=args.model,
                pinned=True,
                task_id=f"batch_portrait_{i}",
            )
            rec.update(status="succeeded", images=names, stamp=stamp,
                       elapsed_seconds=round(time.perf_counter() - t0, 2))
            succeeded += 1
            print(f"[{i+1}/{target}] OK {args.model} {w}x{h} {rec['elapsed_seconds']}s -> {stamp}/{names[0]}", flush=True)
        except Exception as exc:  # noqa: BLE001
            rec.update(status="failed", error=f"{type(exc).__name__}: {exc}",
                       elapsed_seconds=round(time.perf_counter() - t0, 2))
            failed += 1
            print(f"[{i+1}/{target}] FAIL {args.model} {type(exc).__name__}: {exc}", flush=True)
            traceback.print_exc()

        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        fh.flush()

    fh.close()
    print(f"[batch] 完成：成功 {succeeded}，失败 {failed}，清单 {RESULT_FILE}")


if __name__ == "__main__":
    main()
