#!/usr/bin/env python3
"""关联体检：配 joins 之前先用它确认两个文件能不能关上、会不会一对多。

用法：
    .venv/bin/python tools/check_join.py 左文件 左字段 右文件 右字段

例：
    .venv/bin/python tools/check_join.py \
      /path/left.jsonl idx /path/validate_out.jsonl idx

只读两个文件的前若干行（默认 500），不建缓存、不改任何东西。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

SAMPLE_ROWS = 500


def read_head(path: str, limit: int) -> list:
    rows = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for i, line in enumerate(fh):
            if i >= limit:
                break
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                print(f"  ! 第 {i + 1} 行不是合法 JSON：{exc}")
    return rows


def field_value(row: object, field: str) -> object:
    """按字段路径取值，取法和看板一致（顶层名或 a.b.c）。"""
    cur = row
    for part in field.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def describe(label: str, path: str, field: str, values: list) -> int:
    kinds = Counter(type(v).__name__ for v in values)
    present = [v for v in values if v is not None]
    name = path.rsplit("/", 1)[-1]
    print(f"{label} {name} 的 {field}")
    print(f"     读了 {len(values)} 行，类型 {dict(kinds)}")
    print(f"     样例 {present[:3] if present else '（全是空）'}")
    missing = len(values) - len(present)
    if missing:
        print(f"     ! {missing}/{len(values)} 行取不到这个字段——字段名可能写错了")
    return missing


def _print_rows_to_check(left_values: list, right_counts: Counter) -> None:
    """报出可以直接填进 detail?row= 的行号。

    详情页的 row= 是行号（从 0 数），不是关联键的值。两者不一定相等
    （键是字符串时必然不等），所以这里直接把行号算好。
    """
    hit = next(
        (i for i, v in enumerate(left_values) if v is not None and str(v) in right_counts),
        None,
    )
    miss = next(
        (i for i, v in enumerate(left_values) if v is None or str(v) not in right_counts),
        None,
    )
    many = next(
        (
            i
            for i, v in enumerate(left_values)
            if v is not None and right_counts.get(str(v), 0) > 1
        ),
        None,
    )

    print()
    print("拿这些行号去验证（detail?board=看板名&row=行号，row 是行号不是键值）：")
    if hit is not None:
        print(f"  row={hit}  关得上（键值 {left_values[hit]!r}）"
              f"，详情页该出现关联文件的字段")
    if many is not None:
        print(f"  row={many}  一对多（键值 {left_values[many]!r} 对应"
              f" {right_counts[str(left_values[many])]} 条），详情页该并排多条")
    if miss is not None:
        shown = left_values[miss]
        print(f"  row={miss}  关不上（键值 {shown!r}），详情页该显示“无数据”")
    else:
        print("  （这一批行全都能关上，没有可以验证“无数据”的行）")


def main() -> int:
    parser = argparse.ArgumentParser(description="检查两个文件能不能按指定字段关联")
    parser.add_argument("left_path")
    parser.add_argument("left_field")
    parser.add_argument("right_path")
    parser.add_argument("right_field")
    parser.add_argument("--rows", type=int, default=SAMPLE_ROWS, help=f"每个文件读多少行（默认 {SAMPLE_ROWS}）")
    args = parser.parse_args()

    left = read_head(args.left_path, args.rows)
    right = read_head(args.right_path, args.rows)
    if not left or not right:
        print("有文件读不出内容，先确认路径对不对")
        return 1

    left_values = [field_value(r, args.left_field) for r in left]
    right_values = [field_value(r, args.right_field) for r in right]

    print()
    describe("左（主文件）", args.left_path, args.left_field, left_values)
    print()
    describe("右（关联目标）", args.right_path, args.right_field, right_values)
    print()

    # 看板把键值都转成文本比较，这里照做
    left_keys = {str(v) for v in left_values if v is not None}
    right_counts = Counter(str(v) for v in right_values if v is not None)
    overlap = left_keys & set(right_counts)

    print(f"键值重叠 {len(overlap)} 个"
          f"（左 {len(left_keys)} 个不同值，右 {len(right_counts)} 个不同值）")

    problems = []
    if not overlap:
        problems.append("一个都对不上。常见原因：两边字段名搞反了、字段名写错、值的形态不一致")
    else:
        matched = sum(1 for v in left_values if v is not None and str(v) in right_counts)
        print(f"左边 {matched}/{len(left_values)} 行能关到右边"
              f"（剩下的在详情页显示“无数据”，这是正常的 LEFT 语义）")

    left_kinds = {type(v).__name__ for v in left_values if v is not None}
    right_kinds = {type(v).__name__ for v in right_values if v is not None}
    if "float" in left_kinds or "float" in right_kinds:
        problems.append("有浮点键：0 和 0.0 转成文本后不相等，关联会全空。先把键规整成整数或字符串")
    elif left_kinds and right_kinds and left_kinds != right_kinds and overlap:
        # 只在确实关上了的时候说"不影响"，否则这句会把人往错方向带
        mixed = f"左边是 {'/'.join(sorted(left_kinds))}，右边是 {'/'.join(sorted(right_kinds))}"
        print(f"两边类型不同（{mixed}），但整数和字符串转文本后能对上，不影响")

    if not overlap and left_kinds and right_kinds:
        lsample = next((v for v in left_values if v is not None), None)
        rsample = next((v for v in right_values if v is not None), None)
        print(f"左边的值长这样 {lsample!r}，右边长这样 {rsample!r}"
              f"——形态上看它们是不是同一种东西？")

    one_to_many = sum(1 for c in right_counts.values() if c > 1)
    if one_to_many:
        biggest = max(right_counts.values())
        print(f"右边有 {one_to_many} 个键值重复，最多重复 {biggest} 次"
              f" → 详情页会并排显示多条，这是预期行为")

    if overlap:
        _print_rows_to_check(left_values, right_counts)

    print()
    if problems:
        print("需要处理：")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("可以照这两个字段写 joins。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
