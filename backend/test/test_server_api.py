"""API の権限・入力検証・会話フローの検証（Firebase と LLM は差し替える）。"""

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage

import backend.api.datastore as datastore_module
import backend.api.routers.search as search_router
import backend.api.server as server_module
from backend import DATA_DIR
from backend.api.auth import get_current_user_id
from backend.api.datastore import DataStore
from backend.api.models import Personal


@pytest.fixture
def client(monkeypatch):
	for path in DATA_DIR.iterdir():
		path.unlink()
	store = DataStore()
	monkeypatch.setattr(server_module.server, "data_store", store)

	def fake_llm_chat(prompt_file, message, history, ai_insight=""):
		new_history = history + [HumanMessage(message), AIMessage(f"echo:{message}")]
		return f"echo:{message}", new_history, [], "neutral"

	monkeypatch.setattr(server_module, "llm_chat", fake_llm_chat)
	# ログアウトで始まる要約も差し替え、実際の Gemini を呼ばない
	monkeypatch.setattr(datastore_module, "summary_function", lambda *a, **k: "<summary>要約</summary>")
	current = {"uid": "alice"}
	server_module.app.dependency_overrides[get_current_user_id] = lambda: current["uid"]
	with TestClient(server_module.app) as test_client:
		test_client.store = store
		test_client.current = current
		for uid in ("alice", "bob"):
			store.create_user(uid, Personal(name=uid, gender="other", age=20))
		yield test_client
	server_module.app.dependency_overrides.clear()


def test_put_user_rejects_non_profile_fields(client):
	response = client.put("/users/alice", json={"active_session": "x", "ai_insights": "injected"})
	assert response.status_code == 422
	assert client.store.users["alice"].ai_insights == ""


def test_put_user_updates_profile(client):
	response = client.put("/users/alice", json={"personal": {"name": "アリス"}})
	assert response.status_code == 200
	assert client.store.users["alice"].personal.name == "アリス"
	assert client.store.users["alice"].personal.age == 20


def test_cannot_read_other_users_session(client):
	client.current["uid"] = "bob"
	bob_session = client.post("/sessions/new/messages", json={"message": "秘密"}).json()["session_id"]
	client.current["uid"] = "alice"
	assert client.get(f"/sessions/{bob_session}").status_code == 404
	assert client.post(f"/sessions/{bob_session}/messages", json={"message": "hi"}).status_code == 404


def test_chat_continues_session_and_restarts_after_close(client):
	first = client.post("/sessions/new/messages", json={"message": "1"}).json()["session_id"]
	second = client.post(f"/sessions/{first}/messages", json={"message": "2"}).json()["session_id"]
	assert first == second
	assert len(client.store.get_history(first)) == 4

	assert client.post("/users/alice/logout").status_code == 200
	# クローズ済みセッションに送ると新しいセッションが始まる
	third = client.post(f"/sessions/{first}/messages", json={"message": "3"}).json()["session_id"]
	assert third != first
	assert len(client.store.get_history(first)) == 4


def test_unknown_mode_is_rejected(client):
	assert client.post("/sessions/new/messages?mode=librarian", json={"message": "hi"}).status_code == 400


def _nfc_auth(client, headers=None):
	return client.post("/nfc/auth", json={"nfc_id": "CARD1"}, headers=headers or {})


@pytest.fixture
def nfc_card(client, monkeypatch):
	client.store.register_nfc("CARD1", "alice")
	monkeypatch.setattr(server_module.auth, "create_custom_token", lambda uid: b"token-" + uid.encode())
	return client


@pytest.mark.parametrize("headers", [None, {"X-Device-Key": "anything"}])
def test_nfc_auth_without_device_key_skips_check(nfc_card, monkeypatch, headers):
	"""LIVRARIA_DEVICE_KEY が空なら、端末共有キーを確認せずに通す（ヘッダーの有無・値は問わない）。"""
	monkeypatch.setenv("LIVRARIA_DEVICE_KEY", "")
	response = _nfc_auth(nfc_card, headers)
	assert response.status_code == 200
	assert response.json() == {"custom_token": "token-alice", "user_id": "alice"}

	monkeypatch.delenv("LIVRARIA_DEVICE_KEY", raising=False)
	assert _nfc_auth(nfc_card, headers).status_code == 200


def test_nfc_auth_with_matching_device_key(nfc_card, monkeypatch):
	monkeypatch.setenv("LIVRARIA_DEVICE_KEY", "kiosk-secret")
	response = _nfc_auth(nfc_card, {"X-Device-Key": "kiosk-secret"})
	assert response.status_code == 200
	assert response.json() == {"custom_token": "token-alice", "user_id": "alice"}


