"""NFC サーバーの CORS の許可先の決め方（NFC リーダーのライブラリは要らない）。

実行: backend/.venv/bin/python -m pytest -q raspi/nfc/tests
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from origins import DEFAULT_ORIGINS, allowed_origins, origin_of  # noqa: E402


def test_nfc_allowed_origins_takes_priority():
    env = {
        "NFC_ALLOWED_ORIGINS": " http://192.168.50.1:5173 , http://10.0.0.5:5173 ,",
        "SERVER_URL": "http://192.168.1.10:5173",
    }
    assert allowed_origins(env) == ["http://192.168.50.1:5173", "http://10.0.0.5:5173"]


def test_server_url_origin_is_added_to_defaults():
    origins = allowed_origins({"SERVER_URL": "http://192.168.50.1:5173"})
    assert origins == ["http://192.168.50.1:5173", *DEFAULT_ORIGINS]


def test_server_url_with_path_query_and_trailing_slash():
    for url in [
        "http://192.168.50.1:5173/",
        "http://192.168.50.1:5173/?view=secondary",
        "http://192.168.50.1:5173/app/index.html#top",
        "  http://192.168.50.1:5173/  ",
    ]:
        assert allowed_origins({"SERVER_URL": url})[0] == "http://192.168.50.1:5173"


def test_server_url_without_port():
    assert origin_of("https://livraria.example.org/path") == "https://livraria.example.org"


def test_defaults_when_nothing_is_set():
    assert allowed_origins({}) == DEFAULT_ORIGINS
    assert allowed_origins({"NFC_ALLOWED_ORIGINS": "", "SERVER_URL": ""}) == DEFAULT_ORIGINS


def test_invalid_server_url_is_ignored():
    # スキームのない書き方は、オリジンにできないので使わない
    assert allowed_origins({"SERVER_URL": "192.168.50.1:5173/"}) == DEFAULT_ORIGINS
    assert allowed_origins({"SERVER_URL": "not a url"}) == DEFAULT_ORIGINS


def test_server_url_same_as_default_is_not_duplicated():
    assert allowed_origins({"SERVER_URL": "http://localhost:5173/"}) == DEFAULT_ORIGINS


def test_defaults_are_not_mutated():
    allowed_origins({"SERVER_URL": "http://192.168.50.1:5173"})
    assert "http://192.168.50.1:5173" not in DEFAULT_ORIGINS
