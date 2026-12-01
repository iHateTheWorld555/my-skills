"""入口：装配 FastAPI，挂静态文件和媒体路由，uvicorn 启动。"""

from __future__ import annotations

import argparse
import re
from contextlib import asynccontextmanager
from html import escape
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Receive, Scope, Send

from .config import BoardConfig, ConfigError, DataFile, load_boards
from .media import router as media_router
from .web import BoardRegistry, create_router

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENDPOINTS = ("list", "detail", "media", "refresh", "edit", "field-value", "filter-values", "static")
# 路由按结尾匹配：/任意/代理/前缀/list → /list，代理剥不剥前缀都能活
PROXY_PREFIX_RE = re.compile(r"^/.*?(?=/(?:%s)(?:/|$))" % "|".join(ENDPOINTS))


class ProxyPathMiddleware:
    """剥掉代理加的路径前缀，让路由按结尾匹配。"""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            path = scope.get("path", "")
            stripped = PROXY_PREFIX_RE.sub("", path, count=1)
            if stripped != path:
                scope = dict(scope)
                scope["path"] = stripped
                scope["raw_path"] = stripped.encode()
        await self.app(scope, receive, send)


def board_from_data(path: str) -> BoardConfig:
    """一个数据文件直接成一个看板：看板名取文件名，媒体相对路径按文件所在目录找。"""
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise ConfigError(f"数据文件不存在：{source}")
    return BoardConfig(
        name=source.stem,
        data_files=[DataFile(alias="main", path=str(source))],
        media_roots=[str(source.parent)],
    )


def create_app(config_dir: str | Path, cache_dir: str | Path, data_file: str = "") -> FastAPI:
    if data_file:
        boards = [board_from_data(data_file)]
    else:
        boards = load_boards(config_dir)
    registry = BoardRegistry(boards, cache_dir)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        registry.close()

    app = FastAPI(title="review 看板", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.registry = registry
    app.add_middleware(ProxyPathMiddleware)
    app.include_router(media_router)
    app.include_router(create_router(registry))
    app.mount(
        "/static", StaticFiles(directory=str(PROJECT_ROOT / "static")), name="static"
    )

    @app.exception_handler(StarletteHTTPException)
    def show_error(request, exc: StarletteHTTPException):
        # 自己的错误页用中文，好和代理的英文 Not found 区分开
        body = (
            f"<title>{exc.status_code}</title>"
            '<link rel="stylesheet" href="static/app.css">'
            f'<div class="topbar"><a href="list">← 回看板</a></div>'
            f'<pre class="error">{exc.status_code}：{escape(str(exc.detail))}</pre>'
        )
        return HTMLResponse(body, status_code=exc.status_code)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="review 看板")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--configs", default=str(PROJECT_ROOT / "configs"))
    parser.add_argument("--cache", default=str(PROJECT_ROOT / "cache"))
    parser.add_argument(
        "--data", default="",
        help="只给一个数据文件就能起看板：JSON 数组或 JSONL，不需要写 YAML",
    )
    args = parser.parse_args()

    import uvicorn

    try:
        app = create_app(args.configs, args.cache, args.data)
    except ConfigError as exc:
        raise SystemExit(f"配置有问题：{exc}") from exc

    print(f"看板：{', '.join(app.state.registry.names)}")
    print(f"监听 {args.host}:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
