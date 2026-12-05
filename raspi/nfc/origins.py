"""NFC サーバーが CORS で受け付けるオリジンを決める（NFC リーダーのライブラリなしで読み込め、テストできるよう分けている）。"""

from urllib.parse import urlsplit

DEFAULT_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "https://localhost:5173",
    "https://127.0.0.1:5173",
]


def origin_of(url):
    """URL のオリジン（scheme://host[:port]）。パスやクエリは除く。形がおかしければ None。"""
    parts = urlsplit((url or "").strip())
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}"


def allowed_origins(env):
    """
    1. NFC_ALLOWED_ORIGINS があれば、それ（カンマ区切り）
    2. なければ、SERVER_URL のオリジンと既定のオリジン
    3. どちらもなければ、既定のオリジンだけ
    """
    configured = (env.get("NFC_ALLOWED_ORIGINS") or "").strip()
    if configured:
        return [origin.strip() for origin in configured.split(",") if origin.strip()]
    origins = list(DEFAULT_ORIGINS)
    server_origin = origin_of(env.get("SERVER_URL"))
    if server_origin and server_origin not in origins:
        origins.insert(0, server_origin)
    return origins
