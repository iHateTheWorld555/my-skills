import json

import pytest

from review_dashboard.config import parse_board
from review_dashboard.data import (
    BoardData,
    DataError,
    TempJoin,
    discover_fields,
    field_expr,
    quote_ident,
    read_opts,
    scalar_expr,
)

from .conftest import ARRAY_ROWS, OBJECT_ROWS, write_jsonl

# ------------------------------------------------ 字段发现


def test_discovers_top_level_object_fields(object_file):
    labels = {f.label for f in discover_fields(open(object_file).readlines())}
    assert {"id", "question", "category", "language", "score"} <= labels


def test_discovers_hyphenated_field_name(object_file):
    labels = {f.label for f in discover_fields(open(object_file).readlines())}
    assert "sub-category" in labels


def test_discovers_wildcard_paths_in_array_rows(array_file):
    fields = discover_fields(open(array_file).readlines())
    labels = {f.label for f in fields}
    assert "[*].source_path" in labels
    assert "[*].type" in labels
    assert "[*].duration" in labels
    assert "[*].content" in labels


def test_array_paths_are_marked_multi(array_file):
    fields = {f.label: f for f in discover_fields(open(array_file).readlines())}
    assert fields["[*].source_path"].is_multi
    assert fields["[*].duration"].is_multi


def test_scalar_array_field_becomes_wildcard(object_file):
    labels = {f.label for f in discover_fields(open(object_file).readlines())}
    assert "choices[*]" in labels


def test_discovers_nested_object_path():
    line = json.dumps({"ratings": {"prosody": {"score": 0.5}}})
    labels = {f.label for f in discover_fields([line])}
    assert "ratings.prosody.score" in labels


def test_discovery_takes_union_across_rows():
    lines = [json.dumps({"a": 1}), json.dumps({"b": 2})]
    assert {f.label for f in discover_fields(lines)} == {"a", "b"}


def test_discovery_skips_malformed_lines():
    lines = ["{bad json", json.dumps({"a": 1}), "", "\n"]
    assert [f.label for f in discover_fields(lines)] == ["a"]


def test_board_data_exposes_discovered_fields(simple_data):
    assert "sub-category" in {f.label for f in simple_data.main_fields()}


def test_unknown_alias_for_fields_is_rejected(simple_data):
    with pytest.raises(DataError, match="未知"):
        simple_data.fields("ghost")


# ------------------------------------------------ 字段表达式直接可用于 SQL


def test_field_expressions_run_in_sql(simple_data):
    for field in simple_data.main_fields():
        simple_data.con.execute(f"SELECT {field.expr} FROM obj LIMIT 1").fetchall()


def test_hyphenated_field_expression_returns_values(simple_data):
    rows = simple_data.con.execute(
        f"SELECT {scalar_expr('sub-category')} FROM obj ORDER BY row_id"
    ).fetchall()
    assert [r[0] for r in rows] == ["Content Analysis", "Counting", "Content Analysis"]


def test_wildcard_expression_returns_list(array_data):
    rows = array_data.con.execute(
        f"SELECT {field_expr('[*].source_path')} FROM arr ORDER BY row_id"
    ).fetchall()
    assert len(rows[0][0]) == 1
    assert len(rows[2][0]) == 2  # 第三行有 audio + image 两个 source_path


def test_quote_ident_escapes_embedded_quotes():
    assert quote_ident('a"b') == '"a""b"'


def test_field_expr_rejects_nothing_but_quotes_safely():
    expr = scalar_expr("it's")
    assert "''" in expr


# ------------------------------------------------ 建表


def test_row_id_matches_file_order(tmp_path, cache_dir):
    rows = [{"n": i} for i in range(300)]
    path = write_jsonl(tmp_path / "ordered.jsonl", rows)
    data = BoardData(
        parse_board({"name": "o", "data_files": [{"alias": "t", "path": path}]}), cache_dir
    )
    data.ensure_ready()
    bad = data.con.execute(
        f"SELECT count(*) FROM t WHERE CAST({scalar_expr('n')} AS BIGINT) "
        "IS DISTINCT FROM row_id"
    ).fetchone()[0]
    assert bad == 0
    data.close()


def test_array_rows_are_stored_whole(array_data):
    raw = array_data.con.execute("SELECT raw FROM arr ORDER BY row_id LIMIT 1").fetchone()[0]
    assert json.loads(raw) == ARRAY_ROWS[0]


def test_object_rows_are_stored_whole(simple_data):
    raw = simple_data.con.execute("SELECT raw FROM obj ORDER BY row_id LIMIT 1").fetchone()[0]
    assert json.loads(raw) == OBJECT_ROWS[0]


