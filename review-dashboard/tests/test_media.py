import urllib.parse

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from review_dashboard.media import content_type, media_kind, resolve_path, router


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


@pytest.mark.parametrize(
    "name, expected",
    [
        ("a.wav", "audio/wav"),
        ("a.mp3", "audio/mpeg"),
        ("a.flac", "audio/flac"),
        ("a.ogg", "audio/ogg"),
        ("a.mp4", "video/mp4"),
        ("a.webm", "video/webm"),
        ("a.png", "image/png"),
        ("a.jpg", "image/jpeg"),
        ("a.jpeg", "image/jpeg"),
        ("a.gif", "image/gif"),
    ],
)
def test_content_type_per_extension(name, expected):
    assert content_type(name) == expected


def test_content_type_is_case_insensitive():
    assert content_type("A.WAV") == "audio/wav"


def test_unsupported_extension_has_no_content_type():
    assert content_type("a.xyz") is None
    assert content_type("noext") is None


@pytest.mark.parametrize(
    "name, kind",
    [("a.wav", "audio"), ("a.mp4", "video"), ("a.png", "image"), ("a.xyz", None)],
)
def test_media_kind(name, kind):
    assert media_kind(name) == kind


def test_serves_file_with_right_content_type(tmp_path, client):
    f = tmp_path / "t.wav"
    f.write_bytes(b"RIFF" + b"\0" * 100)
    r = client.get("/media", params={"path": str(f)})
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/wav"
    assert len(r.content) == 104


@pytest.mark.parametrize("ext, ctype", [("mp3", "audio/mpeg"), ("png", "image/png"), ("mp4", "video/mp4")])
def test_serves_each_kind(tmp_path, client, ext, ctype):
    f = tmp_path / f"t.{ext}"
    f.write_bytes(b"x" * 10)
    r = client.get("/media", params={"path": str(f)})
    assert r.status_code == 200
    assert r.headers["content-type"] == ctype


def test_chinese_path_is_served(tmp_path, client):
    f = tmp_path / "忙音-对话感_norm-6db.wav"
    f.write_bytes(b"x" * 50)
    r = client.get("/media", params={"path": str(f)})
    assert r.status_code == 200
    assert len(r.content) == 50


def test_chinese_path_survives_manual_urlencode(tmp_path, client):
    f = tmp_path / "音频 带空格.wav"
    f.write_bytes(b"y" * 20)
    r = client.get("/media?path=" + urllib.parse.quote(str(f), safe=""))
    assert r.status_code == 200
    assert len(r.content) == 20


def test_missing_file_is_404(tmp_path, client):
    r = client.get("/media", params={"path": str(tmp_path / "ghost.wav")})
    assert r.status_code == 404


def test_unsupported_extension_is_415(tmp_path, client):
    f = tmp_path / "t.xyz"
    f.write_bytes(b"x")
    r = client.get("/media", params={"path": str(f)})
    assert r.status_code == 415


def test_missing_path_param_is_422(client):
    assert client.get("/media").status_code == 422


def test_range_request_returns_206(tmp_path, client):
    f = tmp_path / "t.wav"
    f.write_bytes(bytes(range(256)))
    r = client.get("/media", params={"path": str(f)}, headers={"Range": "bytes=10-19"})
    assert r.status_code == 206
    assert len(r.content) == 10
    assert r.headers["content-range"] == "bytes 10-19/256"


def test_accept_ranges_advertised(tmp_path, client):
    f = tmp_path / "t.wav"
    f.write_bytes(b"x" * 10)
    r = client.get("/media", params={"path": str(f)})
    assert r.headers.get("accept-ranges") == "bytes"


def test_resolve_absolute_path(tmp_path):
    f = tmp_path / "a.wav"
    f.write_bytes(b"x")
    assert resolve_path(str(f)) == str(f)


def test_resolve_absolute_missing_is_none(tmp_path):
    assert resolve_path(str(tmp_path / "ghost.wav")) is None


def test_resolve_relative_against_roots(tmp_path):
    (tmp_path / "sub").mkdir()
    f = tmp_path / "sub" / "a.wav"
    f.write_bytes(b"x")
    assert resolve_path("a.wav", [str(tmp_path / "sub")]) == str(f)


def test_resolve_relative_tries_roots_in_order(tmp_path):
    for name in ("r1", "r2"):
        (tmp_path / name).mkdir()
    f = tmp_path / "r2" / "a.wav"
    f.write_bytes(b"x")
    roots = [str(tmp_path / "r1"), str(tmp_path / "r2")]
    assert resolve_path("a.wav", roots) == str(f)


def test_resolve_returns_none_for_unfindable_relative(tmp_path):
    assert resolve_path("nope.wav", [str(tmp_path)]) is None


def test_resolve_empty_path():
    assert resolve_path("") is None
