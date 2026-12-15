"""提示词优化 LLM 封装：llama.cpp GGUF 子进程推理（用户封装 guff_util）。

供后端 llm_service 调用。底层为 ninfer.exe + Bonsai-2-27B-Abliterated .ninfer（utils/guff_util.py），
每次推理为独立子进程：不驻留显存、与图像模型天然共存（无需卸载策略）。
用法：
    opt = PromptOptimizer()
    out = opt.optimize("夏日冰饮节海报", target_model="auto")
"""

from __future__ import annotations

import json
import random
import time
import re
from pathlib import Path
from typing import Optional, Union

from utils import guff_util  # 用户封装：llama-cli 子进程 GGUF 推理（同包）
from utils import paths
from utils import prompt_adapter

# target_model -> 模板偏好描述（决定优化输出风格）
TARGET_PREFS = {
    "auto": "中文主体描述 + 英文风格关键词，海报场景强调版式与可读文字",
    "qwen-image-2.1": "中英混合，海报场景强调版式、构图与可读文字（该模型文字渲染强）",
}

SYSTEM_TEMPLATE = """你是专业的 AI 图像生成提示词优化器。请将用户描述直接扩写为可用于扩散模型的详细提示词并输出结果：严格保留用户核心意图与主体，补充主体外观动作、场景环境、光线氛围、构图布局、艺术风格、色彩基调、镜头语言、质感纹理等细节，输出 120-220 词的一段连贯文字，不加任何前缀。目标模型偏好：{pref}"""


SKELETON_SYSTEM_TEMPLATE = """你是一个文生图提示词规划师。根据用户意图和随机注入的构图/光线/氛围，输出一个 JSON 对象，字段如下：
{
  "subject": "主体，具体明确",
  "subject_details": "外观细节（服饰、材质、颜色、表情等）",
  "action": "主体在做什么（可选，无则空字符串）",
  "setting": "场景/背景",
  "style": "艺术风格（选一种主风格，可加 1-2 个修饰）",
  "text_to_render": "画面中需要渲染的文字内容（没有则空字符串）",
  "text_placement": "文字位置和字体风格描述（没有则空字符串）",
  "negative": "不想要的元素（仅当模型支持负向词时有意义，否则留空）"
}
只输出 JSON，不要解释，不要 markdown 代码块。"""

# 随机起点意象池：兜底骨架与发散锚点使用
_RANDOM_SUBJECTS = [
    "旅行的少女", "机械兽", "发光水母", "旧式飞艇", "孤独的灯塔", "千年古树",
    "拾荒机器人", "守望的猫", "纸飞机", "行吟诗人", "奔跑的猎犬", "悬浮的书斋",
]
_RANDOM_SCENES = [
    "晨雾缭绕的山谷", "黄昏剪影的海岸", "午夜霓虹的街巷", "雨后的街角",
    "雪境独行的荒原", "花田之间", "山巅之上", "海底漫步的浅滩",
    "云层之上的浮空岛", "夜集灯火的古镇", "沙漠绿洲", "森林秘境",
]
_RANDOM_LIGHTS = [
    "黄金时刻暖光", "霓虹辉光", "月光倾泻", "烛光摇曳", "逆光轮廓", "丁达尔光束", "冷调天光",
]
_RANDOM_COMPOSITIONS = [
    "中景，平视", "近景特写，浅景深", "低角度仰拍", "俯视视角",
    "三分法构图，主体偏左", "框架构图，前景遮挡", "广角，环境占比大",
]
_RANDOM_MOODS = ["静谧", "戏剧性", "怀旧", "明亮轻快", "神秘", "孤独感"]


def _random_seed_idea() -> str:
    """组合一个随机起点意象，作为兜底骨架的主体素材。"""
    return f"{random.choice(_RANDOM_SUBJECTS)}，身处{random.choice(_RANDOM_SCENES)}，{random.choice(_RANDOM_LIGHTS)}"


def _random_injected() -> dict:
    """随机注入构图 / 光线 / 氛围，扩大骨架生成的多样性。"""
    return {
        "composition": random.choice(_RANDOM_COMPOSITIONS),
        "lighting": random.choice(_RANDOM_LIGHTS),
        "mood": random.choice(_RANDOM_MOODS),
    }


