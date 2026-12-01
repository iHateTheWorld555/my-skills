"""测试 fixture：造小型样本文件。

object_rows 仿示例数据（顶层对象，含带连字符的字段名）
array_rows  仿"每行是数组"的形态（一行含 type=audio + type=text 两个对象）
"""

import json

import pytest

from review_dashboard.config import parse_board
from review_dashboard.data import BoardData

OBJECT_ROWS = [
    {
        "id": "a1",
        "audio_path": "/audio/a1.wav",
        "question": "第一题",
        "choices": ["甲", "乙"],
        "category": "Semantic Layer",
        "sub-category": "Content Analysis",
        "language": "en",
        "score": 3,
    },
    {
        "id": "a2",
        "audio_path": "/audio/a2.wav",
        "question": "第二题",
        "choices": ["丙"],
        "category": "Signal Layer",
        "sub-category": "Counting",
        "language": "zh",
        "score": 1,
    },
    {
        "id": "a3",
        "audio_path": "/audio/a3.wav",
        "question": "第三题",
        "choices": [],
        "category": "Semantic Layer",
        "sub-category": "Content Analysis",
        "language": "en",
        "score": 2,
    },
]

# a1 关到两条（一对多），a2 关到一条，a3 关不上（LEFT 语义）
REWARD_ROWS = [
    {"ref": "a1", "dim": "prosody", "pred": "A"},
    {"ref": "a1", "dim": "timbre", "pred": "B"},
    {"ref": "a2", "dim": "prosody", "pred": "A"},
    {"ref": "zzz", "dim": "prosody", "pred": "B"},
]

EXTRA_ROWS = [
    {"ref": "a1", "note": "n1"},
    {"ref": "a2", "note": "n2"},
]

ARRAY_ROWS = [
    [
        {"type": "audio", "source_path": "/audio/x1.wav", "duration": 1.5},
        {"type": "text", "content": "你好"},
    ],
    [
        {"type": "audio", "source_path": "/audio/x2.wav", "duration": 2.5},
    ],
    [
        {"type": "audio", "source_path": "/audio/x3.wav", "duration": 0.5},
        {"type": "text", "content": "再见"},
        {"type": "image", "source_path": "/img/x3.png"},
    ],
]


def write_jsonl(path, rows):
    path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )
    return str(path)


@pytest.fixture
def object_file(tmp_path):
    return write_jsonl(tmp_path / "objects.jsonl", OBJECT_ROWS)


@pytest.fixture
def reward_file(tmp_path):
    return write_jsonl(tmp_path / "reward.jsonl", REWARD_ROWS)


@pytest.fixture
def extra_file(tmp_path):
    return write_jsonl(tmp_path / "extra.jsonl", EXTRA_ROWS)


@pytest.fixture
def array_file(tmp_path):
    return write_jsonl(tmp_path / "arrays.jsonl", ARRAY_ROWS)


@pytest.fixture
def cache_dir(tmp_path):
    d = tmp_path / "cache"
    d.mkdir()
    return d


def make_board_data(cache_dir, raw):
    data = BoardData(parse_board(raw), cache_dir)
    data.ensure_ready()
    return data


@pytest.fixture
def simple_data(object_file, cache_dir):
    """单文件看板。"""
    data = make_board_data(
        cache_dir,
        {"name": "simple", "data_files": [{"alias": "obj", "path": object_file}]},
    )
    yield data
    data.close()


@pytest.fixture
def joined_data(object_file, reward_file, cache_dir):
    """一步关联的看板。"""
    data = make_board_data(
        cache_dir,
        {
            "name": "joined",
            "data_files": [
                {"alias": "obj", "path": object_file},
                {"alias": "reward", "path": reward_file},
            ],
            "joins": [
                {
                    "left_alias": "obj",
                    "left_field": "id",
                    "right_alias": "reward",
                    "right_field": "ref",
                    "result_alias": "obj_full",
                }
            ],
        },
    )
    yield data
    data.close()


@pytest.fixture
def array_data(array_file, cache_dir):
    """每行是数组的看板。"""
    data = make_board_data(
        cache_dir,
        {"name": "arrays", "data_files": [{"alias": "arr", "path": array_file}]},
    )
    yield data
    data.close()
