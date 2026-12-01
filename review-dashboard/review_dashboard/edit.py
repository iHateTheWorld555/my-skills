from __future__ import annotations

import fcntl
import json
import os
import shutil
import stat
from pathlib import Path

from pydantic import BaseModel, Field, JsonValue, StrictInt, StrictStr

from .config import ReviewField


class FieldEdit(BaseModel):
    board: str
    alias: str
    row: int = Field(ge=0)
    path: list[StrictStr | StrictInt] = Field(min_length=1)
    expected: str
    value: str


class EditError(Exception):
    pass


class EditConflict(EditError):
    pass


def file_version(info: os.stat_result) -> tuple[int, int, int, int, int]:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def json_text(value: JsonValue) -> str:
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True)


def field_at(record: JsonValue, path: list[str | int]) -> JsonValue:
    value = record
    for segment in path:
        if isinstance(value, dict) and isinstance(segment, str):
            value = value[segment]
        elif isinstance(value, list) and isinstance(segment, int) and segment >= 0:
            value = value[segment]
        else:
            raise KeyError(segment)
    return value


def write_field(source: Path, edit: FieldEdit, spec: ReviewField | None) -> None:
    try:
        value: JsonValue = json.loads(edit.value)
        json_text(value)
        expected = json_text(json.loads(edit.expected))
    except ValueError as exc:
        raise EditError("保存失败。请填写有效的 JSON 值。") from exc

    if spec is not None:
        if spec.kind == "text":
            is_valid = isinstance(value, str)
        elif spec.kind == "single":
            is_valid = value is None or value in spec.options
        else:
            is_valid = isinstance(value, list) and all(item in spec.options for item in value)
            if is_valid:
                is_valid = len(value) == len(set(value))
        if not is_valid:
            raise EditError("保存失败。标注值不符合控件类型或备选项。")

    source = source.resolve()
    lock_path = source.with_name(f".{source.name}.review-dashboard.lock")
    staged = source.with_name(f".{source.name}.review-dashboard.pending")
    # Lock a stable name, since replacing the JSONL changes its inode.
    with lock_path.open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with source.open("r+b") as original:
            before = os.fstat(original.fileno())
            if not before.st_mode & 0o222 or not source.parent.stat().st_mode & 0o222:
                raise PermissionError(source)

            target_line = 0
            for line in original:
                if not line.strip(b" \t\r\n"):
                    continue
                if target_line == edit.row:
                    break
                target_line += 1
            else:
                raise EditConflict("这一行已不存在。请刷新页面后重试。")

            try:
                record = json.loads(line)
                parent = field_at(record, edit.path[:-1])
                key = edit.path[-1]
                if json_text(field_at(parent, [key])) != expected:
                    raise EditConflict("字段已被修改。请刷新页面，确认最新值后再编辑。")
                parent[key] = value
                ending = b"\r\n" if line.endswith(b"\r\n") else b"\n" if line.endswith(b"\n") else b""
                encoded = json.dumps(record, ensure_ascii=False, allow_nan=False).encode("utf-8", "backslashreplace") + ending
            except (KeyError, IndexError, TypeError, ValueError) as exc:
                raise EditConflict("源文件中的字段已变更或无法读取。请刷新页面后重试。") from exc

            offset = original.tell() - len(line)
            descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            with os.fdopen(descriptor, "wb") as output:
                staging_info = os.fstat(descriptor)
                if not stat.S_ISREG(staging_info.st_mode) or staging_info.st_nlink != 1:
                    raise OSError(f"Invalid staging file: {staged}")
                output.truncate(0)
                original.seek(0)
                while offset:
                    chunk = original.read(min(offset, 1024 * 1024))
                    if not chunk:
                        raise EditConflict("源文件在保存时发生了变化。请刷新页面后重试。")
                    output.write(chunk)
                    offset -= len(chunk)
                output.write(encoded)
                original.seek(len(line), os.SEEK_CUR)
                shutil.copyfileobj(original, output, length=1024 * 1024)
                if (staging_info.st_uid, staging_info.st_gid) != (before.st_uid, before.st_gid):
                    os.fchown(descriptor, before.st_uid, before.st_gid)
                os.fchmod(descriptor, stat.S_IMODE(before.st_mode))
                output.flush()
                os.fsync(descriptor)
            if file_version(source.stat()) != file_version(before):
                raise EditConflict("源文件在保存时发生了变化。请刷新页面后重试。")
            staged.replace(source)
