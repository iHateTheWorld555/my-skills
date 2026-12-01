from __future__ import annotations

import json
import multiprocessing
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from fastapi.testclient import TestClient

from review_dashboard.app import create_app
from review_dashboard.config import ConfigError, parse_board
from review_dashboard.edit import FieldEdit, write_field


@pytest.fixture
def review_board(tmp_path):
    configs = tmp_path / "configs"
    configs.mkdir()
    source = tmp_path / "records.jsonl"
    demo = Path("data/review-demo.jsonl").read_text()
    source.write_text(demo + '{"case_id":"demo-02","step":200,"model":"系统乙","text":"另一条"}\n')
    config = yaml.safe_load(Path("configs/review-demo.yaml").read_text())
    config["data_files"][0]["path"] = str(source)
    (configs / "demo.yaml").write_text(yaml.safe_dump(config, allow_unicode=True))
    legacy = {"name": "旧看板", "data_files": config["data_files"], "default_filter": "row_id = 6"}
    (configs / "legacy.yaml").write_text(yaml.safe_dump(legacy, allow_unicode=True))
    with TestClient(create_app(configs, tmp_path / "cache")) as client:
        yield client, source, config["name"]


def test_project_groups_existing_boards_remain_selectable(review_board):
    client, _, name = review_board
    html = client.get("list", params={"board": name}).text
    assert '<optgroup label="看板示例">' in html
    assert html.index("</optgroup>") < html.index('<option value="旧看板"')
    assert client.get("list", params={"board": "旧看板"}).status_code == 200


def test_grouped_rows_and_variants(review_board):
    client, _, name = review_board
    listing = client.get("list", params={"board": name, "size": 1}).text
    assert "共 2 组样本" in listing
    assert listing.count('class="rid"') == 1
    assert "波形与播放" in listing
    detail = client.get("detail", params={"board": name, "row": 3, "variant": 300}).text
    assert detail.count('class="variant-tab"') == 3
    assert detail.count('class="system-card"') == 2
    assert "系统甲 · 300 步" in detail and "系统乙 · 300 步" in detail
    assert "系统甲 · 100 步" not in detail and "系统乙 · 200 步" not in detail
    assert "第 1 / 2 条" in detail and "row=6" in detail
    assert detail.count('class="ws"') == 2


def test_structured_filters_preserve_old_where_and_default_filter(review_board):
    client, _, name = review_board
    filters = json.dumps([["step", "eq", "200"], ["model", "contains", "乙"]])
    params = {"board": name, "filters": filters, "where": "row_id < 6 OR row_id = 99"}
    html = client.get("list", params=params).text
    assert "共 1 组样本" in html
    assert "row=3" in html and "filters=" in html
    values = client.get("filter-values", params={"board": name, "field": "model"}).json()
    assert sorted(values) == sorted(["系统甲", "系统乙"])
    assert "共 1 行" in client.get("list", params={"board": "旧看板"}).text
    assert "共 7 行" in client.get("list", params={"board": "旧看板", "where": ""}).text
    params["filters"] = json.dumps([["model", "eq", "乙' OR true --"]])
    assert "共 0 组样本" in client.get("list", params=params).text


def test_write_controls_and_read_after_success(review_board):
    client, source, name = review_board
    before = source.read_bytes().splitlines(keepends=True)
    params = {"board": name, "row": 0}
    html = client.get("/代理/8011/detail", params=params).text
    for kind in ("text", "single", "multi"):
        assert f'data-kind="{kind}"' in html

    payload = {"board": name, "alias": "demo", "row": 0}
    for path, expected, value in (
        (["human_review-note"], "", "第一行\n第二行"),
        (["human_review-quality"], None, "可用"),
        (["human_review-tags"], [], ["发音", "停顿"]),
        (["meta", "score"], 0.79, 9007199254740993),
        (["text"], "系统甲 · 100 步", ""),
    ):
        response = client.post("/代理/8011/edit", json={
            **payload, "path": path, "expected": json.dumps(expected), "value": json.dumps(value),
        })
        assert response.status_code == 200, response.text

    after = source.read_bytes().splitlines(keepends=True)
    assert before[1:] == after[1:]
    record = json.loads(after[0])
    assert record["human_review-note"] == "第一行\n第二行"
    assert record["human_review-quality"] == "可用"
    assert record["human_review-tags"] == ["发音", "停顿"]
    original = client.get("field-value", params={**payload, "parts": '["meta","score"]'})
    assert original.json() == {"value": "9007199254740993"}
    assert "9007199254740993" in client.get("detail", params=params).text
    tag_filter = json.dumps([["human_review-tags[*]", "contains", "发"]])
    assert "共 1 组样本" in client.get("list", params={**params, "filters": tag_filter}).text


