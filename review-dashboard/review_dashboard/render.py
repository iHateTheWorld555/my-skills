"""把一行 JSON 渲染成页面要的结构：折叠树 + 媒体字段。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .media import media_kind

LIST_CELL_MAX_CHARS = 120


@dataclass
class MediaItem:
    """详情页要渲染的一个媒体：路径 + 类型。类型为 None 表示只显示路径原文。"""

    label: str
    path: str
    kind: str | None
    field_path: str = ""

    @property
    def embeddable(self) -> bool:
        return self.kind is not None


@dataclass
class Node:
    """字段树的一个节点。"""

    label: str
    path: str
    kind: str  # scalar / object / array
    value: object = None
    children: list["Node"] = field(default_factory=list)
    media: MediaItem | None = None
    parts: tuple[str | int, ...] = ()

    @property
    def is_leaf(self) -> bool:
        return self.kind == "scalar"


def _looks_like_path(value: object) -> bool:
    return isinstance(value, str) and len(value) < 4096


def build_tree(
    value: object,
    label: str = "",
    path: str = "",
    media_fields: dict[str, str] | None = None,
    parts: tuple[str | int, ...] = (),
) -> Node:
    """把已解析的 JSON 转成字段树，顺带识别媒体字段。"""
    media_fields = media_fields or {}

    if isinstance(value, dict):
        node = Node(label=label, path=path, kind="object", value=value, parts=parts)
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else key
            node.children.append(build_tree(child, key, child_path, media_fields, (*parts, key)))
        return node

    if isinstance(value, list):
        node = Node(label=label, path=path, kind="array", value=value, parts=parts)
        for i, child in enumerate(value):
            node.children.append(build_tree(child, f"[{i}]", f"{path}[{i}]", media_fields, (*parts, i)))
        return node

    node = Node(label=label, path=path, kind="scalar", value=value, parts=parts)
    declared = media_fields.get(label) or media_fields.get(path)
    if declared and isinstance(value, str) and value:
        # 配置说了类型也要过后缀检查：只内嵌浏览器原生格式，
        # 其余（kind=None）只显示路径原文，不发媒体请求
        node.media = MediaItem(
            label=label or path, path=value, kind=declared if media_kind(value) else None,
            field_path=path,
        )
    elif _looks_like_path(value):
        kind = media_kind(value)
        if kind:
            node.media = MediaItem(label=label or path, path=value, kind=kind, field_path=path)
    return node


def collect_media(node: Node) -> list[MediaItem]:
    """深度遍历收集所有媒体字段（一个字段里多个音频路径都要渲染）。"""
    found: list[MediaItem] = []
    if node.media is not None:
        found.append(node.media)
    for child in node.children:
        found.extend(collect_media(child))
    return found


def declared_media(raw: dict, media_fields: dict[str, str]) -> list[MediaItem]:
    """配置里明确标了类型的字段，即使后缀不认也列出来（显示路径原文）。"""
    items: list[MediaItem] = []
    for name, kind in media_fields.items():
        value = raw.get(name)
        if isinstance(value, str) and value:
            items.append(MediaItem(label=name, path=value, kind=kind if media_kind(value) else None,
                                   field_path=name))
    return items


def path_value(raw: object, path: str) -> object:
    if isinstance(raw, dict) and path in raw:
        return raw[path]
    value = raw
    for key, index in re.findall(r"([^\.\[\]]+)|\[(\d+)\]", path.removeprefix("$")):
        if key and isinstance(value, dict):
            value = value.get(key)
        elif index and isinstance(value, list) and int(index) < len(value):
            value = value[int(index)]
        else:
            return None
    return value


def parse_raw(raw: str | bytes | None) -> object:
    if raw is None:
        return None
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return raw


def top_level_names(value: object) -> list[str]:
    """顶层字段名（数组行没有字段名，返回空）。"""
    return list(value.keys()) if isinstance(value, dict) else []


def cell_text(value: object, limit: int = LIST_CELL_MAX_CHARS) -> str:
    """列表页单元格文本：标量原样，容器压成紧凑 JSON，超长截断。"""
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    elif isinstance(value, bool):
        text = "true" if value else "false"
    else:
        text = str(value)
    text = text.replace("\n", " ").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def pretty(value: object) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, indent=2)
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)
