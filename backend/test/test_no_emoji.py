"""画面の文言とログに絵文字が残っていないことを確かめる。

利用者の目に触れる文言（frontend/src）とログ（backend/api、backend/tools、raspi）が対象。
テストやドキュメントは対象外。「★追加」のようなコメントの印（U+2605）も検出する。
"""
import re
from pathlib import Path

from backend import PROJECT_ROOT

TARGET_DIRS = ["frontend/src", "backend/api", "backend/tools", "raspi"]
SUFFIXES = {".py", ".vue", ".js", ".sh"}
SKIP_PARTS = {"node_modules", "__pycache__", ".venv", "dist"}

# 絵文字・記号（U+1F300〜U+1FAFF）、その他の記号・装飾記号（U+2600〜U+27BF）、⭐（U+2B50）
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿⭐]")


def _target_files():
	root = Path(PROJECT_ROOT)
	for d in TARGET_DIRS:
		for path in sorted((root / d).rglob("*")):
			if path.suffix in SUFFIXES and path.is_file() and not SKIP_PARTS & set(path.parts):
				yield path


def test_target_files_exist():
	assert any(_target_files())


def test_no_emoji_in_ui_and_logs():
	found = []
	root = Path(PROJECT_ROOT)
	for path in _target_files():
		for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
			if EMOJI.search(line):
				found.append(f"{path.relative_to(root)}:{lineno}: {line.strip()[:80]}")
	assert not found, "絵文字が残っている:\n" + "\n".join(found)


def test_pattern_detects_emoji_and_star():
	for s in ["❌ エラー", "✅ 成功", "💳 NFC", "📡", "🔧", "🚀", "★追加", "✕", "✓", "⭐"]:
		assert EMOJI.search(s), s
	for s in ["エラー", "※注意", "〜", "→", "・"]:
		assert not EMOJI.search(s), s
