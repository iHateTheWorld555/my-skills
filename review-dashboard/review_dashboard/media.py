"""媒体文件路由：按后缀映射 Content-Type，只放行浏览器原生格式。

按 PLAN 确认的决定，不做根目录校验（任何拿到网址的人可读任意文件，已知情）。
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

AUDIO_TYPES = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".flac": "audio/flac",
    ".ogg": "audio/ogg",
}
VIDEO_TYPES = {
    ".mp4": "video/mp4",
    ".webm": "video/webm",
}
IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
}
CONTENT_TYPES = {**AUDIO_TYPES, **VIDEO_TYPES, **IMAGE_TYPES}


def media_kind(path: str) -> str | None:
    """路径 → audio / video / image，后缀不支持就 None（页面显示路径原文）。"""
    ext = os.path.splitext(path)[1].lower()
    if ext in AUDIO_TYPES:
        return "audio"
    if ext in VIDEO_TYPES:
        return "video"
    if ext in IMAGE_TYPES:
        return "image"
    return None


def content_type(path: str) -> str | None:
    return CONTENT_TYPES.get(os.path.splitext(path)[1].lower())


def resolve_path(path: str, media_roots: list[str] | None = None) -> str | None:
    """绝对路径直接用；相对路径依次在 media_roots 下找。找不到返回 None。"""
    if not path:
        return None
    if os.path.isabs(path):
        return path if os.path.isfile(path) else None
    for root in media_roots or []:
        candidate = os.path.join(root, path)
        if os.path.isfile(candidate):
            return candidate
    return path if os.path.isfile(path) else None


router = APIRouter()


@router.get("/media")
def serve_media(path: str = Query(..., description="媒体文件绝对路径")):
    ctype = content_type(path)
    if ctype is None:
        raise HTTPException(status_code=415, detail=f"不支持的媒体格式：{Path(path).suffix or path}")
    if not os.path.isfile(path):
        raise HTTPException(status_code=404, detail=f"文件不存在：{path}")
    return FileResponse(path, media_type=ctype, filename=None)