def test_edit_errors_leave_source_untouched(review_board):
    client, source, name = review_board
    before = source.read_bytes()
    payload = {
        "board": name, "alias": "demo", "row": 0,
        "path": ["human_review-quality"], "expected": "null", "value": '"可用"',
    }
    response = client.post("edit", json={**payload, "value": '"无效选项"'})
    assert response.status_code == 400 and "备选项" in response.json()["message"]
    response = client.post("edit", json={**payload, "expected": '"待复核"'})
    assert response.status_code == 409 and "刷新" in response.json()["message"]
    response = client.post("edit", json={**payload, "alias": "temp"})
    assert response.status_code == 404
    source.chmod(0o444)
    response = client.post("edit", json=payload)
    assert response.status_code == 400 and "权限" in response.json()["message"]
    assert source.read_bytes() == before


def test_write_uses_duckdb_row_number_and_preserves_other_bytes(tmp_path):
    source = tmp_path / "records.jsonl"
    before = b'  \r\n{ "key": ["original"] }\r\n\t\nnull\n{"key":2}'
    source.write_bytes(before)
    source.chmod(0o640)
    edit = FieldEdit(board="test", alias="main", row=2, path=["key"], expected="2", value="8")
    write_field(source, edit, None)
    assert source.read_bytes() == before.rsplit(b'\n', 1)[0] + b'\n{"key": 8}'
    assert source.stat().st_mode & 0o777 == 0o640


def test_failed_replace_preserves_original(tmp_path):
    source = tmp_path / "records.jsonl"
    original = b'{"key":0}\n'
    source.write_bytes(original)

    def fail_replace(staged: Path, target: Path) -> None:
        assert staged.read_bytes() == b'{"key": 1}\n' and target == source
        raise OSError("simulated interruption before rename")

    edit = FieldEdit(board="test", alias="main", row=0, path=["key"], expected="0", value="1")
    with patch("pathlib.Path.replace", fail_replace):
        with pytest.raises(OSError, match="simulated interruption"):
            write_field(source, edit, None)
    assert source.read_bytes() == original
    write_field(source, edit, None)
    assert json.loads(source.read_bytes()) == {"key": 1}


def test_concurrent_processes_merge_edits_to_one_row(tmp_path):
    source = tmp_path / "records.jsonl"
    original = {f"field_{index}": 0 for index in range(12)}
    source.write_text(json.dumps(original) + '\n{"untouched":true}\n')
    edits = [FieldEdit(board="test", alias="main", row=0, path=[key], expected="0", value="1")
             for key in original]
    with ProcessPoolExecutor(max_workers=4, mp_context=multiprocessing.get_context("spawn")) as pool:
        futures = [pool.submit(write_field, source, edit, None) for edit in edits]
        for future in futures:
            future.result(timeout=30)
    lines = source.read_bytes().splitlines()
    assert json.loads(lines[0]) == dict.fromkeys(original, 1)
    assert lines[1] == b'{"untouched":true}'


@pytest.mark.parametrize("value", [
    {"review_fields": {"human_review-q": {"type": "single"}}},
    {"review_fields": {"quality": {"type": "text"}}},
    {"review_group": {"case": "id", "variant": "step[*]", "system": "model"}},
])
def test_invalid_review_config(value):
    with pytest.raises(ConfigError):
        parse_board({"name": "x", "data_files": [{"alias": "main", "path": "demo.jsonl"}], **value})
