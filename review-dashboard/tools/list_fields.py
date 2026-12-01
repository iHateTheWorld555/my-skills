#!/usr/bin/env python3
"""列出一个数据文件里有哪些字段，写 YAML 之前先看一眼。

用法：
    .venv/bin/python tools/list_fields.py 文件路径 [更多文件...]

输出的字段名可以直接填进 YAML 的 left_field / right_field / list_columns /
featured_fields / media_fields，也可以填进页面的筛选和排序。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from review_dashboard.data import DISCOVERY_SAMPLE_ROWS, discover_fields  # noqa: E402
from review_dashboard.media import media_kind  # noqa: E402


def read_head(path: str, limit: int) -> list[str]:
    lines = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for i, line in enumerate(fh):
            if i >= limit:
                break
            lines.append(line)
    return lines


def first_value(lines: list[str], label: str) -> object:
    """取第一行里这个字段的值，用来展示样例和猜媒体类型。"""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        cur = row
        for part in label.split("."):
            if part.endswith("[*]"):
                return None
            if not isinstance(cur, dict):
                return None
            cur = cur.get(part)
        return cur
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="列出数据文件里的字段")
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--rows", type=int, default=DISCOVERY_SAMPLE_ROWS,
                        help=f"读多少行来发现字段（默认 {DISCOVERY_SAMPLE_ROWS}）")
    args = parser.parse_args()

    for path in args.paths:
        if not Path(path).is_file():
            print(f"\n{path}\n  文件不存在")
            continue
        lines = read_head(path, args.rows)
        fields = discover_fields(lines)
        print(f"\n{path}")
        print(f"  读前 {len(lines)} 行，发现 {len(fields)} 个字段：")
        for field in fields:
            value = first_value(lines, field.label)
            note = ""
            if isinstance(value, str) and media_kind(value):
                note = f"  ← {media_kind(value)}，可在 media_fields 里声明"
            elif field.is_multi:
                note = "  ← 数组里的字段，取出来是列表"
            sample = ""
            if value is not None and not isinstance(value, (dict, list)):
                text = str(value).replace("\n", " ")
                sample = f" = {text[:48]}" + ("…" if len(text) > 48 else "")
            print(f"    {field.label}{sample}{note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