def _fallback_skeleton(style: str, seed_idea: str) -> dict:
    """骨架解析失败时的兜底语义骨架，避免随机流程中断。"""
    return {
        "subject": seed_idea,
        "subject_details": "",
        "action": "",
        "setting": "",
        "style": style or "写实摄影",
        "text_to_render": "",
        "text_placement": "",
        "negative": "",
    }


_PUNCT_RE = re.compile(r"[\s，。、；：？！“”\"'（）()\[\]【】.,;:!?\-—_/\\]+")


def _normalize_text(text: str) -> str:
    """去除空白与标点，用于复述比对。"""
    return _PUNCT_RE.sub("", text or "")


def _is_repeat(original: str, optimized: str) -> bool:
    """判定优化结果是否基本复述原文：原文被完整包含，或扩写长度明显不足。"""
    a = _normalize_text(original)
    b = _normalize_text(optimized)
    if not a or not b:
        return False
    if a in b and len(b) < len(a) * 1.3:
        return True
    return len(b) < len(a) * 1.15


# 中文画面描述 → 英文视频/图像提示词翻译模板
TRANSLATE_SYSTEM_TEMPLATE = (
    "你是专业的英文视频提示词撰写助手。任务：把用户给出的中文画面描述，翻译成自然、准确的英文提示词，"
    "用于视频生成模型；保留主体、动作、场景、光线、氛围与构图细节。\n"
    "严格要求：只输出英文译文；禁止输出任何中文；禁止复述、引用或解释原句；不要加引号、前缀或 markdown。"
)

# 布局 JSON（高密度文字海报）模板：输出给 MOSS-Image 的布局提示词
LAYOUT_SYSTEM_TEMPLATE = """你是专业的 AI 海报布局规划器。用户给出海报需求，你输出 MOSS-Image 模型可读的「布局 JSON 提示词」，精确控制每个文字/元素的位置。
规则：
1) 输出必须是合法的 JSON 对象，不要 markdown 代码块、不要任何额外文字。
2) 结构：{"summary": {"caption": "整体场景/风格一句话"}, "items": [{"label": "text", "caption": "该框视觉样式", "text": "框内渲染的文字", "bbox": [x1, y1, x2, y2]}]}
3) label 取值："text"（渲染文字的框，text 必填）或 "element"（纯元素/装饰框，如图标、箭头、分隔线）。
4) 坐标：中心归一化像素坐标，画布 896×1216 → x 范围 [-448, 448]、y 范围 [-608, 608]（画布中心为原点，左上为负）；bbox=[x1,y1,x2,y2] 为左上角/右下角，必须 x1<x2、y1<y2。
5) 布局规范：大标题用横贯顶部的宽框；多个模块用不重叠的矩形卡片框（可左右两列或网格排布）；文字过长用 \n 手动拆行；可加底部三栏/侧栏。
6) 必须完整覆盖用户描述中的标题、全部模块/要点；caption 描述框内样式（颜色、加粗、字号、圆角等），元素框 caption 描述其外观。
7) 框不得相互重叠、不得超出画布边界；留出合理间距。"""