def test_cache_file_is_created(simple_data):
    assert simple_data.db_path.exists()


def test_cache_is_reused_when_source_unchanged(object_file, cache_dir):
    raw = {"name": "reuse", "data_files": [{"alias": "obj", "path": object_file}]}
    first = BoardData(parse_board(raw), cache_dir)
    first.ensure_ready()
    mtime = first.db_path.stat().st_mtime_ns
    first.close()

    second = BoardData(parse_board(raw), cache_dir)
    second.ensure_ready()
    assert second.db_path.stat().st_mtime_ns == mtime
    second.close()


def test_cache_rebuilds_when_source_is_newer(tmp_path, object_file, cache_dir):
    import os
    import time

    raw = {"name": "rebuild", "data_files": [{"alias": "obj", "path": object_file}]}
    first = BoardData(parse_board(raw), cache_dir)
    first.ensure_ready()
    assert first.query().total == 3
    first.close()

    time.sleep(0.01)
    write_jsonl(tmp_path / "objects.jsonl", OBJECT_ROWS + [{"id": "a4"}])
    os.utime(object_file, (time.time() + 10, time.time() + 10))

    second = BoardData(parse_board(raw), cache_dir)
    second.ensure_ready()
    assert second.query().total == 4
    second.close()


def test_refresh_rebuilds_cache(tmp_path, object_file, cache_dir):
    raw = {"name": "refresh", "data_files": [{"alias": "obj", "path": object_file}]}
    data = BoardData(parse_board(raw), cache_dir)
    data.ensure_ready()
    assert data.query().total == 3
    write_jsonl(tmp_path / "objects.jsonl", OBJECT_ROWS[:2])
    data.refresh()
    assert data.query().total == 2
    data.close()


def test_missing_data_file_is_reported(tmp_path, cache_dir):
    data = BoardData(
        parse_board(
            {"name": "m", "data_files": [{"alias": "t", "path": str(tmp_path / "ghost.jsonl")}]}
        ),
        cache_dir,
    )
    with pytest.raises(DataError, match="不存在"):
        data.ensure_ready()


# ------------------------------------------------ 关联


def test_left_join_keeps_unmatched_rows(joined_data):
    page = joined_data.query()
    assert page.total == 3  # a3 关不上也在


def test_unmatched_row_has_empty_join(joined_data):
    rows = {r["row_id"]: r for r in joined_data.query().rows}
    assert rows[2]["reward_ids"] is None  # a3


def test_one_to_many_collects_all_targets(joined_data):
    rows = {r["row_id"]: r for r in joined_data.query().rows}
    assert len(rows[0]["reward_ids"]) == 2  # a1 → prosody + timbre
    assert len(rows[1]["reward_ids"]) == 1  # a2


def test_join_row_ids_point_at_real_rows(joined_data):
    rows = {r["row_id"]: r for r in joined_data.query().rows}
    linked = joined_data.rows_by_ids("reward", list(rows[0]["reward_ids"]))
    refs = [json.loads(r["raw"])["ref"] for r in linked]
    assert refs == ["a1", "a1"]


def test_rows_by_ids_with_empty_list(joined_data):
    assert joined_data.rows_by_ids("reward", []) == []


def test_two_step_join_chains(object_file, reward_file, extra_file, cache_dir):
    data = BoardData(
        parse_board(
            {
                "name": "chain",
                "data_files": [
                    {"alias": "obj", "path": object_file},
                    {"alias": "reward", "path": reward_file},
                    {"alias": "extra", "path": extra_file},
                ],
                "joins": [
                    {
                        "left_alias": "obj",
                        "left_field": "id",
                        "right_alias": "reward",
                        "right_field": "ref",
                        "result_alias": "step1",
                    },
                    {
                        "left_alias": "step1",
                        "left_field": "id",
                        "right_alias": "extra",
                        "right_field": "ref",
                        "result_alias": "step2",
                    },
                ],
            }
        ),
        cache_dir,
    )
    data.ensure_ready()
    rows = {r["row_id"]: r for r in data.query().rows}
    assert len(rows[0]["reward_ids"]) == 2
    assert len(rows[0]["extra_ids"]) == 1
    assert rows[2]["reward_ids"] is None and rows[2]["extra_ids"] is None
    assert data.join_aliases() == ["reward_ids", "extra_ids"]
    data.close()


def test_temporary_join_adds_column_for_one_query(simple_data, reward_file):
    assert "temp_ids" not in simple_data.query().rows[0]
    temp = TempJoin(path=reward_file, left_field="id", right_field="ref")
    rows = {r["row_id"]: r for r in simple_data.query(temp_join=temp).rows}
    assert len(rows[0]["temp_ids"]) == 2  # a1 → 两条
    assert len(rows[1]["temp_ids"]) == 1
    assert rows[2]["temp_ids"] is None    # a3 关不上
    # 下一次不带参数就没有这一列
    assert "temp_ids" not in simple_data.query().rows[0]


