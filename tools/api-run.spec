# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包规格：后端 FastAPI 服务 -> api-run.exe（onedir）。

- 入口：backend/run.py
- 外置资源（不进包，随发布目录放置）：config.yaml、config/、db/、outputs/、models/、frontend/dist/
- 代码包：app / utils 全量子模块收集；第三方原生依赖由 PyInstaller hooks 自动收集。
"""

import os

from PyInstaller.utils.hooks import collect_submodules

SPEC_DIR = os.path.dirname(os.path.abspath(SPEC))
ROOT = os.path.abspath(os.path.join(SPEC_DIR, ".."))

# 启动链路可能延迟导入的第三方库，显式补齐避免运行时 ImportError
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "sse_starlette.sse",
    "moofile",
    "psutil",
    "yaml",
    "PIL",
    "PIL.Image",
]
hiddenimports += collect_submodules("app")
hiddenimports += collect_submodules("utils")

a = Analysis(
    [os.path.join(ROOT, "backend", "run.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[],
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["pytest", "tests", "tools"],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="api-run",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    a.zipfiles,
    name="api-run",
)