def _extract_layout_json(raw: str) -> str:
    """从 LLM 输出中容错提取布局 JSON，并做基本结构校验。

    LLM 常先复述规则再输出 JSON（实测），且长布局可能在 token 上限处截断。
    容错策略：遍历每个 '{' 候选位置，用 raw_decode 解析首个合法 JSON
    （允许尾部有额外文本），命中含 items 的对象即返回。
    """
    import json

    dec = json.JSONDecoder()
    candidates = []
    start = 0
    while True:
        s = raw.find("{", start)
        if s == -1:
            break
        candidates.append(s)
        start = s + 1
    data = None
    for s in reversed(candidates):  # 优先取最后（规则复述通常在 JSON 之前）
        try:
            d, _ = dec.raw_decode(raw[s:])
        except json.JSONDecodeError:
            continue
        if isinstance(d, dict) and "items" in d and isinstance(d["items"], list):
            data = d
            break
    if data is None:
        raise ValueError(f"LLM 未输出合法布局 JSON：{raw[:150]!r}")
    for it in data["items"]:
        if not isinstance(it, dict) or "label" not in it or "bbox" not in it:
            raise ValueError("布局 item 必须含 label 与 bbox")
        if it["label"] == "text" and not it.get("text"):
            raise ValueError("text 类 item 必须含 text 内容")
    # bbox 归一化：LLM 常输出颠倒/越界坐标，自动修复到 896×1216 画布
    # （x∈[-448,448]，y∈[-608,608]），仅保留无面积的退化框报错
    for it in data["items"]:
        x1, y1, x2, y2 = it["bbox"]
        if x1 > x2:
            x1, x2 = x2, x1
        if y1 > y2:
            y1, y2 = y2, y1
        x1 = max(-448, min(448, x1))
        x2 = max(-448, min(448, x2))
        y1 = max(-608, min(608, y1))
        y2 = max(-608, min(608, y2))
        if not (x1 < x2 and y1 < y2):
            raise ValueError(f"bbox 修复后仍无面积：{it['bbox']}")
        it["bbox"] = [x1, y1, x2, y2]
    return json.dumps(data, ensure_ascii=False)


