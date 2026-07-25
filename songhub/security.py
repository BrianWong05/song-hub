from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

STATE_CHANGING = {"POST", "PUT", "PATCH", "DELETE"}


def add_security_middleware(app: FastAPI, allowed_hosts: frozenset[str]) -> None:
    @app.middleware("http")
    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        host = request.headers.get("host", "").rsplit(":", 1)[0].lower()
        if host not in allowed_hosts:
            return JSONResponse(status_code=400, content={"detail": "不允許的主機名稱"})
        if request.method in STATE_CHANGING:
            origin = request.headers.get("origin")
            if origin is not None and urlsplit(origin).hostname not in allowed_hosts:
                return JSONResponse(status_code=403, content={"detail": "拒絕跨來源請求"})
            if "x-songhub" not in request.headers:
                return JSONResponse(status_code=403, content={"detail": "缺少必要的請求標頭"})
        return await call_next(request)
