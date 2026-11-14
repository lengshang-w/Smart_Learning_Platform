"""统一启动入口：python main.py（前端页面与 API 共用一个服务）。"""
import argparse
import importlib
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys


ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "web1028"


def frontend_inputs():
    inputs = [FRONTEND / name for name in (
        "index.html", "package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", ".npmrc",
    )]
    inputs.extend(FRONTEND.glob("vite.config.*"))
    inputs.extend(path for path in (FRONTEND / "src").rglob("*") if path.is_file())
    inputs.extend(path for path in (FRONTEND / "public").rglob("*") if path.is_file())
    return {path.relative_to(FRONTEND).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in inputs if path.is_file()}


def frontend_outputs():
    return {path.relative_to(FRONTEND / 'dist').as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (FRONTEND / 'dist').rglob('*')
            if path.is_file() and path.name != '.source-state.json'}


def frontend_needs_build():
    """Check contents, including missing chunks; checkout timestamps are unreliable."""
    if not (FRONTEND / 'dist' / 'index.html').is_file():
        return True
    try:
        state = json.loads((FRONTEND / 'dist' / '.source-state.json').read_text(encoding='utf-8'))
        return state != {'inputs': frontend_inputs(), 'outputs': frontend_outputs()}
    except (OSError, ValueError):
        return True


def prepare_frontend(force=False):
    if not force and not frontend_needs_build():
        return
    pnpm = (shutil.which("pnpm.cmd") if sys.platform == "win32" else None) or shutil.which("pnpm")
    if not pnpm or not shutil.which("node"):
        raise RuntimeError(
            "前端需要构建，但未找到 Node.js 或 pnpm。请先按 README 配置 environment.yml；"
            "已有构建产物时可用 python main.py --skip-build。"
        )
    print("正在安装前端依赖并构建页面……", flush=True)
    subprocess.run([pnpm, "install", "--frozen-lockfile"], cwd=FRONTEND, check=True)
    inputs = frontend_inputs()
    subprocess.run([pnpm, "build"], cwd=FRONTEND, check=True)
    state = {'inputs': inputs, 'outputs': frontend_outputs()}
    (FRONTEND / 'dist' / '.source-state.json').write_text(json.dumps(state), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description="智学平台统一入口（前端页面 + 后端 API）")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认仅本机")
    parser.add_argument("--port", type=int, default=8000, help="服务端口，默认 8000")
    build = parser.add_mutually_exclusive_group()
    build.add_argument("--build", action="store_true", help="强制重新构建前端")
    build.add_argument("--skip-build", action="store_true", help="使用已有构建，或只启动 API")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("端口必须介于 1 和 65535 之间")

    try:
        if sqlite3.sqlite_version_info < (3, 37, 0):
            raise RuntimeError("需要 SQLite 3.37+，请使用 environment.yml 配置的 Python 环境。")
        with sqlite3.connect(":memory:") as connection:
            connection.execute("SELECT json_valid('{}')").fetchone()
        # 必须先构建，再导入应用；应用导入时会检查 dist 并注册静态页面。
        if not args.skip_build:
            prepare_frontend(force=args.build)
        uvicorn = importlib.import_module("uvicorn")
        app = importlib.import_module("backend.app.main").app
    except ModuleNotFoundError as error:
        print(
            f"缺少 Python 依赖 {error.name}。请激活项目环境，或执行：\n"
            "python -m pip install -r backend/requirements-dev.txt",
            file=sys.stderr,
        )
        return 1
    except (RuntimeError, OSError, sqlite3.Error, subprocess.CalledProcessError) as error:
        print(f"启动失败：{error}", file=sys.stderr)
        return 1

    hostname = "127.0.0.1" if args.host == "0.0.0.0" else args.host
    address = f"http://{hostname}:{args.port}"
    print(f"平台页面：{address}/\n接口文档：{address}/docs", flush=True)
    print("也可双击根目录 index.html（默认端口 8000）。按 Ctrl+C 停止服务。", flush=True)
    uvicorn.run(app, host=args.host, port=args.port, workers=1, proxy_headers=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