def test_temporary_join_target_rows_are_readable(simple_data, reward_file):
    temp = TempJoin(path=reward_file, left_field="id", right_field="ref")
    rows = {r["row_id"]: r for r in simple_data.query(temp_join=temp).rows}
    linked = simple_data.temp_rows_by_ids(temp, list(rows[0]["temp_ids"]))
    assert [json.loads(r["raw"])["dim"] for r in linked] == ["prosody", "timbre"]


def test_temporary_join_stacks_on_configured_join(joined_data, extra_file):
    temp = TempJoin(path=extra_file, left_field="id", right_field="ref")
    rows = {r["row_id"]: r for r in joined_data.query(temp_join=temp).rows}
    assert len(rows[0]["reward_ids"]) == 2   # 配置里的关联还在
    assert len(rows[0]["temp_ids"]) == 1     # 临时关联也生效


def test_temporary_join_with_missing_file_reports_error(simple_data, tmp_path):
    temp = TempJoin(path=str(tmp_path / "ghost.jsonl"), left_field="id", right_field="ref")
    with pytest.raises(DataError):
        simple_data.query(temp_join=temp)


def test_temporary_join_affects_detail_and_neighbors(simple_data, reward_file):
    temp = TempJoin(path=reward_file, left_field="id", right_field="ref")
    row = simple_data.row_by_id(0, temp_join=temp)
    assert len(row["temp_ids"]) == 2
    assert simple_data.neighbors(1, temp_join=temp) == (0, 2, 2)


def test_temp_rows_by_ids_with_empty_list(simple_data, reward_file):
    temp = TempJoin(path=reward_file, left_field="id", right_field="ref")
    assert simple_data.temp_rows_by_ids(temp, []) == []


# ------------------------------------------------ 筛选 / 排序 / 分页


def test_where_filters_rows(simple_data):
    page = simple_data.query(where=f"{scalar_expr('category')} = 'Semantic Layer'")
    assert page.total == 2
    assert [r["row_id"] for r in page.rows] == [0, 2]


def test_where_on_hyphenated_field(simple_data):
    page = simple_data.query(where=f"{scalar_expr('sub-category')} = 'Counting'")
    assert page.total == 1


def test_where_like(simple_data):
    page = simple_data.query(where=f"{scalar_expr('language')} LIKE '%en%'")
    assert page.total == 2


def test_empty_where_returns_everything(simple_data):
    assert simple_data.query(where="   ").total == 3


def test_bad_where_raises_with_message(simple_data):
    with pytest.raises(DataError) as exc:
        simple_data.query(where="zzz === 1")
    assert "zzz === 1" in str(exc.value)


def test_pagination_totals_and_page_contents(tmp_path, cache_dir):
    path = write_jsonl(tmp_path / "many.jsonl", [{"n": i} for i in range(120)])
    data = BoardData(
        parse_board({"name": "many", "data_files": [{"alias": "t", "path": path}]}), cache_dir
    )
    data.ensure_ready()
    first = data.query(page=1, page_size=50)
    assert first.total == 120
    assert len(first.rows) == 50
    assert first.page_count == 3
    last = data.query(page=3, page_size=50)
    assert len(last.rows) == 20
    assert [r["row_id"] for r in last.rows][:2] == [100, 101]
    beyond = data.query(page=9, page_size=50)
    assert beyond.rows == []
    assert beyond.total == 120
    data.close()


def test_page_below_one_is_clamped(simple_data):
    assert simple_data.query(page=0).page == 1


def test_sort_ascending_and_descending(simple_data):
    asc = simple_data.query(sort="score")
    desc = simple_data.query(sort="score", descending=True)
    assert [json.loads(r["raw"])["score"] for r in asc.rows] == [1, 2, 3]
    assert [json.loads(r["raw"])["score"] for r in desc.rows] == [3, 2, 1]


def test_default_sort_is_row_id(simple_data):
    assert [r["row_id"] for r in simple_data.query().rows] == [0, 1, 2]
    assert [r["row_id"] for r in simple_data.query(descending=True).rows] == [2, 1, 0]


def test_sort_with_filter_and_pagination(simple_data):
    page = simple_data.query(
        where=f"{scalar_expr('category')} = 'Semantic Layer'",
        sort="score",
        descending=True,
        page_size=1,
    )
    assert page.total == 2
    assert json.loads(page.rows[0]["raw"])["score"] == 3


