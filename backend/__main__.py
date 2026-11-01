"""Run from the repository root: python -m backend [--port 8000]."""
import argparse
import uvicorn


def main():
    parser = argparse.ArgumentParser(description='智学平台 FastAPI 服务（API + Vue 构建页面）')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run('backend.app.main:app', host=args.host, port=args.port, workers=1, proxy_headers=False)


if __name__ == '__main__':
    main()
