import pytest
import yaml

from review_dashboard.config import ConfigError, load_board, load_boards, parse_board

FULL = {
    "name": "demo-board",
    "data_files": [
        {"alias": "left", "path": "/data/left.jsonl"},
        {"alias": "aux", "path": "/data/validate_out.jsonl"},
    ],
    "joins": [
        {
            "left_alias": "left",
            "left_field": "idx",
            "right_alias": "aux",
            "right_field": "idx",
            "result_alias": "joined",
        }
    ],
    "media_fields": {"prompt_audio": "audio", "audio_1": "audio"},
    "list_columns": ["idx", "infer_text"],
    "featured_fields": ["ratings"],
    "media_roots": ["/data"],
    "default_filter": "idx > 3",
}


def test_full_config_parses_every_field():
    board = parse_board(FULL, source_path="/configs/demo.yaml")
    assert board.name == "demo-board"
    assert [f.alias for f in board.data_files] == ["left", "aux"]
    assert board.data_files[0].path == "/data/left.jsonl"
    assert board.main_alias == "left"
    assert len(board.joins) == 1
    join = board.joins[0]
    assert (join.left_alias, join.left_field) == ("left", "idx")
    assert (join.right_alias, join.right_field) == ("aux", "idx")
    assert join.result_alias == "joined"
    assert board.media_fields == {"prompt_audio": "audio", "audio_1": "audio"}
    assert board.list_columns == ["idx", "infer_text"]
    assert board.featured_fields == ["ratings"]
    assert board.media_roots == ["/data"]
    assert board.default_filter == "idx > 3"
    assert board.source_path == "/configs/demo.yaml"


def test_minimal_config_defaults_are_empty():
    board = parse_board({"name": "m", "data_files": [{"alias": "a", "path": "/x.jsonl"}]})
    assert board.joins == []
    assert board.media_fields == {}
    assert board.list_columns == []
    assert board.featured_fields == []
    assert board.default_filter == ""


def test_file_by_alias():
    board = parse_board(FULL)
    assert board.file_by_alias("aux").path == "/data/validate_out.jsonl"
    assert board.file_by_alias("nope") is None


@pytest.mark.parametrize(
    "raw, expected",
    [
        ({"data_files": [{"alias": "a", "path": "/x"}]}, "name"),
        ({"name": "n"}, "data_files"),
        ({"name": "n", "data_files": []}, "data_files"),
        ({"name": "n", "data_files": [{"alias": "a"}]}, "path"),
        ({"name": "n", "data_files": [{"path": "/x"}]}, "alias"),
    ],
)
def test_missing_required_fields_report_the_field_name(raw, expected):
    with pytest.raises(ConfigError, match=expected):
        parse_board(raw)


def test_duplicate_alias_is_rejected():
    raw = {
        "name": "n",
        "data_files": [{"alias": "a", "path": "/x"}, {"alias": "a", "path": "/y"}],
    }
    with pytest.raises(ConfigError, match="重复"):
        parse_board(raw)


def test_bad_alias_characters_are_rejected():
    raw = {"name": "n", "data_files": [{"alias": "a-b", "path": "/x"}]}
    with pytest.raises(ConfigError, match="不合法"):
        parse_board(raw)


def test_join_referencing_unknown_alias_is_rejected():
    raw = {
        "name": "n",
        "data_files": [{"alias": "a", "path": "/x"}],
        "joins": [
            {
                "left_alias": "a",
                "left_field": "id",
                "right_alias": "ghost",
                "right_field": "id",
                "result_alias": "r",
            }
        ],
    }
    with pytest.raises(ConfigError, match="ghost"):
        parse_board(raw)


