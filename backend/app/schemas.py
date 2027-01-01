"""Pydantic 请求/响应模型。"""

from typing import List, Optional

from pydantic import BaseModel, Field


class TextToImageRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=12000)  # 提示词可能较长（含 JSON caption）
    negative_prompt: Optional[str] = None
    model: str = Field(
        "qwen-image-2.1",
        pattern="^[a-z0-9][a-z0-9.-]*$",
    )
    category: Optional[str] = Field(
        None,
        description="可选；不传或为空时由 decide 模型按提示词自动判断分类",
    )
    width: int = Field(1024, ge=256, le=4096)
    height: int = Field(1024, ge=256, le=4096)
    num_inference_steps: int = Field(20, ge=1, le=100)
    seed: Optional[int] = Field(None, ge=0, le=2**32 - 1)
    guidance_scale: Optional[float] = Field(None, ge=0, le=20)
    use_pe: bool = Field(False, description="是否先走 PE-T2I 提示词增强再推理（仅 qwen-image 系列）")


class VideoTaskRequest(BaseModel):
    """视频生成请求（文生视频 JSON 提交；参考图生视频走 multipart 表单）。"""

    prompt: str = Field(..., min_length=1, max_length=12000)
    prompt_en: Optional[str] = None
    model: str = Field("h3-minimax-h3")
    category: Optional[str] = Field(
        None,
        description="可选；不传或为空时由 decide 模型按提示词自动判断分类",
    )
    width: int = Field(640, ge=32, le=1280)
    height: int = Field(384, ge=32, le=1280)
    frames: int = Field(56, ge=8, le=345)  # 24fps，单段上限 345（兼容直传帧数）
    seconds: Optional[float] = Field(None, ge=0.33, le=14.38)  # 时长（秒），优先于 frames 换算
    steps: int = Field(50, ge=1, le=100)  # 调度点（-l）
    seed: Optional[int] = Field(None, ge=0, le=2**32 - 1)
    ratio: str = Field("16:9")


class TextToSpeechRequest(BaseModel):
    """音频合成请求（预设朗读 / 音色设计 JSON 提交；音色克隆走 multipart 表单）。"""

    prompt: str = Field(..., min_length=1, max_length=2000)  # 朗读文本
    model: str = Field("qwen3-tts")
    category: str = Field(
        "work",
        pattern="^(landscape|portrait|animal|architecture|food|sci-fi|fantasy|retro|minimal|cyberpunk|design|work|3d|anime)$",
    )
    lang: str = Field("chinese")
    speaker: Optional[str] = None  # preset 模式必填
    instruct: Optional[str] = None  # design 模式必填（音色描述）
    voice_id: Optional[str] = None  # 选用「我的音色」时回填快照（base 参考合成）
    temp: float = Field(0.7, ge=0.0, le=2.0)
    seed: Optional[int] = Field(None, ge=0, le=2**32 - 1)
    top_k: int = Field(50, ge=0, le=100)
    top_p: float = Field(1.0, ge=0.0, le=1.0)
    rep_pen: float = Field(1.05, ge=0.5, le=2.0)


class VoiceSaveRequest(BaseModel):
    """把音色设计产物保存进「我的音色库」。"""

    name: str = Field(..., min_length=1, max_length=40)
    source_stamp: str
    source_file: str
    instruct: Optional[str] = None
    source_text: Optional[str] = None
    lang: Optional[str] = "chinese"


class NovelCharacterVoice(BaseModel):
    """角色音色映射：预设 / 音色设计 / 我的音色 三选一。"""

    mode: str = Field("preset", pattern="^(preset|design|clone)$")
    speaker: Optional[str] = None
    instruct: Optional[str] = None
    voice_id: Optional[str] = None
    lang: Optional[str] = "chinese"


class NovelCharacter(BaseModel):
    id: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=40)
    aliases: List[str] = []
    gender: str = "unknown"
    age: str = ""
    persona: str = ""
    narrator: bool = False
    voice: NovelCharacterVoice = NovelCharacterVoice()


class NovelSegment(BaseModel):
    id: Optional[str] = None
    speaker: str
    text: str = Field(..., min_length=1, max_length=1000)
    kind: str = Field("narration", pattern="^(narration|dialogue)$")
    emotion: Optional[str] = ""
    pause_after_ms: Optional[int] = Field(None, ge=0, le=8000)
    chars: Optional[int] = None


class NovelAnalyzeRequest(BaseModel):
    """角色分析请求。"""

    text: str = Field(..., min_length=10, max_length=300000)
    max_chars: int = Field(6000, ge=500, le=50000)
    temperature: float = Field(0.4, ge=0.0, le=1.5)
    character_hint: int = Field(6, ge=0, le=20)
    include_narrator: bool = True
    voice_strategy: str = Field("preset", pattern="^(preset|design)$")
    lang: str = "chinese"


class NovelSplitRequest(BaseModel):
    """小说拆解请求。"""

    text: str = Field(..., min_length=10, max_length=600000)
    characters: List[NovelCharacter]
    unit: str = Field("sentence", pattern="^(sentence|clause|paragraph)$")
    max_chars: int = Field(80, ge=20, le=300)
    keep_quotes: bool = False
    drop_narration: bool = False
    merge_same_speaker: bool = True


class NovelDubSettings(BaseModel):
    lang: str = "chinese"
    pause_ms: int = Field(350, ge=0, le=5000)
    chapter_pause_ms: int = Field(900, ge=0, le=8000)
    batch_size: int = Field(12, ge=1, le=40)
    keep_segments: bool = True
    temp: float = Field(0.7, ge=0.0, le=2.0)
    seed: Optional[int] = Field(None, ge=0, le=2**32 - 1)
    top_k: int = Field(50, ge=0, le=100)
    top_p: float = Field(1.0, ge=0.0, le=1.0)
    rep_pen: float = Field(1.05, ge=0.5, le=2.0)
    category: str = "work"


class NovelDubRequest(BaseModel):
    """一键配音提交。"""

    title: str = Field("未命名", max_length=80)
    characters: List[NovelCharacter]
    segments: List[NovelSegment]
    settings: NovelDubSettings = NovelDubSettings()


class NovelPreviewRequest(BaseModel):
    """单角色/单段试听：按音色模式复用现有 TTS 任务。"""

    text: str = Field(..., min_length=1, max_length=200)
    voice: NovelCharacterVoice = NovelCharacterVoice()
    temp: float = Field(0.7, ge=0.0, le=2.0)
    seed: Optional[int] = Field(None, ge=0, le=2**32 - 1)
    top_k: int = Field(50, ge=0, le=100)
    top_p: float = Field(1.0, ge=0.0, le=1.0)
    rep_pen: float = Field(1.05, ge=0.5, le=2.0)


class TaskProgress(BaseModel):
    step: int = 0
    total: int = 1
    percent: int = 0
    phase: str = "queued"
    preview_url: Optional[str] = None  # GGUF 引擎中途采样预览图（可选，短任务无）


class TaskDetail(BaseModel):
    id: str
    type: str
    status: str  # queued | running | succeeded | failed | cancelled
    progress: TaskProgress = TaskProgress()
    message: str = ""
    model: Optional[str] = None
    prompt: Optional[str] = None
    params: Optional[dict] = None
    outputs: List[str] = []
    elapsed_seconds: Optional[float] = None
    steps_per_second: Optional[float] = None
    model_load_seconds: Optional[float] = None
    error: Optional[str] = None
    logs: List[str] = []  # 运行日志（各 CLI 子进程 stdout/stderr 逐行回灌）
    created_at: str
    finished_at: Optional[str] = None
