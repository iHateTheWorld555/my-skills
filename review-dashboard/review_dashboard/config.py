"""看板 YAML 配置的加载与校验。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ALIAS_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
DEFAULT_LIST_COLUMN_COUNT = 5


class ConfigError(Exception):
    """配置不合法。消息一律中文，直接显示给用户。"""


@dataclass(frozen=True)
class DataFile:
    alias: str
    path: str


@dataclass(frozen=True)
class Join:
    left_alias: str
    left_field: str
    right_alias: str
    right_field: str
    result_alias: str


@dataclass(frozen=True)
class ReviewField:
    kind: str = "text"
    options: tuple[str, ...] = ()


@dataclass(frozen=True)
class ReviewGroup:
    case: str
    variant: str
    system: str


@dataclass(frozen=True)
class BoardConfig:
    name: str
    data_files: list[DataFile]
    joins: list[Join] = field(default_factory=list)
    media_fields: dict[str, str] = field(default_factory=dict)
    list_columns: list[str] = field(default_factory=list)
    featured_fields: list[str] = field(default_factory=list)
    media_roots: list[str] = field(default_factory=list)
    default_filter: str = ""
    source_path: str = ""
    project: str = ""
    review_fields: dict[str, ReviewField] = field(default_factory=dict)
    review_group: ReviewGroup | None = None

    @property
    def main_alias(self) -> str:
        return self.data_files[0].alias

    def file_by_alias(self, alias: str) -> DataFile | None:
        return next((f for f in self.data_files if f.alias == alias), None)

    def review_field(self, path: str, key: str | int) -> ReviewField | None:
        if not isinstance(key, str) or not key.startswith("human_review-"):
            return None
        return self.review_fields.get(path, ReviewField())


MEDIA_KINDS = {"audio", "video", "image"}


def _require_str(raw: dict, key: str, where: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{where} 缺少字段 {key}（必须是非空字符串）")
    return value.strip()


def _require_list_of_str(raw: dict, key: str, where: str) -> list[str]:
    value = raw.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
        raise ConfigError(f"{where} 的 {key} 必须是字符串列表")
    return list(value)


def _parse_data_files(raw: object) -> list[DataFile]:
    if not isinstance(raw, list) or not raw:
        raise ConfigError("data_files 必须是非空列表，第一个是主文件")
    files: list[DataFile] = []
    seen: set[str] = set()
    for i, item in enumerate(raw):
        where = f"data_files[{i}]"
        if not isinstance(item, dict):
            raise ConfigError(f"{where} 必须是对象（含 alias 和 path）")
        alias = _require_str(item, "alias", where)
        if not ALIAS_RE.match(alias):
            raise ConfigError(f"{where} 的 alias {alias!r} 不合法：只能是字母、数字、下划线，且不以数字开头")
        if alias in seen:
            raise ConfigError(f"alias {alias!r} 重复定义")
        seen.add(alias)
        files.append(DataFile(alias=alias, path=_require_str(item, "path", where)))
    return files


def _parse_joins(raw: object, known: set[str]) -> list[Join]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ConfigError("joins 必须是列表")
    joins: list[Join] = []
    available = set(known)
    for i, item in enumerate(raw):
        where = f"joins[{i}]"
        if not isinstance(item, dict):
            raise ConfigError(f"{where} 必须是对象")
        left_alias = _require_str(item, "left_alias", where)
        right_alias = _require_str(item, "right_alias", where)
        result_alias = _require_str(item, "result_alias", where)
        if left_alias not in available:
            raise ConfigError(
                f"{where} 的 left_alias {left_alias!r} 未定义"
                f"（可用：{', '.join(sorted(available))}）"
            )
        if right_alias not in available:
            raise ConfigError(
                f"{where} 的 right_alias {right_alias!r} 未定义"
                f"（可用：{', '.join(sorted(available))}）"
            )
        if not ALIAS_RE.match(result_alias):
            raise ConfigError(f"{where} 的 result_alias {result_alias!r} 不合法：只能是字母、数字、下划线")
        if result_alias in available:
            raise ConfigError(f"{where} 的 result_alias {result_alias!r} 与已有别名冲突")
        left_field = _require_str(item, "left_field", where)
        right_field = _require_str(item, "right_field", where)
        for role, field in (("left_field", left_field), ("right_field", right_field)):
            if "[*]" in field:
                raise ConfigError(
                    f"{where} 的 {role} 不能用通配路径 {field!r}："
                    "关联键必须是单个值，数组里的字段取出来是列表，对不上"
                )
        joins.append(
            Join(
                left_alias=left_alias,
                left_field=left_field,
                right_alias=right_alias,
                right_field=right_field,
                result_alias=result_alias,
            )
        )
        available.add(result_alias)
    return joins


def _parse_media_fields(raw: object) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ConfigError("media_fields 必须是 字段名: 类型 的映射")
    out: dict[str, str] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise ConfigError("media_fields 的键和值都必须是字符串")
        if value not in MEDIA_KINDS:
            raise ConfigError(
                f"media_fields 里 {key!r} 的类型 {value!r} 不支持"
                f"（只能是 {', '.join(sorted(MEDIA_KINDS))}）"
            )
        out[key] = value
    return out


def parse_board(raw: object, source_path: str = "") -> BoardConfig:
    """把已解析的 YAML 数据结构转成 BoardConfig，非法就抛 ConfigError。"""
    if not isinstance(raw, dict):
        raise ConfigError("配置文件顶层必须是对象")

    name = _require_str(raw, "name", "配置")
    data_files = _parse_data_files(raw.get("data_files"))
    joins = _parse_joins(raw.get("joins"), {f.alias for f in data_files})

    default_filter = raw.get("default_filter") or ""
    if not isinstance(default_filter, str):
        raise ConfigError("default_filter 必须是字符串")

    project = _require_str(raw, "project", "配置") if raw.get("project") is not None else ""
    review_fields: dict[str, ReviewField] = {}
    review_config = raw.get("review_fields", {})
    if not isinstance(review_config, dict):
        raise ConfigError("review_fields 必须是字段路径到控件配置的映射")
    for path, settings in review_config.items():
        if not isinstance(path, str) or not path.rsplit(".", 1)[-1].startswith("human_review-"):
            raise ConfigError("review_fields 的字段名必须以 human_review- 开头")
        if not isinstance(settings, dict):
            raise ConfigError(f"标注字段 {path} 的配置必须是对象")
        kind = settings.get("type", "text")
        options = _require_list_of_str(settings, "options", path)
        if kind not in ("text", "single", "multi"):
            raise ConfigError(f"标注字段 {path} 的 type 只能是 text、single 或 multi")
        if kind != "text" and (not options or "" in options or len(options) != len(set(options))):
            raise ConfigError(f"标注字段 {path} 需要非空且不重复的选项")
        review_fields[path] = ReviewField(kind, tuple(options))

    group_config = raw.get("review_group")
    review_group = None
    if group_config is not None:
        if not isinstance(group_config, dict):
            raise ConfigError("review_group 必须是含 case、variant、system 的对象")
        dimensions = [_require_str(group_config, key, "review_group") for key in ("case", "variant", "system")]
        if any("[*]" in dimension for dimension in dimensions):
            raise ConfigError("review_group 的三个维度都必须取单个值，不能用通配路径")
        review_group = ReviewGroup(*dimensions)

    return BoardConfig(
        name=name,
        data_files=data_files,
        joins=joins,
        media_fields=_parse_media_fields(raw.get("media_fields")),
        list_columns=_require_list_of_str(raw, "list_columns", "配置"),
        featured_fields=_require_list_of_str(raw, "featured_fields", "配置"),
        media_roots=_require_list_of_str(raw, "media_roots", "配置"),
        default_filter=default_filter,
        source_path=source_path,
        project=project,
        review_fields=review_fields,
        review_group=review_group,
    )


def load_board(path: str | Path) -> BoardConfig:
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path.name} 不是合法的 YAML：{exc}") from exc
    try:
        return parse_board(raw, source_path=str(path))
    except ConfigError as exc:
        raise ConfigError(f"{path.name}：{exc}") from exc


def load_boards(config_dir: str | Path) -> list[BoardConfig]:
    """加载目录下所有 .yaml/.yml，按看板名排序。名字重复直接报错。"""
    config_dir = Path(config_dir)
    if not config_dir.is_dir():
        raise ConfigError(f"配置目录不存在：{config_dir}")

    files = sorted(p for p in config_dir.iterdir() if p.suffix in (".yaml", ".yml"))
    if not files:
        raise ConfigError(f"配置目录 {config_dir} 里没有 .yaml 文件")

    boards = [load_board(p) for p in files]
    by_name: dict[str, BoardConfig] = {}
    for board in boards:
        if board.name in by_name:
            raise ConfigError(
                f"看板名 {board.name!r} 重复："
                f"{Path(by_name[board.name].source_path).name} 和 {Path(board.source_path).name}"
            )
        by_name[board.name] = board
    return sorted(boards, key=lambda b: b.name)