def test_second_join_can_reference_first_result():
    raw = {
        "name": "n",
        "data_files": [
            {"alias": "a", "path": "/x"},
            {"alias": "b", "path": "/y"},
            {"alias": "c", "path": "/z"},
        ],
        "joins": [
            {
                "left_alias": "a",
                "left_field": "id",
                "right_alias": "b",
                "right_field": "id",
                "result_alias": "ab",
            },
            {
                "left_alias": "ab",
                "left_field": "id",
                "right_alias": "c",
                "right_field": "id",
                "result_alias": "abc",
            },
        ],
    }
    board = parse_board(raw)
    assert [j.result_alias for j in board.joins] == ["ab", "abc"]


def test_join_result_alias_may_not_collide():
    raw = {
        "name": "n",
        "data_files": [{"alias": "a", "path": "/x"}, {"alias": "b", "path": "/y"}],
        "joins": [
            {
                "left_alias": "a",
                "left_field": "id",
                "right_alias": "b",
                "right_field": "id",
                "result_alias": "b",
            }
        ],
    }
    with pytest.raises(ConfigError, match="冲突"):
        parse_board(raw)


def test_unknown_media_kind_is_rejected():
    raw = {
        "name": "n",
        "data_files": [{"alias": "a", "path": "/x"}],
        "media_fields": {"f": "hologram"},
    }
    with pytest.raises(ConfigError, match="不支持"):
        parse_board(raw)


def test_load_board_reads_yaml(tmp_path):
    p = tmp_path / "b.yaml"
    p.write_text(yaml.safe_dump(FULL, allow_unicode=True), encoding="utf-8")
    board = load_board(p)
    assert board.name == "demo-board"
    assert board.source_path == str(p)


def test_load_board_reports_bad_yaml(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("name: [unclosed\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="YAML"):
        load_board(p)


def test_load_board_error_mentions_filename(tmp_path):
    p = tmp_path / "broken.yaml"
    p.write_text("name: n\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="broken.yaml"):
        load_board(p)


def test_load_boards_sorts_by_name(tmp_path):
    for fname, name in [("z.yaml", "alpha"), ("a.yaml", "zulu")]:
        (tmp_path / fname).write_text(
            yaml.safe_dump({"name": name, "data_files": [{"alias": "a", "path": "/x"}]}),
            encoding="utf-8",
        )
    assert [b.name for b in load_boards(tmp_path)] == ["alpha", "zulu"]


def test_load_boards_rejects_duplicate_board_names(tmp_path):
    for fname in ("one.yaml", "two.yaml"):
        (tmp_path / fname).write_text(
            yaml.safe_dump({"name": "same", "data_files": [{"alias": "a", "path": "/x"}]}),
            encoding="utf-8",
        )
    with pytest.raises(ConfigError, match="重复"):
        load_boards(tmp_path)


def test_load_boards_needs_a_real_directory(tmp_path):
    with pytest.raises(ConfigError, match="不存在"):
        load_boards(tmp_path / "ghost")


def test_load_boards_rejects_empty_directory(tmp_path):
    with pytest.raises(ConfigError, match="没有"):
        load_boards(tmp_path)


@pytest.mark.parametrize("role", ["left_field", "right_field"])
def test_wildcard_join_key_is_rejected(role):
    """关联键用通配路径会让 DuckDB 报看不懂的类型错误，在配置阶段就拦住。"""
    join = {
        "left_alias": "a",
        "left_field": "id",
        "right_alias": "b",
        "right_field": "id",
        "result_alias": "r",
    }
    join[role] = "[*].uid"
    raw = {
        "name": "n",
        "data_files": [{"alias": "a", "path": "/x"}, {"alias": "b", "path": "/y"}],
        "joins": [join],
    }
    with pytest.raises(ConfigError, match="通配路径"):
        parse_board(raw)


def test_nested_join_key_is_allowed():
    raw = {
        "name": "n",
        "data_files": [{"alias": "a", "path": "/x"}, {"alias": "b", "path": "/y"}],
        "joins": [
            {
                "left_alias": "a",
                "left_field": "meta.uid",
                "right_alias": "b",
                "right_field": "uid",
                "result_alias": "r",
            }
        ],
    }
    assert parse_board(raw).joins[0].left_field == "meta.uid"
