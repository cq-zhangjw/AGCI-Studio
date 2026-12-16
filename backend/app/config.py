"""AI 创作工作站 · 后端配置。

CLI 可执行文件与模型目录统一由 ``utils.paths`` 从项目根 ``config.yaml``
读取；本模块把它们映射为后端服务层使用的常量名，业务代码无需直接感知配置文件。
"""

import sys
from pathlib import Path


def _resolve_root() -> Path:
    """项目根：开发态 ``backend/app/config.py`` 上两级；冻结态取 exe 所在目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


# 项目根：backend/app/config.py -> parents[2]，并加入 sys.path 以便导入 utils.paths
PROJECT_ROOT = _resolve_root()
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from utils import paths  # noqa: E402

OUTPUT_DIR = PROJECT_ROOT / "outputs"
UPLOAD_DIR = OUTPUT_DIR / "_uploads"
DB_DIR = PROJECT_ROOT / "db"
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

# 共通 LLM 模型（ninfer 子进程）
LLM_MODEL_DIR = paths.NINFER_MODEL

HOST = "0.0.0.0"
PORT = 8000

MAX_UPLOAD_MB = 20
MAX_TASK_PIXELS = 16_777_216  # 生成图面积上限（4096×4096）；底层先生成 ≤1280，超分走 ncnn 不占 CUDA
ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

# ---- H3 ncnn-vulkan 视频生成（CLI 与模型目录来自 config.yaml）----
H3_ROOT = paths.H3_EXE.parent
H3_EXE = paths.H3_EXE
H3_MODEL_DIR = paths.H3_MODEL_DIR
H3_VRAM_BUDGET_MIB = 16_384  # 20G 卡显存放量（对齐 test_h3.ps1 注释，避免桌面合成器挤占显存）
H3_KV_CACHE_MIB = 6_144
H3_FPS = 24
# 产物视频扩展名（作品库/文件服务/历史列表统一识别）
VIDEO_EXTS = {".webm", ".mp4", ".mkv"}
# 允许上传的视频/参考素材扩展名（动作迁移/超分预留）
ALLOWED_VIDEO_EXTS = {".webm", ".mp4", ".mkv", ".avi", ".mov", ".m4v"}

# ---- Qwen3-TTS qwentts.cpp（CLI 与模型目录来自 config.yaml）----
TTS_ROOT = paths.TTS_ROOT
TTS_EXE = paths.TTS_EXE
TTS_MODEL_DIR = paths.TTS_MODEL_DIR
TTS_CODEC = paths.TTS_CODEC
TTS_MODELS = paths.TTS_MODELS
TTS_LANGS = [
    "chinese", "english", "japanese", "korean", "german",
    "french", "italian", "portuguese", "spanish", "russian",
]
TTS_SPEAKERS = ["serena", "vivian", "uncle_fu", "ryan", "aiden", "ono_anna", "sohee", "eric", "dylan"]
# 音频产物扩展名（作品库/文件服务/历史列表统一识别）
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".m4a"}
# 允许上传的参考音频扩展名（音色克隆）
ALLOWED_AUDIO_EXTS = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".mpeg"}
