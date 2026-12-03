import logging
import os
import requests
import time
import pprint

# .env は backend パッケージの import 時に読み込み済み

# 外部APIが応答しない場合に端末を待たせ続けないためのタイムアウト（秒）
HTTP_TIMEOUT = 10

# Calil API endpoints
CALIL_LIBRARY_ENDPOINT = "https://api.calil.jp/library"
CALIL_BOOK_ENDPOINT = "https://api.calil.jp/check"

logger = logging.getLogger("uvicorn.error")

MESSAGE_NO_API_KEY = "CALIL_API_KEY is not set (.env): library search and availability check are disabled"


def get_calil_api_key() -> str | None:
    """カーリルのアプリケーションキー。.env に CALIL_API_KEY がなければ、エラーをログに出して None。"""
    key = (os.getenv("CALIL_API_KEY") or "").strip()
    if not key:
        logger.error("[ERROR] %s", MESSAGE_NO_API_KEY)
        return None
    return key


def search_libraries(pref: str, limit: int = 1) -> list[dict]:
    api_key = get_calil_api_key()
    if api_key is None:
        return []
    headers = {}
    params = {
        'appkey': api_key,
        'pref': pref,
        'format': 'json',
        'limit': limit,
        'callback': ''
    }

    try:
        response = requests.get(CALIL_LIBRARY_ENDPOINT, headers=headers, params=params, timeout=HTTP_TIMEOUT)
        response.raise_for_status()
        json_data = response.json()
        return json_data
    except Exception as e:
        print(f"[ERROR] Library Search Failed: {e}")
        return []

def search_books(isbn: str, systemid: str) -> dict:
    api_key = get_calil_api_key()
    if api_key is None:
        return {"error": MESSAGE_NO_API_KEY}
    headers = {}
    clean_systemid = systemid.strip()

    params = {
        'appkey': api_key,
        'isbn': isbn,
        'systemid': clean_systemid,
        'format': 'json',
        'callback': 'no'
    }

    # ★修正: 絵文字(🔍)を削除しました
    print(f"[Calil] Searching: ISBN={isbn}, System={clean_systemid}")

    try:
        response = requests.get(CALIL_BOOK_ENDPOINT, headers=headers, params=params, timeout=HTTP_TIMEOUT)
        
        if not response.ok:
            # ★修正: 絵文字(😱, 📝)を削除しました
            print(f"[ERROR] API Error Status: {response.status_code}")
            print(f"[DEBUG] Response Body: {response.text}")
            return {"error": f"API Error {response.status_code}"}

        json_data = response.json()

        retry_count = 0
        while json_data.get('continue', 0) == 1 and retry_count < 10:
            # ★修正: 絵文字(⏳)を削除しました
            print(f"[Calil] Polling... ({retry_count + 1}/10)")
            time.sleep(2)
            
            polling_params = {
                'appkey': api_key,
                'session': json_data.get('session'),
                'format': 'json',
                'callback': 'no'
            }
            
            response = requests.get(CALIL_BOOK_ENDPOINT, headers=headers, params=polling_params, timeout=HTTP_TIMEOUT)
            response.raise_for_status()
            json_data = response.json()
            retry_count += 1
        
        # ★修正: 絵文字(✅)を削除しました
        print("[Calil] Search Completed!")
        return json_data

    except Exception as e:
        # ★修正: 絵文字(❌)を削除しました
        print(f"[ERROR] Calil Crash: {e}")
        return {"error": str(e)}

if __name__ == "__main__":
    print("Testing Calil...")
    pref = "東京都"
    libraries = search_libraries(pref, limit=3)
    pprint.pprint(libraries)