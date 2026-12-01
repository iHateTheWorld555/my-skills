import re
import urllib.parse

import pytest
import yaml
from fastapi.testclient import TestClient

from review_dashboard.app import create_app

from .conftest import OBJECT_ROWS, write_jsonl

ABSOLUTE_LINK_RE = re.compile(r'(?:href|src|action)="/')


@pytest.fixture
def boards(tmp_path):
    """两个看板：simple（单文件）和 joined（一步关联）。"""
    obj = write_jsonl(tmp_path / "objects.jsonl", OBJECT_ROWS)
    reward = write_jsonl(
        tmp_path / "reward.jsonl",
        [
            {"ref": "a1", "dim": "prosody", "pred": "A"},
            {"ref": "a1", "dim": "timbre", "pred": "B"},
            {"ref": "a2", "dim": "prosody", "pred": "A"},
        ],
    )
    configs = tmp_path / "configs"
    configs.mkdir()
    (configs / "simple.yaml").write_text(
        yaml.safe_dump(
            {
                "name": "simple",
                "data_files": [{"alias": "obj", "path": obj}],
                "list_columns": ["id", "category", "sub-category"],
                "media_fields": {"audio_path": "audio"},
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    (configs / "joined.yaml").write_text(
        yaml.safe_dump(
            {
                "name": "joined",
                "data_files": [
                    {"alias": "obj", "path": obj},
                    {"alias": "reward", "path": reward},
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
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    return {"configs": configs, "cache": tmp_path / "cache", "reward": reward}


@pytest.fixture
def client(boards):
    app = create_app(boards["configs"], boards["cache"])
    with TestClient(app) as c:
        yield c


# ------------------------------------------------ 代理安全（两条铁规矩）


@pytest.mark.parametrize("url", ["list?board=simple", "detail?board=simple&row=0"])
def test_pages_have_no_absolute_links(client, url):
    html = client.get(url).text
    found = ABSOLUTE_LINK_RE.findall(html)
    assert not found, f"页面里有绝对路径链接，经代理会 404：{found}"


@pytest.mark.parametrize(
    "path",
    [
        "/proxy/8000/list?board=simple",
        "/some/deep/prefix/list?board=simple",
        "/proxy/8000/detail?board=simple&row=0",
    ],
)
def test_proxy_prefixed_paths_still_work(client, path):
    assert client.get(path).status_code == 200


def test_proxy_prefixed_media_works(client, tmp_path):
    f = tmp_path / "t.wav"
    f.write_bytes(b"x" * 20)
    r = client.get("/proxy/8000/media", params={"path": str(f)})
    assert r.status_code == 200
    assert len(r.content) == 20


def test_proxy_prefixed_static_works(client):
    assert client.get("/proxy/8000/static/app.css").status_code == 200


# ------------------------------------------------ 看板切换


def test_root_redirects_to_first_board(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"].startswith("list?board=")


def test_board_dropdown_lists_every_board(client):
    html = client.get("list?board=simple").text
    assert 'value="simple"' in html
    assert 'value="joined"' in html


def test_switching_board_changes_content(client):
    assert "reward" not in client.get("list?board=simple").text
    assert client.get("list?board=joined").status_code == 200


def test_unknown_board_is_404(client):
    assert client.get("list?board=ghost").status_code == 404


# ------------------------------------------------ 列表页


def test_list_shows_all_rows(client):
    html = client.get("list?board=simple").text
    assert "共 3 行" in html
    for row in OBJECT_ROWS:
        assert row["id"] in html


def test_list_uses_configured_columns(client):
    html = client.get("list?board=simple").text
    assert "<th>sub-category</th>" in html
    assert "<th>question</th>" not in html


def test_list_falls_back_to_first_columns(client):
    html = client.get("list?board=joined").text
    assert "<th>id</th>" in html


def test_where_filters_rows(client):
    html = client.get(
        "list", params={"board": "simple", "where": "json_extract_string(raw,'$.language') = 'zh'"}
    ).text
    assert "共 1 行" in html
    assert "a2" in html


def test_where_on_hyphenated_field(client):
    html = client.get(
        "list",
        params={"board": "simple", "where": "json_extract_string(raw,'$.sub-category') = 'Counting'"},
    ).text
    assert "共 1 行" in html


def test_bad_where_shows_error_not_500(client):
    r = client.get("list", params={"board": "simple", "where": "zzz === 1"})
    assert r.status_code == 200
    assert 'class="error"' in r.text
    assert "zzz === 1" in r.text


def test_sorting_changes_row_order(client):
    asc = client.get("list", params={"board": "simple", "sort": "score"}).text
    desc = client.get(
        "list", params={"board": "simple", "sort": "score", "dir": "desc"}
    ).text
    assert asc.index("a2") < asc.index("a1")
    assert desc.index("a1") < desc.index("a2")


def test_pagination_splits_rows(client):
    first = client.get("list", params={"board": "simple", "size": 2, "page": 1}).text
    assert "a1" in first and "a3" not in first
    second = client.get("list", params={"board": "simple", "size": 2, "page": 2}).text
    assert "a3" in second and "a1" not in second


def test_pager_links_carry_filter_state(client):
    html = client.get(
        "list", params={"board": "simple", "size": 1, "sort": "score", "dir": "desc"}
    ).text
    assert "sort=score" in html
    assert "dir=desc" in html


def test_bad_page_number_falls_back(client):
    assert client.get("list", params={"board": "simple", "page": "abc"}).status_code == 200


def test_filter_builder_field_dropdown_lists_fields(client):
    html = client.get("list?board=simple").text
    assert 'value="sub-category"' in html
    assert 'value="choices[*]"' in html


def test_empty_result_says_so(client):
    html = client.get(
        "list", params={"board": "simple", "where": "json_extract_string(raw,'$.id') = 'nope'"}
    ).text
    assert "没有符合条件的行" in html


# ------------------------------------------------ 详情页


def test_detail_shows_every_field(client):
    html = client.get("detail", params={"board": "simple", "row": 0}).text
    assert "第一题" in html
    assert "sub-category" in html
    assert "Content Analysis" in html


def test_detail_row_links_from_list(client):
    html = client.get("list?board=simple").text
    assert "detail?board=simple&amp;row=0" in html


def test_detail_missing_row_is_404(client):
    assert client.get("detail", params={"board": "simple", "row": 999}).status_code == 404


def test_detail_neighbors_links(client):
    html = client.get("detail", params={"board": "simple", "row": 1}).text
    assert 'id="nav-prev"' in html and "row=0" in html
    assert 'id="nav-next"' in html and "row=2" in html


def test_detail_first_row_has_no_prev(client):
    html = client.get("detail", params={"board": "simple", "row": 0}).text
    assert 'id="nav-prev"' not in html
    assert 'id="nav-next"' in html


def test_detail_last_row_has_no_next(client):
    html = client.get("detail", params={"board": "simple", "row": 2}).text
    assert 'id="nav-next"' not in html


def test_detail_neighbors_follow_filter(client):
    where = "json_extract_string(raw,'$.category') = 'Semantic Layer'"
    html = client.get("detail", params={"board": "simple", "row": 0, "where": where}).text
    assert "row=2" in html  # 跳过被筛掉的 a2
    assert "第 1 / 2 条" in html.replace("当前筛选下", "")


def test_detail_position_counter(client):
    html = client.get("detail", params={"board": "simple", "row": 1}).text
    assert "第 2 / 3 条" in html.replace("当前筛选下", "")


def test_arrow_key_script_is_present(client):
    html = client.get("detail", params={"board": "simple", "row": 0}).text
    assert "ArrowLeft" in html and "ArrowRight" in html


# ------------------------------------------------ 媒体渲染


def test_audio_field_renders_wavesurfer_container(client):
    html = client.get("detail", params={"board": "simple", "row": 0}).text
    assert 'class="ws"' in html
    assert "static/wavesurfer.min.js" in html


def test_audio_url_is_relative_and_encoded(client):
    html = client.get("detail", params={"board": "simple", "row": 0}).text
    assert 'data-url="media?path=%2Faudio%2Fa1.wav"' in html


def test_multiple_audio_fields_all_render(tmp_path):
    rows = [
        {
            "idx": 0,
            "prompt_audio": "/a/p.wav",
            "audio_1": "/a/1.wav",
            "audio_2": "/a/2.wav",
        }
    ]
    path = write_jsonl(tmp_path / "three.jsonl", rows)
    configs = tmp_path / "c"
    configs.mkdir()
    (configs / "b.yaml").write_text(
        yaml.safe_dump(
            {
                "name": "three",
                "data_files": [{"alias": "t", "path": path}],
                "media_fields": {
                    "prompt_audio": "audio",
                    "audio_1": "audio",
                    "audio_2": "audio",
                },
            }
        ),
        encoding="utf-8",
    )
    app = create_app(configs, tmp_path / "cache")
    with TestClient(app) as c:
        html = c.get("detail", params={"board": "three", "row": 0}).text
    assert html.count('class="ws"') == 3
    for name in ("p.wav", "1.wav", "2.wav"):
        assert urllib.parse.quote(f"/a/{name}", safe="") in html


def test_unsupported_extension_shows_path_text(tmp_path):
    path = write_jsonl(tmp_path / "x.jsonl", [{"idx": 0, "weird": "/data/thing.xyz"}])
    configs = tmp_path / "c"
    configs.mkdir()
    (configs / "b.yaml").write_text(
        yaml.safe_dump({"name": "x", "data_files": [{"alias": "t", "path": path}]}),
        encoding="utf-8",
    )
    app = create_app(configs, tmp_path / "cache")
    with TestClient(app) as c:
        html = c.get("detail", params={"board": "x", "row": 0}).text
    assert "/data/thing.xyz" in html
    assert 'class="ws"' not in html


def test_chinese_audio_path_is_encoded(tmp_path):
    path = write_jsonl(
        tmp_path / "zh.jsonl", [{"idx": 0, "audio": "/音频/忙音-对话感_norm-6db.wav"}]
    )
    configs = tmp_path / "c"
    configs.mkdir()
    (configs / "b.yaml").write_text(
        yaml.safe_dump(
            {
                "name": "zh",
                "data_files": [{"alias": "t", "path": path}],
                "media_fields": {"audio": "audio"},
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    app = create_app(configs, tmp_path / "cache")
    with TestClient(app) as c:
        html = c.get("detail", params={"board": "zh", "row": 0}).text
    assert urllib.parse.quote("/音频/忙音-对话感_norm-6db.wav", safe="") in html


# ------------------------------------------------ 关联并排


def test_linked_records_render_side_by_side(client):
    html = client.get("detail", params={"board": "joined", "row": 0}).text
    assert 'class="side-by-side"' in html
    assert html.count('class="linked"') == 2  # a1 关到两条
    assert "prosody" in html and "timbre" in html


def test_unmatched_row_shows_no_data(client):
    html = client.get("detail", params={"board": "joined", "row": 2}).text
    assert "无数据" in html


def test_join_group_has_a_title(client):
    html = client.get("detail", params={"board": "joined", "row": 0}).text
    assert "obj → reward" in html


# ------------------------------------------------ 临时关联


def test_temp_join_form_is_on_list_page(client):
    html = client.get("list?board=simple").text
    assert 'name="tj_path"' in html
    assert 'name="tj_left"' in html
    assert 'name="tj_right"' in html


def test_temp_join_adds_group_on_detail(client, boards):
    params = {
        "board": "simple",
        "row": 0,
        "tj_path": boards["reward"],
        "tj_left": "id",
        "tj_right": "ref",
    }
    html = client.get("detail", params=params).text
    assert "临时关联 reward.jsonl" in html
    assert html.count('class="linked"') == 2
    assert "prosody" in html


def test_temp_join_absent_without_all_three_params(client, boards):
    html = client.get(
        "detail", params={"board": "simple", "row": 0, "tj_path": boards["reward"]}
    ).text
    assert "临时关联" not in html


def test_temp_join_carried_through_links(client, boards):
    params = {
        "board": "simple",
        "tj_path": boards["reward"],
        "tj_left": "id",
        "tj_right": "ref",
        "size": 1,
    }
    html = client.get("list", params=params).text
    assert "tj_left=id" in html
    assert "tj_right=ref" in html


def test_temp_join_with_bad_path_shows_error(client):
    html = client.get(
        "list",
        params={"board": "simple", "tj_path": "/nope/ghost.jsonl", "tj_left": "id", "tj_right": "ref"},
    ).text
    assert 'class="error"' in html


# ------------------------------------------------ 刷新与静态资源


def test_refresh_redirects_back(client):
    r = client.post(
        "refresh", data={"board": "simple", "back": "list?board=simple"}, follow_redirects=False
    )
    assert r.status_code == 303
    assert r.headers["location"] == "list?board=simple"


def test_refresh_rejects_absolute_back_url(client):
    r = client.post(
        "refresh", data={"board": "simple", "back": "/evil"}, follow_redirects=False
    )
    assert r.headers["location"] != "/evil"


def test_refresh_picks_up_new_rows(client, boards, tmp_path):
    assert "共 3 行" in client.get("list?board=simple").text
    write_jsonl(tmp_path / "objects.jsonl", OBJECT_ROWS + [{"id": "a4", "category": "New"}])
    client.post("refresh", data={"board": "simple"}, follow_redirects=False)
    assert "共 4 行" in client.get("list?board=simple").text


def test_static_css_is_served(client):
    r = client.get("static/app.css")
    assert r.status_code == 200
    assert "text/css" in r.headers["content-type"]


def test_wavesurfer_is_served_locally(client):
    r = client.get("static/wavesurfer.min.js")
    assert r.status_code == 200
    assert b"WaveSurfer" in r.content


def test_error_page_is_chinese(client):
    r = client.get("list?board=ghost")
    assert r.status_code == 404
    assert "没有叫" in r.text


# ------------------------------------------------ 数组行看板


def test_array_row_board_renders(tmp_path):
    from .conftest import ARRAY_ROWS

    path = write_jsonl(tmp_path / "arr.jsonl", ARRAY_ROWS)
    configs = tmp_path / "c"
    configs.mkdir()
    (configs / "b.yaml").write_text(
        yaml.safe_dump({"name": "arr", "data_files": [{"alias": "a", "path": path}]}),
        encoding="utf-8",
    )
    app = create_app(configs, tmp_path / "cache")
    with TestClient(app) as c:
        listing = c.get("list?board=arr").text
        assert "共 3 行" in listing
        assert "整行内容" in listing
        detail = c.get("detail", params={"board": "arr", "row": 0}).text
        assert "你好" in detail
        assert 'class="ws"' in detail  # 数组里的 .wav 也渲染


def test_concurrent_requests_with_different_filters(client):
    """两个浏览器窗口各自筛选，互不影响（DuckDB 游标竞态回归测试）。"""
    import concurrent.futures as cf

    def fetch(language):
        html = client.get(
            "list",
            params={
                "board": "simple",
                "where": f"json_extract_string(raw,'$.language') = '{language}'",
            },
        ).text
        return language, re.search(r"共 (\d+) 行", html).group(1)

    wanted = {"en": "2", "zh": "1"}
    with cf.ThreadPoolExecutor(8) as pool:
        results = list(pool.map(fetch, ["en", "zh"] * 12))

    assert all(count == wanted[lang] for lang, count in results), results


def test_concurrent_detail_pages_show_the_right_row(client):
    import concurrent.futures as cf

    def fetch(row_id):
        html = client.get("detail", params={"board": "simple", "row": row_id}).text
        return row_id, OBJECT_ROWS[row_id]["id"] in html

    with cf.ThreadPoolExecutor(8) as pool:
        results = list(pool.map(fetch, [0, 1, 2] * 8))

    assert all(found for _, found in results), results


def test_declared_media_still_respects_extension(tmp_path):
    """配置把 .xyz 标成 audio 也不能内嵌——只显示路径原文。"""
    path = write_jsonl(
        tmp_path / "mixed.jsonl", [{"idx": 0, "good": "/a/x.wav", "bad": "/a/x.xyz"}]
    )
    configs = tmp_path / "c"
    configs.mkdir()
    (configs / "b.yaml").write_text(
        yaml.safe_dump(
            {
                "name": "mixed",
                "data_files": [{"alias": "m", "path": path}],
                "media_fields": {"good": "audio", "bad": "audio"},
            }
        ),
        encoding="utf-8",
    )
    app = create_app(configs, tmp_path / "cache")
    with TestClient(app) as c:
        html = c.get("detail", params={"board": "mixed", "row": 0}).text
    assert html.count('class="ws"') == 1, "只有 .wav 该出波形容器"
    assert "/a/x.xyz" in html, ".xyz 该显示路径原文"
    assert urllib.parse.quote("/a/x.xyz", safe="") not in html, ".xyz 不该发媒体请求"
    assert "内嵌不了" in html


def test_list_column_not_in_main_file_is_flagged(tmp_path):
    """列表页只显示主记录的字段。配置里误填关联目标的字段会整列空，表头要标出来。"""
    left = write_jsonl(tmp_path / "L.jsonl", [{"id": "i0", "txt": "题"}])
    right = write_jsonl(tmp_path / "R.jsonl", [{"id": "i0", "pred": "P0"}])
    configs = tmp_path / "c"
    configs.mkdir()
    (configs / "b.yaml").write_text(
        yaml.safe_dump(
            {
                "name": "flag",
                "data_files": [
                    {"alias": "L", "path": left},
                    {"alias": "R", "path": right},
                ],
                "joins": [
                    {
                        "left_alias": "L",
                        "left_field": "id",
                        "right_alias": "R",
                        "right_field": "id",
                        "result_alias": "j",
                    }
                ],
                "list_columns": ["id", "txt", "pred"],
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    app = create_app(configs, tmp_path / "cache")
    with TestClient(app) as c:
        html = c.get("list?board=flag").text
    assert "主文件里没这个字段" in html, "pred 是关联目标的字段，该标出来"
    assert html.count("主文件里没这个字段") == 1, "id 和 txt 是主文件的字段，不该标"