class PromptOptimizer:
    """提示词优化器：llama.cpp GGUF 子进程推理（guff_util）。

    - 子进程模式：构造即就绪（loaded=True）、unload() 为空操作、不驻留显存；
    - 与图像模型天然共存：llm_service.should_unload_for 应返回 False（见 llm_service）。
    """

    def __init__(
        self,
        model_path: Union[str, Path, None] = None,
        device: str = "cuda",
        max_new_tokens: int = 512,
        temperature: float = 0.7,
    ) -> None:
        # model_path 由 guff_util 内部固定路径决定；保留参数以兼容旧调用
        self.model_path = str(model_path) if model_path else "ninfer.exe (guff_util)"
        self.device = device
        self.max_new_tokens = max_new_tokens
        self.temperature = temperature
        self._load_time_seconds: Optional[float] = None
        self._ready = True

    # ------------------------------------------------------------------ #
    def _complete(
        self,
        system: str,
        user: str,
        max_new_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
    ) -> str:
        """llama.cpp 子进程推理：纯文本任务指令格式（实测指令跟随最佳）。"""
        prompt_text = (
            f"{system}\n"
            f"用户输入：{user}\n"
            f"请直接输出结果，不要复述或引用任何规则。"
        )
        t0 = time.perf_counter()
        result = guff_util.run_llama_cpp(
            max_token=max_new_tokens or self.max_new_tokens,
            prompt=prompt_text,
            reasoning=False,
            temperature=temperature if temperature is not None else self.temperature,
        )
        self._load_time_seconds = max(self._load_time_seconds or 0, time.perf_counter() - t0)
        return result.strip()

    # ------------------------------------------------------------------ #
    def _load(self):
        """兼容旧调用：子进程模式无需预加载。"""
        if self._ready:
            return None
        self._ready = True
        return None

    def unload(self) -> None:
        """子进程模式：无驻留显存，空操作。"""
        self._ready = False

    @property
    def loaded(self) -> bool:
        return self._ready

    @property
    def load_time_seconds(self) -> Optional[float]:
        return self._load_time_seconds

    # ------------------------------------------------------------------ #
    def optimize(
        self,
        prompt: str,
        target_model: str = "auto",
        max_new_tokens: Optional[int] = None,
        temperature: Optional[float] = None,
        layout: bool = False,
    ) -> dict:
        """优化提示词。

        layout=True 时返回「布局 JSON 提示词」（MOSS 高密度文字海报用）：
        返回 {"optimized": str(json), "elapsed_seconds": float, "layout": True}
        """
        if layout:
            system = LAYOUT_SYSTEM_TEMPLATE
            max_new_tokens = max_new_tokens or 4096
            temperature = temperature if temperature is not None else 0.5
        else:
            # 按模型族加载 docs/prompts 专属指南；文档全缺失时回退通用模板
            system = paths.load_prompt_doc(target_model) or SYSTEM_TEMPLATE.format(
                pref=TARGET_PREFS["auto"]
            )

        t0 = time.perf_counter()
        result = self._complete(system, prompt, max_new_tokens, temperature)
        if not layout and _is_repeat(prompt, result):
            # 模型偶发复述原文：提高温度重试一次，增加发散
            result = self._complete(system, prompt, max_new_tokens, 0.9)
        elapsed = time.perf_counter() - t0
        if layout:
            try:
                result = _extract_layout_json(result)
            except ValueError:
                # 首轮失败（截断/规则复述污染）：降温度重试一次，仍失败才抛错
                result = self._complete(system, prompt, max_new_tokens, 0.2)
                result = _extract_layout_json(result)
                elapsed = time.perf_counter() - t0
            return {"optimized": result, "elapsed_seconds": round(elapsed, 2), "layout": True}
        return {"optimized": result, "elapsed_seconds": round(elapsed, 2)}

    @staticmethod
    def gpu_memory_info() -> str:
        """ninfer 子进程显存：进程运行期间占显存，结束后释放；返回进程名说明。"""
        return "ninfer.exe (subprocess, transient VRAM)"

    # ------------------------------------------------------------------ #
    def random_generate(
        self,
        category: str = "landscape",
        style: str = "",
        with_text: bool = False,
        target_model: str = "qwen-image-2.1",
        temperature: Optional[float] = 0.9,
        max_new_tokens: Optional[int] = None,
    ) -> dict:
        """AI 随机生成一条适配目标模型的文生图提示词（面向每日一图）。

        流程：LLM 出 JSON 语义骨架 → 按模型族适配 → 校验后处理。
        返回 ``{"prompt", "negative_prompt", "warnings", "elapsed_seconds"}``。
        """
        injected = _random_injected()
        seed_idea = _random_seed_idea()
        text_rule = (
            "画面需要包含清晰可读的文字（标题或标语）" if with_text else "画面不要包含任何文字"
        )
        user = (
            f"用户意图：分类 {category}，风格倾向 {style or '不限'}；随机起点意象：{seed_idea}。\n"
            f"随机注入的构图偏好：{injected['composition']}\n"
            f"随机注入的光线偏好：{injected['lighting']}\n"
            f"随机注入的氛围偏好：{injected['mood']}\n"
            f"约束：{text_rule}。请生成语义骨架。"
        )

        t0 = time.perf_counter()
        raw = self._complete(SKELETON_SYSTEM_TEMPLATE, user, max_new_tokens, temperature)
        try:
            skeleton = prompt_adapter.parse_json_safe(raw)
            if not isinstance(skeleton, dict):
                raise ValueError("骨架不是 JSON 对象")
        except (ValueError, json.JSONDecodeError):
            skeleton = _fallback_skeleton(style, seed_idea)

        adapted = prompt_adapter.build_prompt(skeleton, target_model, injected)
        elapsed = time.perf_counter() - t0
        return {
            "prompt": adapted["prompt"],
            "negative_prompt": adapted.get("negative_prompt"),
            "warnings": adapted.get("warnings", []),
            "elapsed_seconds": round(elapsed, 2),
        }

    # ------------------------------------------------------------------ #
    def translate_to_en(
        self,
        text: str,
        max_new_tokens: Optional[int] = None,
        temperature: Optional[float] = 0.3,
    ) -> dict:
        """把中文画面描述翻译成英文视频/图像提示词。

        返回 {"translated": str, "elapsed_seconds": float}。
        """
        t0 = time.perf_counter()
        raw = self._complete(TRANSLATE_SYSTEM_TEMPLATE, text, max_new_tokens, temperature)
        # 剥离复述/含中文的行，仅保留英文译文；若全部为中文则回退原文
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        en_lines = [ln for ln in lines if not re.search(r"[\u4e00-\u9fff]", ln)]
        translated = " ".join(en_lines).strip() or raw.strip()
        elapsed = time.perf_counter() - t0
        return {"translated": translated, "elapsed_seconds": round(elapsed, 2)}