@pytest.mark.parametrize("headers", [None, {"X-Device-Key": ""}, {"X-Device-Key": "wrong"}])
def test_nfc_auth_with_wrong_device_key_is_forbidden(nfc_card, monkeypatch, headers):
	monkeypatch.setenv("LIVRARIA_DEVICE_KEY", "kiosk-secret")
	assert _nfc_auth(nfc_card, headers).status_code == 403


def test_nfc_auth_unknown_card_is_404_without_device_key(nfc_card, monkeypatch):
	monkeypatch.delenv("LIVRARIA_DEVICE_KEY", raising=False)
	response = nfc_card.post("/nfc/auth", json={"nfc_id": "UNKNOWN"})
	assert response.status_code == 404


@pytest.mark.parametrize("key, warned", [("", True), ("kiosk-secret", False)])
def test_startup_warns_once_when_device_key_is_empty(monkeypatch, caplog, key, warned):
	monkeypatch.setenv("LIVRARIA_DEVICE_KEY", key)
	monkeypatch.setattr(server_module.server, "data_store", DataStore())
	with caplog.at_level("WARNING", logger="uvicorn.error"):
		with TestClient(server_module.app):
			pass
	messages = [r.getMessage() for r in caplog.records if "LIVRARIA_DEVICE_KEY is not set" in r.getMessage()]
	assert len(messages) == (1 if warned else 0)
	if warned:
		assert "NFC login can be called from any device" in messages[0]


def test_semantic_search_uses_extracted_keywords(client, monkeypatch):
	monkeypatch.setattr(search_router, "llm_summary", lambda *a, **k: "宇宙 SF\n")
	monkeypatch.setattr(search_router, "search_books_random", lambda keywords: [{"keywords": keywords}])
	response = client.get("/books/search", params={"q": "宇宙の話が読みたい", "semantic": "true"})
	assert response.json() == [{"keywords": ["宇宙", "SF"]}]


@pytest.mark.parametrize("requested, expected", [(2000, 2000), (5000, 2000), (0, 1), (50, 50)])
def test_library_search_limit_allows_whole_prefecture(client, monkeypatch, requested, expected):
	"""図書館の選択肢をシステム単位で作るため、県内の全館（分館を含む）を取れるようにする。"""
	calls = []
	monkeypatch.setattr(search_router, "search_libraries", lambda pref, limit: calls.append((pref, limit)) or [])
	assert client.get("/search/libraries", params={"pref": "東京都", "limit": requested}).status_code == 200
	assert calls == [("東京都", expected)]


def test_calil_without_api_key_logs_clear_error(monkeypatch, caplog):
	"""CALIL_API_KEY がなければ、カーリルを呼ばず、設定されていないことが分かるエラーをログに出す。"""
	from backend.search import calil
	monkeypatch.delenv("CALIL_API_KEY", raising=False)
	monkeypatch.setattr(calil.requests, "get", lambda *a, **k: pytest.fail("Calil should not be called"))

	with caplog.at_level("ERROR", logger="uvicorn.error"):
		assert calil.search_libraries("東京都", 10) == []
		assert calil.search_books("9784101010014", "Tokyo_Pref") == {"error": calil.MESSAGE_NO_API_KEY}

	errors = [r.getMessage() for r in caplog.records if r.levelname == "ERROR"]
	assert len(errors) == 2 and all("CALIL_API_KEY is not set" in m for m in errors)
	assert not hasattr(calil, "DEMO_API_KEY")


def test_calil_uses_api_key_from_env(monkeypatch):
	from backend.search import calil
	monkeypatch.setenv("CALIL_API_KEY", " my-key ")
	sent = []

	class _Response:
		ok = True

		def raise_for_status(self):
			pass

		def json(self):
			return {"continue": 0, "books": {}}

	monkeypatch.setattr(calil.requests, "get", lambda url, headers=None, params=None, timeout=None: sent.append(params) or _Response())
	calil.search_libraries("東京都", 10)
	calil.search_books("9784101010014", "Tokyo_Pref")
	assert [p["appkey"] for p in sent] == ["my-key", "my-key"]


def test_cors_does_not_allow_arbitrary_origin(client):
	response = client.options(
		"/users/alice",
		headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
	)
	assert "access-control-allow-origin" not in response.headers


def test_university_search_without_appid_is_503(client, monkeypatch):
	monkeypatch.delenv("CINII_APPID", raising=False)
	assert client.get("/search/university/books", params={"q": "Python"}).status_code == 503
	assert client.get("/search/university/books").status_code == 400