# ------------------------------------------------ 取单行与上下条


def test_row_by_id(simple_data):
    row = simple_data.row_by_id(1)
    assert json.loads(row["raw"])["id"] == "a2"


def test_row_by_id_missing(simple_data):
    assert simple_data.row_by_id(999) is None


def test_neighbors_in_default_order(simple_data):
    assert simple_data.neighbors(1) == (0, 2, 2)


def test_neighbors_at_the_edges(simple_data):
    prev_id, next_id, position = simple_data.neighbors(0)
    assert prev_id is None and next_id == 1 and position == 1
    prev_id, next_id, position = simple_data.neighbors(2)
    assert prev_id == 1 and next_id is None and position == 3


def test_neighbors_follow_sort(simple_data):
    # score 升序是 a2(1), a3(2), a1(3)；a3 的邻居应是 a2 和 a1
    assert simple_data.neighbors(2, sort="score") == (1, 0, 2)


def test_neighbors_respect_filter(simple_data):
    where = f"{scalar_expr('category')} = 'Semantic Layer'"
    assert simple_data.neighbors(0, where=where) == (None, 2, 1)


def test_neighbors_for_row_outside_filter(simple_data):
    where = f"{scalar_expr('category')} = 'Semantic Layer'"
    assert simple_data.neighbors(1, where=where) == (None, None, None)


# ------------------------------------------------ 并发（DuckDB 连接不是线程安全的）


def test_concurrent_queries_do_not_mix_results(tmp_path, cache_dir):
    """并发查询各拿各的结果。

    回归测试：早先版本共用同一个连接游标，并发请求会互相读到对方的行，
    甚至报 KeyError: 'row_id'。
    """
    import concurrent.futures as cf

    rows = [{"n": i, "tag": "even" if i % 2 == 0 else "odd"} for i in range(200)]
    path = write_jsonl(tmp_path / "conc.jsonl", rows)
    data = BoardData(
        parse_board({"name": "conc", "data_files": [{"alias": "t", "path": path}]}), cache_dir
    )
    data.ensure_ready()

    def run(tag):
        return tag, data.query(where=f"{scalar_expr('tag')} = '{tag}'").total

    tags = ["even", "odd"] * 16
    with cf.ThreadPoolExecutor(8) as pool:
        results = list(pool.map(run, tags))

    assert all(total == 100 for _, total in results), results
    data.close()


def test_concurrent_row_fetches_return_the_right_row(tmp_path, cache_dir):
    import concurrent.futures as cf

    path = write_jsonl(tmp_path / "rows.jsonl", [{"n": i} for i in range(100)])
    data = BoardData(
        parse_board({"name": "rows", "data_files": [{"alias": "t", "path": path}]}), cache_dir
    )
    data.ensure_ready()

    def run(row_id):
        row = data.row_by_id(row_id)
        return row_id, json.loads(row["raw"])["n"]

    with cf.ThreadPoolExecutor(8) as pool:
        results = list(pool.map(run, list(range(100)) * 2))

    assert all(row_id == n for row_id, n in results)
    data.close()


# ------------------------------------------------ 单文件启动：顶层数组 vs JSONL


def test_read_opts_distinguishes_top_level_array_from_jsonl(tmp_path):
    top = tmp_path / "top.json"
    top.write_text('[{"a": 1}, {"a": 2}]', encoding="utf-8")
    pretty = tmp_path / "pretty.json"
    pretty.write_text('[\n  {"a": 1},\n  {"a": 2}\n]', encoding="utf-8")
    rows_of_arrays = tmp_path / "rows.jsonl"
    rows_of_arrays.write_text("[1, 2]\n[3, 4]\n", encoding="utf-8")
    rows_of_objects = tmp_path / "rows.jsonl.json"
    rows_of_objects.write_text('{"a": 1}\n{"a": 2}\n', encoding="utf-8")

    assert "format='array'" in read_opts(str(top))
    assert "format='array'" in read_opts(str(pretty))
    assert "newline_delimited" in read_opts(str(rows_of_arrays))
    assert "newline_delimited" in read_opts(str(rows_of_objects))


def test_top_level_array_becomes_one_row_per_element(tmp_path, cache_dir):
    source = tmp_path / "data.json"
    source.write_text('[{"a": 1}, {"a": 2}]', encoding="utf-8")
    board = parse_board({"name": "one-file", "data_files": [{"alias": "main", "path": str(source)}]})
    data = BoardData(board, cache_dir)
    data.ensure_ready()
    assert [json.loads(row["raw"]) for row in data.query().rows] == [{"a": 1}, {"a": 2}]
    data.close()
