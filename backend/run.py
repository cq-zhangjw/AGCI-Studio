"""启动脚本：python backend/run.py [--host 0.0.0.0] [--port 8000]"""

import argparse

import uvicorn

# 显式导入：让打包工具（PyInstaller）静态追踪到 app 包整条依赖链；开发态无副作用。
import app.main  # noqa: E402,F401


def main():
    parser = argparse.ArgumentParser(description="AI 图像工作站后端")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    uvicorn.run(
        "app.main:app",
        host=args.host,
        port=args.port,
        reload=False,
    )


if __name__ == "__main__":
    main()
