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
    category: str = Field(
        "landscape",
        pattern="^(landscape|portrait|animal|architecture|food|sci-fi|fantasy|retro|minimal|cyberpunk|design|work|3d|anime)$",
    )
    width: int = Field(1024, ge=256, le=4096)
    height: int = Field(1024, ge=256, le=4096)
    num_inference_steps: int = Field(20, ge=1, le=100)
    seed: Optional[int] = Field(None, ge=0, le=2**32 - 1)
    guidance_scale: Optional[float] = Field(None, ge=0, le=20)


class VideoTaskRequest(BaseModel):
    """视频生成请求（文生视频 JSON 提交；参考图生视频走 multipart 表单）。"""

    prompt: str = Field(..., min_length=1, max_length=12000)
    prompt_en: Optional[str] = None
    model: str = Field("h3-minimax-h3")
    category: str = Field(
        "landscape",
        pattern="^(landscape|portrait|animal|architecture|food|sci-fi|fantasy|retro|minimal|cyberpunk|design|work|3d|anime)$",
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
