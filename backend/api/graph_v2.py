"""会話グラフ v2: 司書のレファレンスインタビューの流れをグラフの構造にしたもの。

LIVRARIA_GRAPH=v2 のときに llm_chat から呼ばれる（既定は v1）。設計は SilverBullet の
Notes/LiVraria/Graph-Redesign を参照。

    START ┬→ understand ──────┬→ route ┬→ interview ──────────────────────→ END
          └→ interview_draft ─┘        ├→ search → select ────────────────→ END
                                       ├→ crd ┬→ plan → search → select ──→ END
                                       │      └→ search → select ────────→ END（手がかり0件）
                                       └→ answer ─────────────────────────→ END

- understand と interview_draft（聞き取りの下書き）は並列に動き、両方が終わってから route で合流する。
  下書きは前のターンのプロフィールで作り、聞き取りに回ったときだけ使う（それ以外は捨てる）

- understand / plan / select は構造化出力（pydantic）。interview / answer は文章
- understand が検索キーワードも作る。レファ協を引くとき（うろ覚えのタイトル、調べ物）だけ、
  手がかりを見て plan がキーワードを作り直す。手がかりが0件なら plan を飛ばし、understand のキーワードで検索する
- route / crd / search はコードだけで動く（挙動を説明でき、再現できる）
- 失敗したときのやり直しはノード単位で行う。グラフ全体はやり直さない
- 429 はノードでは握りつぶさず llm_chat_v2 まで上げ、混雑の定型文を返す
"""

import json
import logging
import operator
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, List, Literal, Optional, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, ValidationError

from backend import PROMPTS_DIR
from backend.api import llm as llm_module
from backend.api import llm_usage
from backend.api.llm_usage import is_rate_limit_error
from backend.api.trace_store import TraceStep, current_turn
from backend.search import crd

logger = logging.getLogger("uvicorn.error")

PROMPTS_V2_DIR = Path(PROMPTS_DIR, "v2")

# 各 LLM ノードの出力枠。思考で出力枠を使い切らないよう、文章を返すノードは余裕を持たせる
MAX_TOKENS = {"understand": 1536, "plan": 512, "select": 2048, "interview": 1024, "interview_draft": 1024, "answer": 1024}
EMPTY_RETRIES = 1           # 文章を返すノードが空応答だったときのやり直し回数
SELECT_RETRIES = 1          # 選書の構造化出力が読み取れなかったときのやり直し回数
HISTORY_TURNS_FOR_LLM = 12  # LLM に渡す直近の履歴のメッセージ数
HISTORY_CHARS_FOR_LLM = 300 # 履歴の1メッセージあたりの最大文字数
MAX_QUERIES = 4
MAX_WORDS_PER_QUERY = 2
SEARCH_COUNT_PER_QUERY = 10
CANDIDATE_LIMIT = 20
ENOUGH_CANDIDATES = 10      # 全組の AND 検索でこれだけ集まれば、0件だった組の OR 検索のやり直しを省く
CAPTION_MIN_CHARS = 30      # これより短い内容紹介は「内容紹介なし」として優先度を下げる
MAX_PICKS = 3
OTHER_CANDIDATES_LIMIT = 6  # 選書の3冊のほかに見せる候補の数（枠も理由もなし）
CRD_HINT_LIMIT = 3
PROFILE_LIST_LIMIT = 8
PROFILE_TEXT_LIMIT = 40
# 形式（formats）として意味のない一般的な語。「本」が入ると、検索キーワードに「本」が混ざるので捨てる
GENERIC_FORMATS = frozenset({"本", "書籍", "図書", "書物", "ブック", "ほん"})

INTENTS = ("chit_chat", "need_more", "ready", "ask_book", "refine", "lookup_title")
SEARCH_INTENTS = ("ready", "refine", "lookup_title")
SLOTS = ("ど真ん中", "少し外す", "意外な1冊")

MESSAGE_NO_CANDIDATES = "ごめんなさい、今の条件では本が見つかりませんでした。言葉を変えて、もう少し教えていただけますか。"
MESSAGE_NO_PICKS = "ごめんなさい、ぴったりの本を選べませんでした。条件を少し変えて、一緒に探してみませんか。"


# ---------------------------------------------------------------------------
# データ構造
# ---------------------------------------------------------------------------

class ReadingProfile(BaseModel):
	"""読書プロフィール。項目は増やしすぎない（抽出が不安定になるため）。"""
	interests: List[str] = Field(default_factory=list, description="興味のあるテーマや題材（名詞）")
	mood: str = Field("", description="今の気分や状況")
	purpose: Literal["楽しみ", "学び", "調べ物", "贈り物", "不明"] = Field("不明", description="読む目的")
	reader: Literal["自分", "子ども", "ほかの人"] = Field("自分", description="誰が読むか")
	level: Literal["入門", "普通", "専門", "不明"] = Field("不明", description="内容の水準")
	avoid: List[str] = Field(default_factory=list, description="避けたいもの")
	mentioned_books: List[str] = Field(default_factory=list, description="会話に出た本")
	formats: List[str] = Field(default_factory=list, description="本の形式（絵本、写真集、エッセイ、小説、図鑑、詩集、漫画、新書など）")


class SearchQuery(BaseModel):
	keywords: List[str] = Field(description="1〜2語の名詞")


class UnderstandOutput(BaseModel):
	profile: ReadingProfile = Field(description="更新後の読書プロフィール（すべての項目）")
	intent: Literal["chit_chat", "need_more", "ready", "ask_book", "refine", "lookup_title"] = Field(description="今回の発言の意図")
	queries: List[SearchQuery] = Field(default_factory=list, description="検索キーワードの組（2〜4組）。探さない意図なら空")


class PlanOutput(BaseModel):
	queries: List[SearchQuery] = Field(description="検索キーワードの組（2〜4組）")


class Pick(BaseModel):
	id: int = Field(description="候補の番号")
	slot: str = Field(description="枠: ど真ん中 / 少し外す / 意外な1冊")
	reason: str = Field(description="選んだ理由（60字以内）")


class SelectOutput(BaseModel):
	picks: List[Pick] = Field(default_factory=list, description="選んだ本（最大3冊。0冊でもよい）")
	response: str = Field("", description="利用者への紹介の言葉（140字以内）")


class V2State(TypedDict, total=False):
	message: str                 # 今回の利用者の発言
	messages: List[BaseMessage]  # 表示用テキストの履歴（今回の発言は含まない）
	user_context: str            # ニックネームや AI Insights
	profile: dict
	last_picks: List[dict]
	intent: str
	route: str
	crd_hints: List[dict]
	queries: List[List[str]]
	candidates: List[dict]
	picks: List[dict]
	others: List[dict]           # 選書の3冊のほかの候補（最大 OTHER_CANDIDATES_LIMIT 冊。枠も理由もなし）
	interview_draft: str         # 聞き取りの下書き（understand と並列に、前のターンのプロフィールで作る）
	response_text: str
	expression: str
	# 通ったノード（表情の決定とトレース用）。understand と interview_draft が同じステップで書くので、
	# 上書きではなく連結する reducer を付ける（付けないと LangGraph が同時更新のエラーにする）
	path: Annotated[List[str], operator.add]


class _Options:
	"""LLM の呼び出しに使う設定（llm_chat の引数から作る）。"""

	def __init__(self, backend: Optional[str], temperature: float):
		self.backend = backend
		self.temperature = temperature


# ---------------------------------------------------------------------------
# 補助関数
# ---------------------------------------------------------------------------

NICKNAME_PATTERN = re.compile(r"ニックネーム[:：]\s*(.+?)(?:さん)?(?:（|\(|$)", re.MULTILINE)
INSIGHTS_MARKER = "## AI Insights"
USER_INFO_HEADER = "## ユーザー情報"


def nickname_of(user_context: str) -> str:
	"""利用者の情報（server._build_user_context の文）からニックネームを取り出す。なければ ""。"""
	match = NICKNAME_PATTERN.search(user_context or "")
	return match.group(1).strip() if match else ""


def insights_of(user_context: str) -> str:
	"""利用者の情報から AI Insights（過去の会話から学習した傾向）の本文を取り出す。なければ ""。

	_build_user_context は、会員情報があれば「## ユーザー情報」の後に「## AI Insights …」の節を置き、
	会員情報がなければ AI Insights の本文だけを渡す。
	"""
	text = (user_context or "").strip()
	if INSIGHTS_MARKER in text:
		section = text.split(INSIGHTS_MARKER, 1)[1]
		return section.split("\n", 1)[1].strip() if "\n" in section else ""
	if text.startswith(USER_INFO_HEADER):
		return ""
	return text


NICKNAME_RECENT_TURNS = 2  # 直近この回数の司書の発言に名前があれば、このターンは名前を渡さない
NICKNAME_LINE_PATTERN = re.compile(r"^ニックネーム[:：].*(?:\n|$)", re.MULTILINE)


def persona_text(nickname: str = "", mid_conversation: bool = False) -> str:
	"""人格・口調の指示。

	ニックネームは、渡されたターンだけ「1回だけ呼びかけてよい」と足す（呼ぶかどうかはコードが nickname_for_turn で決める。
	LLM に「ときどき」と頼んでも守られず、毎回呼んでいたため）。会話の途中なら、あいさつを繰り返さないよう足す。
	"""
	text = Path(PROMPTS_V2_DIR, "persona.md").read_text(encoding="utf-8").strip()
	if nickname:
		text += f"\n- 利用者のニックネームは「{nickname}」さん。このターンの発言で1回だけ、自然に「{nickname}さん」と呼びかけてよい（2回以上は呼ばない）"
	if mid_conversation:
		text += "\n- 会話の途中なので、あいさつ（こんにちは、こんばんは など）はしない"
	return text


def load_v2_prompt(name: str, nickname: str = "", mid_conversation: bool = False, **values: str) -> str:
	"""prompts/v2/<name>.md を読み、{{key}} を値で置き換える。{{persona}} には persona_text(...) を入れる。"""
	text = Path(PROMPTS_V2_DIR, f"{name}.md").read_text(encoding="utf-8")
	if "{{persona}}" in text:
		values.setdefault("persona", persona_text(nickname, mid_conversation))
	for key, value in values.items():
		text = text.replace("{{" + key + "}}", value)
	return text


def _librarian_texts(messages: List[BaseMessage]) -> List[str]:
	"""履歴のうち、司書（AI）の表示用の発言。"""
	texts = []
	for msg in messages or []:
		if isinstance(msg, AIMessage):
			text = llm_module.extract_user_visible_text(msg.content)
			if text:
				texts.append(text)
	return texts


def is_mid_conversation(messages: List[BaseMessage]) -> bool:
	"""履歴に司書の発言が1つ以上あれば、会話の途中（あいさつは済んでいる）。"""
	return bool(_librarian_texts(messages))


def nickname_for_turn(user_context: str, messages: List[BaseMessage]) -> str:
	"""このターンの発話ノードに渡すニックネーム。直前の2回の司書の発言のどちらかに名前があれば "" にする。"""
	nickname = nickname_of(user_context)
	if not nickname:
		return ""
	recent = _librarian_texts(messages)[-NICKNAME_RECENT_TURNS:]
	if any(nickname in text for text in recent):
		return ""
	return nickname


def context_without_nickname(user_context: str) -> str:
	"""利用者の情報からニックネームの行を除く。

	server._build_user_context の行には「会話の中で親しみを込めて呼びかけてください」とあり、そのまま渡すと
	毎回名前を呼ぶ。名前は persona_text でだけ（呼んでよいターンだけ）渡す。
	"""
	return NICKNAME_LINE_PATTERN.sub("", user_context or "")


def speaking_prompt(name: str, state: dict, **values: str) -> str:
	"""利用者に話す発話ノード（interview / select / answer）のシステム指示。

	ニックネームを渡すか、あいさつを控えるかは、プロンプトではなくコードで決める。
	"""
	messages = state.get("messages") or []
	user_context = state.get("user_context", "")
	return load_v2_prompt(
		name,
		nickname=nickname_for_turn(user_context, messages),
		mid_conversation=is_mid_conversation(messages),
		user_context=user_context_text(context_without_nickname(user_context)),
		**values,
	)


def _clean_list(values: Any, limit: int = PROFILE_LIST_LIMIT) -> List[str]:
	result: List[str] = []
	if isinstance(values, str):
		values = [values]  # 文字列が1つだけ来たときに、1文字ずつに分けない
	for value in values or []:
		text = str(value).strip()[:PROFILE_TEXT_LIMIT]
		if text and text not in result:
			result.append(text)
	return result[:limit]


def normalize_profile(data: Any) -> ReadingProfile:
	"""保存されていた dict などから ReadingProfile を作る。不正な値は既定値にする。"""
	if isinstance(data, ReadingProfile):
		raw = data.model_dump()
	elif isinstance(data, dict):
		raw = dict(data)
	else:
		raw = {}
	defaults = ReadingProfile()
	cleaned = {
		"interests": _clean_list(raw.get("interests")),
		"mood": str(raw.get("mood") or "").strip()[:PROFILE_TEXT_LIMIT],
		"avoid": _clean_list(raw.get("avoid")),
		"mentioned_books": _clean_list(raw.get("mentioned_books")),
		"formats": [f for f in _clean_list(raw.get("formats")) if f not in GENERIC_FORMATS],
	}
	for key in ("purpose", "reader", "level"):
		value = raw.get(key)
		try:
			ReadingProfile(**{key: value})
			cleaned[key] = value
		except (ValidationError, TypeError):
			cleaned[key] = getattr(defaults, key)
	return ReadingProfile(**cleaned)


def profile_text(profile: ReadingProfile) -> str:
	return json.dumps(profile.model_dump(), ensure_ascii=False, indent=1)


def user_context_text(user_context: str) -> str:
	return f"## 利用者について\n\n{user_context.strip()}" if user_context and user_context.strip() else ""


def has_search_material(profile: ReadingProfile, intent: str) -> bool:
	"""検索に使える手がかりがプロフィールにあるか。"""
	if intent == "lookup_title":
		return bool(profile.mentioned_books or profile.interests)
	return bool(profile.interests or profile.mentioned_books or profile.mood or profile.formats)


def needs_crd(intent: str, profile: ReadingProfile) -> bool:
	"""レファ協を引いてから検索方針を立てるか。うろ覚えのタイトル探しと、目的が調べ物のときだけ。"""
	if intent == "lookup_title":
		return True
	return intent in ("ready", "refine") and profile.purpose == "調べ物"


def decide_route(intent: str, profile: ReadingProfile, last_picks: List[dict],
	             queries: Optional[List[List[str]]] = None, has_insights: bool = False) -> str:
	"""意図とプロフィールの埋まり具合から次のノードを決める（"interview" / "search" / "crd" / "answer"）。

	"search" は understand のキーワードでそのまま検索する。"crd" はレファ協 → plan を通ってから検索する。
	ready でプロフィールが空でも、AI Insights があり、understand がそこからキーワードを作れていれば探す
	（プロフィールが空なら、キーワードはプロフィールからの補完ではなく LLM が作ったもの）。
	"""
	if intent == "ask_book":
		return "answer" if last_picks else "interview"
	if intent in SEARCH_INTENTS and has_search_material(profile, intent):
		return "crd" if needs_crd(intent, profile) else "search"
	if intent == "ready" and has_insights and queries:
		return "crd" if needs_crd(intent, profile) else "search"
	return "interview"


def _transcript(messages: List[BaseMessage]) -> str:
	lines = []
	for msg in messages[-HISTORY_TURNS_FOR_LLM:]:
		speaker = "利用者" if isinstance(msg, HumanMessage) else "司書"
		text = llm_module.extract_user_visible_text(msg.content)[:HISTORY_CHARS_FOR_LLM]
		if text:
			lines.append(f"{speaker}: {text}")
	return "\n".join(lines) or "（なし）"


def _chat_messages(system_prompt: str, history: List[BaseMessage], message: str) -> List[BaseMessage]:
	"""文章を返すノード用: システム指示 + 直近の履歴 + 今回の発言。"""
	recent = []
	for msg in history[-HISTORY_TURNS_FOR_LLM:]:
		text = llm_module.extract_user_visible_text(msg.content)[:HISTORY_CHARS_FOR_LLM]
		if not text:
			continue
		recent.append(HumanMessage(content=text) if isinstance(msg, HumanMessage) else AIMessage(content=text))
	return [SystemMessage(content=system_prompt), *recent, HumanMessage(content=message)]


def _book_label(book: dict) -> str:
	authors = book.get("authors") or []
	author = authors[0] if authors else "不明"
	return f"『{book.get('title') or '不明'}』 - {author}"


def _picks_text(picks: List[dict]) -> str:
	if not picks:
		return "（なし）"
	lines = []
	for i, book in enumerate(picks, 1):
		lines.append(f"{i}. {_book_label(book)}")
		if book.get("recommendation_slot"):
			lines.append(f"   枠: {book['recommendation_slot']}")
		if book.get("recommendation_reason"):
			lines.append(f"   紹介した理由: {book['recommendation_reason']}")
		caption = llm_module.clean_caption(book.get("itemCaption"), limit=400)
		if caption:
			lines.append(f"   内容: {caption}")
	return "\n".join(lines)


def _crd_hints_text(hints: List[dict]) -> str:
	if not hints:
		return "（なし）"
	lines = []
	for hint in hints:
		parts = [f"- 相談: {hint.get('question') or '（不明）'}"]
		if hint.get("keywords"):
			parts.append(f"  キーワード: {'、'.join(hint['keywords'])}")
		if hint.get("ndc"):
			parts.append(f"  NDC: {'、'.join(hint['ndc'])}")
		if hint.get("process"):
			parts.append(f"  探し方: {hint['process']}")
		lines.append("\n".join(parts))
	return "\n".join(lines)


def _caption_length(book: dict) -> int:
	return len(llm_module.clean_caption(book.get("itemCaption"), limit=10_000))


def _book_key(book: dict) -> str:
	isbn = str(book.get("isbn") or "").strip()
	if isbn:
		return f"isbn:{isbn}"
	authors = book.get("authors") or []
	return f"title:{book.get('title') or ''}/{authors[0] if authors else ''}"


def _public_book(candidate: dict) -> dict:
	"""フロントに返す本の dict（v1 と同じ楽天の項目）。候補の内部用の項目は除く。"""
	return {k: v for k, v in candidate.items() if k not in ("candidate_id", "source")}


def _usage(message: Any) -> Optional[dict]:
	usage = getattr(message, "usage_metadata", None)
	return dict(usage) if usage else None


_trace_lock = threading.Lock()  # 並列のノードが同じターンに書き足すため


def _trace_step(node: str, started: datetime, *, attempt: int = 0, ai_text: Optional[str] = None,
	            results: Optional[List[dict]] = None, usage: Optional[dict] = None,
	            error: Optional[BaseException] = None) -> None:
	"""ノード1回分の処理をトレースに記録する。失敗しても会話は止めない。"""
	try:
		turn = current_turn.get()
		if turn is None:
			return
		ended = datetime.now()
		step = TraceStep(
			index=0,
			node=node,
			attempt=attempt,
			started_at=started.isoformat(),
			ended_at=ended.isoformat(),
			duration_ms=int((ended - started).total_seconds() * 1000),
			ai_text=ai_text,
			usage=usage,
		)
		for result in results or []:
			step.tool_results.append({
				"name": result.get("name"),
				"content": str(result.get("content"))[:llm_module.TRACE_CONTENT_LIMIT],
			})
		if error is not None:
			step.error = {"type": type(error).__name__, "message": str(error)}
		with _trace_lock:
			step.index = len(turn.steps)
			turn.steps.append(step)
	except Exception:
		logger.exception("Failed to record v2 trace step")


def _record_turn_summary(result: dict) -> None:
	"""意図、振り分け、通ったノード、プロフィール、レファ協の手がかりをターンのトレースに記録する。"""
	try:
		turn = current_turn.get()
		if turn is None:
			return
		turn.intent = result.get("intent")
		turn.route = result.get("route")
		turn.path = list(result.get("path") or [])
		turn.profile = result.get("profile")
		turn.crd_hints = list(result.get("crd_hints") or [])
	except Exception:
		logger.exception("Failed to record v2 turn summary")


# ---------------------------------------------------------------------------
# LLM 呼び出し
# ---------------------------------------------------------------------------

def _invoke_structured(role: str, schema: type[BaseModel], messages: List[BaseMessage], options: _Options, max_tokens: int):
	"""構造化出力で LLM を呼ぶ。読み取れなければ (None, raw, error)。429 は例外のまま上げる。"""
	llm = llm_module.get_llm(role=role, backend=options.backend, temperature=options.temperature, max_tokens=max_tokens)
	runnable = llm.with_structured_output(schema, include_raw=True)
	try:
		result = runnable.invoke(messages)
	except Exception as exc:
		llm_usage.record_error(role, exc)
		if is_rate_limit_error(exc):
			raise
		logger.warning("[WARNING] v2 structured call failed (%s/%s): %s", role, schema.__name__, exc)
		return None, None, exc

	raw = result.get("raw") if isinstance(result, dict) else None
	parsed = result.get("parsed") if isinstance(result, dict) else result
	llm_usage.record_success(role, raw)
	if isinstance(parsed, dict):
		try:
			parsed = schema.model_validate(parsed)
		except ValidationError as exc:
			return None, raw, exc
	if not isinstance(parsed, schema):
		error = result.get("parsing_error") if isinstance(result, dict) else None
		return None, raw, error or ValueError("structured output could not be parsed")
	return parsed, raw, None


def _invoke_text(role: str, messages: List[BaseMessage], options: _Options, max_tokens: int):
	"""文章を返すノード用。空応答や内部形式の混入は ""。429 は例外のまま上げる。"""
	llm = llm_module.get_llm(role=role, backend=options.backend, temperature=options.temperature, max_tokens=max_tokens)
	try:
		response = llm.invoke(messages)
	except Exception as exc:
		llm_usage.record_error(role, exc)
		if is_rate_limit_error(exc):
			raise
		logger.warning("[WARNING] v2 text call failed (%s): %s", role, exc)
		return "", None, exc
	llm_usage.record_success(role, response)
	text = llm_module.extract_user_visible_text(response.content)
	if llm_module.contains_internal_response(text):
		logger.error("[ERROR] v2 model returned internal tool or thought text")
		return "", response, None
	return text, response, None


def _text_with_retry(node: str, role: str, messages: List[BaseMessage], options: _Options) -> str:
	"""空応答ならノード単位でやり直し、それでも空なら空文字を返す。"""
	for attempt in range(EMPTY_RETRIES + 1):
		started = datetime.now()
		text, raw, error = _invoke_text(role, messages, options, MAX_TOKENS[node])
		_trace_step(node, started, attempt=attempt, ai_text=text or None, usage=_usage(raw), error=error)
		if text:
			return text
		logger.warning("[WARNING] v2 %s returned empty text (attempt %d)", node, attempt + 1)
	return ""


# ---------------------------------------------------------------------------
# ノード
# ---------------------------------------------------------------------------

def _make_nodes(options: _Options):
	def understand(state: V2State) -> dict:
		"""① 発言から読書プロフィールを更新し、意図を判定し、検索キーワードを作る。軽量モデル → 会話用モデルの順に試す。

		キーワードが空なら、プロフィールから作る（plan の失敗時と同じ）。
		"""
		previous = normalize_profile(state.get("profile"))
		last_picks = state.get("last_picks") or []
		prompt = load_v2_prompt("understand")
		content = (
			f"## これまでのプロフィール\n{profile_text(previous)}\n\n"
			f"## 直前に紹介した本\n{_picks_text(last_picks) if last_picks else '（なし）'}\n\n"
			f"## 直近の会話\n{_transcript(state.get('messages') or [])}\n\n"
			f"## 今回の発言\n{state['message']}"
		)
		user_context = user_context_text(state.get("user_context", ""))
		if user_context:
			content = f"{user_context}\n\n{content}"
		messages = [SystemMessage(content=prompt), HumanMessage(content=content)]

		for attempt, role in enumerate(("light", "chat")):
			started = datetime.now()
			parsed, raw, error = _invoke_structured(role, UnderstandOutput, messages, options, MAX_TOKENS["understand"])
			result_json = parsed.model_dump_json() if parsed else None
			_trace_step("understand", started, attempt=attempt, usage=_usage(raw), error=error,
			            results=[{"name": f"understand ({role})", "content": result_json or "(読み取れず)"}])
			if parsed is not None:
				intent = parsed.intent
				if intent in ("ask_book", "refine") and not last_picks:
					intent = "ready" if intent == "refine" else "need_more"
				profile = normalize_profile(parsed.profile)
				if intent == "ask_book":
					# 紹介した本への質問で LLM がその本を「会話に出た本」に足すと、後のうろ覚えのタイトル探しの
					# 材料に混ざる。紹介した本は last_picks で持っているので、ask_book では前のままにする
					profile.mentioned_books = list(previous.mentioned_books)
				queries = clean_queries([q.keywords for q in parsed.queries])
				if not queries and intent in SEARCH_INTENTS:
					queries = fallback_queries(profile, [])
				return {"profile": profile.model_dump(), "intent": intent, "queries": queries,
				        "path": ["understand"]}

		# どちらでも読み取れなければ、プロフィールは前のまま、聞き取りに回す
		return {"profile": previous.model_dump(), "intent": "need_more", "queries": [],
		        "path": ["understand"]}

	def route(state: V2State) -> dict:
		"""② 振り分け（コード）。"""
		started = datetime.now()
		profile = normalize_profile(state.get("profile"))
		decision = decide_route(state.get("intent", "need_more"), profile, state.get("last_picks") or [],
		                        queries=state.get("queries") or [],
		                        has_insights=bool(insights_of(state.get("user_context", ""))))
		_trace_step("route", started, results=[{"name": "route", "content": f"intent={state.get('intent')} -> {decision}"}])
		return {"route": decision, "path": ["route"]}

	def interview_messages(state: V2State, profile: ReadingProfile) -> List[BaseMessage]:
		prompt = speaking_prompt("interview", state, profile=profile_text(profile))
		return _chat_messages(prompt, state.get("messages") or [], state["message"])

	def interview_draft(state: V2State) -> dict:
		"""③' 聞き取りの下書き。understand と並列に、前のターンのプロフィール＋会話＋今の発言から作る。

		state["profile"] は、同じステップの understand の結果ではなく前のターンの値（並列のノードは
		同じ入力を読む）。空応答なら1回やり直し、それでも空なら "" を書く。
		429 でもターン全体は止めない（下書きは検索するターンでは使わないため）。聞き取りに回れば
		interview が呼び直し、そこで 429 なら混雑の定型文になる。
		"""
		profile = normalize_profile(state.get("profile"))
		try:
			text = _text_with_retry("interview_draft", "chat", interview_messages(state, profile), options)
		except Exception as exc:
			if not is_rate_limit_error(exc):
				raise
			logger.warning("[WARNING] v2 interview_draft hit the rate limit; continuing without a draft")
			text = ""
		return {"interview_draft": text, "path": ["interview_draft"]}

	def interview(state: V2State) -> dict:
		"""③ 聞き取りの発話を返す。下書きがあればそのまま使い、なければ今のプロフィールで作る。"""
		draft = state.get("interview_draft") or ""
		if draft:
			started = datetime.now()
			_trace_step("interview", started, ai_text=draft,
			            results=[{"name": "interview", "content": "下書きを使用"}])
			return {"response_text": draft, "picks": [], "path": ["interview"]}
		profile = normalize_profile(state.get("profile"))
		text = _text_with_retry("interview", "chat", interview_messages(state, profile), options)
		return {"response_text": text or llm_module.MESSAGE_EMPTY_RESPONSE, "picks": [],
		        "path": ["interview"]}

	def crd_node(state: V2State) -> dict:
		"""④a レファ協の事例から手がかりを取り出す（needs_crd: うろ覚えのタイトル、調べ物のとき）。失敗しても先へ進む。

		- lookup_title: 会話に出た本の言葉で事例全体（anywhere）を検索する（書名は回答や回答プロセスに
		  書かれていることが多いため）。会話に出た本がなければ引かない
		- 調べ物（ready / refine）: 興味の言葉で質問文（question）を検索し、0件なら事例全体で引き直す
		"""
		started = datetime.now()
		hints: List[dict] = []
		searched: List[str] = []
		intent = state.get("intent")
		profile = normalize_profile(state.get("profile"))
		if intent == "lookup_title":
			words, fields = profile.mentioned_books[:2], ("anywhere",)
		elif needs_crd(intent, profile):
			words, fields = profile.interests[:2] or ([profile.mood] if profile.mood else []), ("question", "anywhere")
		else:
			words, fields = [], ()
		if words:
			for field in fields:
				searched.append(field)
				hints = crd.search_crd_hints(words, field=field)[:CRD_HINT_LIMIT]
				if hints:
					break
		# 手がかりが0件なら plan を飛ばす（_after_crd）。トレースで分かるように印を付ける
		next_step = "plan" if hints else "search (plan skipped: no hints)"
		_trace_step("crd", started, results=[{"name": f"crd ({' -> '.join(searched) or 'skip'}) -> {next_step}",
		                                      "content": json.dumps(hints, ensure_ascii=False)}])
		return {"crd_hints": hints, "path": ["crd"]}

	def plan(state: V2State) -> dict:
		"""④b 検索キーワードを2〜4組作る。読み取れなければプロフィールから作る。"""
		profile = normalize_profile(state.get("profile"))
		prompt = load_v2_prompt("plan", profile=profile_text(profile), intent=state.get("intent", "ready"),
		                        crd_hints=_crd_hints_text(state.get("crd_hints") or []),
		                        user_context=user_context_text(state.get("user_context", "")))
		content = f"## 直近の会話\n{_transcript(state.get('messages') or [])}\n\n## 今回の発言\n{state['message']}"
		started = datetime.now()
		parsed, raw, error = _invoke_structured("light", PlanOutput, [SystemMessage(content=prompt), HumanMessage(content=content)],
		                                        options, MAX_TOKENS["plan"])
		queries = clean_queries([q.keywords for q in parsed.queries]) if parsed else []
		source = "llm"
		if not queries:
			queries = fallback_queries(profile, state.get("crd_hints") or [])
			source = "fallback"
		_trace_step("plan", started, usage=_usage(raw), error=error,
		            results=[{"name": f"plan ({source})", "content": json.dumps(queries, ensure_ascii=False)}])
		return {"queries": queries, "path": ["plan"]}

	def search(state: V2State) -> dict:
		"""⑤ 楽天を検索して重複を除く（コード）。"""
		started = datetime.now()
		exclude = {_book_key(b) for b in state.get("last_picks") or []} if state.get("intent") == "refine" else set()
		queries = state.get("queries") or []
		if not queries:
			# understand のキーワードが空のまま plan を飛ばしたときなど
			queries = fallback_queries(normalize_profile(state.get("profile")), state.get("crd_hints") or [])
		candidates = collect_candidates(queries, exclude)
		summary = "\n".join(f"{c['candidate_id']}. {_book_label(c)} [{c['source']}]" for c in candidates)
		_trace_step("search", started, results=[{"name": "search", "content": summary or "(0件)"}])
		return {"candidates": candidates, "path": ["search"]}

	def select(state: V2State) -> dict:
		"""⑥ 候補から最大3冊を枠付きで選び、紹介の言葉を返す。候補にない ID は捨てる。"""
		path = ["select"]
		candidates = state.get("candidates") or []
		if not candidates:
			return {"picks": [], "response_text": MESSAGE_NO_CANDIDATES, "path": path}

		profile = normalize_profile(state.get("profile"))
		prompt = speaking_prompt("select", state, profile=profile_text(profile))
		candidate_text = "\n".join(llm_module.format_book_candidate(c["candidate_id"], c) for c in candidates)
		content = (
			f"## 直近の会話\n{_transcript(state.get('messages') or [])}\n\n"
			f"## 今回の発言\n{state['message']}\n\n"
			f"## 候補の本\n{candidate_text}"
		)
		messages = [SystemMessage(content=prompt), HumanMessage(content=content)]

		parsed = None
		for attempt in range(SELECT_RETRIES + 1):
			started = datetime.now()
			parsed, raw, error = _invoke_structured("chat", SelectOutput, messages, options, MAX_TOKENS["select"])
			_trace_step("select", started, attempt=attempt, usage=_usage(raw), error=error,
			            ai_text=(parsed.response if parsed else None),
			            results=[{"name": "select", "content": parsed.model_dump_json() if parsed else "(読み取れず)"}])
			if parsed is not None:
				break
		if parsed is None:
			return {"picks": [], "response_text": llm_module.MESSAGE_EMPTY_RESPONSE, "path": path}

		picks = validate_picks(parsed.picks, candidates)
		response_text = llm_module.extract_user_visible_text(parsed.response)
		if llm_module.contains_internal_response(response_text):
			response_text = ""
		if not picks:
			# 選んだ ID がすべて候補になかった、または合う本がなかった
			if parsed.picks or not response_text:
				response_text = MESSAGE_NO_PICKS
		elif not response_text:
			response_text = default_pick_message(picks)
		# 選べたときだけ、ほかの候補も見せる（合う本がなかったときに無関係な本を並べない）
		others = other_candidates(picks, candidates) if picks else []
		return {"picks": picks, "others": others, "response_text": response_text, "path": path}

	def answer(state: V2State) -> dict:
		"""推薦した本への質問に、last_picks の内容紹介をもとに答える。"""
		prompt = speaking_prompt("answer", state, picks=_picks_text(state.get("last_picks") or []))
		text = _text_with_retry("answer", "chat", _chat_messages(prompt, state.get("messages") or [], state["message"]), options)
		return {"response_text": text or llm_module.MESSAGE_EMPTY_RESPONSE, "picks": [],
		        "path": ["answer"]}

	return {"understand": understand, "interview_draft": interview_draft, "route": route, "interview": interview, "crd": crd_node,
	        "plan": plan, "search": search, "select": select, "answer": answer}


def clean_queries(raw_queries: List[List[str]]) -> List[List[str]]:
	"""キーワードの組を整える: 空語を除き、1組2語まで、重複を除き、最大4組。"""
	queries: List[List[str]] = []
	for keywords in raw_queries:
		words = _clean_list(keywords, limit=MAX_WORDS_PER_QUERY)
		if words and words not in queries:
			queries.append(words)
	return queries[:MAX_QUERIES]


def fallback_queries(profile: ReadingProfile, crd_hints: List[dict]) -> List[List[str]]:
	"""plan が使えないときに、プロフィールとレファ協の手がかりから組を作る。"""
	raw: List[List[str]] = []
	if profile.interests and profile.formats:
		raw.append([profile.interests[0], profile.formats[0]])
	if profile.interests:
		raw.append(profile.interests[:2])
		raw.extend([interest] for interest in profile.interests[:3])
	raw.extend([title] for title in profile.mentioned_books[:2])
	if not profile.interests:
		raw.extend([fmt] for fmt in profile.formats[:2])
	for hint in crd_hints:
		if hint.get("keywords"):
			raw.append(hint["keywords"][:2])
	if not raw and profile.mood:
		raw.append([profile.mood])
	return clean_queries(raw)


def collect_candidates(queries: List[List[str]], exclude_keys: Optional[set] = None) -> List[dict]:
	"""各組で楽天を検索し、重複を除いた候補を返す。内容紹介のない本は後ろに回す。

	まず全組を AND 検索し、0件だった組だけを OR 検索でやり直す。ただし、ほかの組で候補が
	ENOUGH_CANDIDATES 件以上集まっていれば、やり直しを省く（楽天の呼び出しは1秒以上空けるため、
	呼び出しが減るほど応答が速くなる）。検索で例外になった組はやり直さない。
	"""
	exclude_keys = exclude_keys or set()
	seen = set(exclude_keys)
	collected: List[dict] = []

	def search(keywords: List[str], orflag: int) -> Optional[list]:
		try:
			return llm_module.rakuten_search_books(keywords, count=SEARCH_COUNT_PER_QUERY, orflag=orflag) or []
		except Exception as exc:
			logger.warning("[WARNING] v2 rakuten search failed for %s (orflag=%d): %s", keywords, orflag, exc)
			return None

	def add(keywords: List[str], books: list) -> None:
		for book in books:
			key = _book_key(book)
			if key in seen:
				continue
			seen.add(key)
			collected.append({**book, "source": "rakuten:" + " ".join(keywords)})

	empty_queries = []
	for keywords in queries:
		books = search(keywords, 0)
		if books is None:
			continue
		if books:
			add(keywords, books)
		else:
			empty_queries.append(keywords)
	for keywords in empty_queries:
		if len(collected) >= ENOUGH_CANDIDATES:
			logger.info("[INFO] v2 skipped OR search for %s (%d candidates already)", keywords, len(collected))
			continue
		add(keywords, search(keywords, 1) or [])

	# 内容紹介のある本を先に（同じ中では検索順を保つ）
	collected.sort(key=lambda b: 0 if _caption_length(b) >= CAPTION_MIN_CHARS else 1)
	collected = collected[:CANDIDATE_LIMIT]
	for i, book in enumerate(collected, 1):
		book["candidate_id"] = i
	return collected


def validate_picks(picks: List[Pick], candidates: List[dict]) -> List[dict]:
	"""選んだ ID が候補にあるか検証し、ないものと重複を捨てる。最大3冊。枠は不正なら空いている枠を当てる。"""
	by_id = {c["candidate_id"]: c for c in candidates}
	result: List[dict] = []
	used_ids = set()
	used_slots: List[str] = []
	for pick in picks:
		if pick.id not in by_id or pick.id in used_ids:
			logger.warning("[WARNING] v2 select returned an unknown or duplicate id: %s", pick.id)
			continue
		slot = pick.slot.strip() if isinstance(pick.slot, str) else ""
		if slot not in SLOTS or slot in used_slots:
			slot = next((s for s in SLOTS if s not in used_slots), SLOTS[-1])
		used_ids.add(pick.id)
		used_slots.append(slot)
		book = _public_book(by_id[pick.id])
		book["recommendation_reason"] = (pick.reason or "").strip()
		book["recommendation_slot"] = slot
		result.append(book)
		if len(result) >= MAX_PICKS:
			break
	return result


def other_candidates(picks: List[dict], candidates: List[dict], limit: int = OTHER_CANDIDATES_LIMIT) -> List[dict]:
	"""選書の本のほかの候補を、候補の順（内容紹介のある本が先）のまま最大 limit 冊返す。

	選んだ本と同じ本（ISBN、なければ書名と著者）は除く。枠と理由は付けない（recommendation_slot は None）。
	"""
	picked = {_book_key(p) for p in picks}
	result: List[dict] = []
	for candidate in candidates:
		if len(result) >= limit:
			break
		if _book_key(candidate) in picked:
			continue
		picked.add(_book_key(candidate))
		book = _public_book(candidate)
		book["recommendation_slot"] = None
		book["recommendation_reason"] = None
		result.append(book)
	return result


def default_pick_message(picks: List[dict]) -> str:
	"""選書できたのに紹介の言葉が空だったときの文。"""
	labels = {"ど真ん中": "ぴったりの1冊", "少し外す": "少し視点を変えた1冊", "意外な1冊": "意外な1冊"}
	parts = [labels.get(p.get("recommendation_slot"), "おすすめの1冊") for p in picks]
	if len(parts) == 1:
		joined = parts[0]
	else:
		joined = "、".join(parts[:-1]) + "、それから" + parts[-1]
	return f"{joined}を選んでみました。気になる本はありますか。"


def select_expression_v2(response_text: str, state: dict) -> str:
	"""表情を、通ったノードと結果で決める。"""
	if response_text in llm_module.FALLBACK_MESSAGES:
		return "sorry"
	path = state.get("path") or []
	if "select" in path:
		return "happy" if state.get("picks") else "sorry"
	return "neutral"


# ---------------------------------------------------------------------------
# グラフ
# ---------------------------------------------------------------------------

def _after_route(state: V2State) -> str:
	return {"search": "search", "crd": "crd", "answer": "answer"}.get(state.get("route"), "interview")


def _after_crd(state: V2State) -> str:
	"""レファ協の手がかりがあれば plan でキーワードを作り直す。0件なら understand のキーワードでそのまま検索する。"""
	return "plan" if state.get("crd_hints") else "search"


def create_graph_v2(options: Optional[_Options] = None):
	nodes = _make_nodes(options or _Options(None, 0.3))
	workflow = StateGraph(V2State)
	for name, fn in nodes.items():
		workflow.add_node(name, fn)
	# understand と interview_draft を並列に動かし、両方が終わってから route に進む
	workflow.add_edge(START, "understand")
	workflow.add_edge(START, "interview_draft")
	workflow.add_edge(["understand", "interview_draft"], "route")
	workflow.add_conditional_edges("route", _after_route, {"interview": "interview", "search": "search", "crd": "crd", "answer": "answer"})
	workflow.add_conditional_edges("crd", _after_crd, {"plan": "plan", "search": "search"})
	workflow.add_edge("plan", "search")
	workflow.add_edge("search", "select")
	workflow.add_edge("interview", END)
	workflow.add_edge("answer", END)
	workflow.add_edge("select", END)
	return workflow.compile()


_graph_v2_mermaid_cache: Optional[str] = None


def get_graph_v2_mermaid() -> str:
	"""v2 のグラフ構造を mermaid の文字列で返す（LLM は呼ばない）。"""
	global _graph_v2_mermaid_cache
	if _graph_v2_mermaid_cache is None:
		_graph_v2_mermaid_cache = create_graph_v2().get_graph().draw_mermaid()
	return _graph_v2_mermaid_cache


def llm_chat_v2(
	message: str,
	history: Optional[List[BaseMessage]] = None,
	ai_insight: Optional[str] = None,
	model: Optional[str] = None,
	temperature: float = 0.3,
	conversation_state: Optional[dict] = None,
) -> tuple[str, List[BaseMessage], List[dict], str]:
	"""v2 の1ターン。戻り値は v1 の llm_chat と同じ (応答テキスト, 履歴, 推薦書籍, 表情)。

	推薦書籍は、選書の本（最大3冊、recommendation_slot あり）＋ ほかの候補（最大 OTHER_CANDIDATES_LIMIT 冊、
	recommendation_slot は None）。本への質問の対象（last_picks）は選書の本だけ。
	conversation_state ({"profile", "last_picks"}) は、応答が定型文でなかったときだけ書き換える。
	"""
	history = list(history or [])
	state_store = conversation_state if conversation_state is not None else {}
	initial: V2State = {
		"message": message,
		"messages": history,
		"user_context": ai_insight or "",
		"profile": normalize_profile(state_store.get("profile")).model_dump(),
		"last_picks": list(state_store.get("last_picks") or []),
		"path": [],
	}
	try:
		app = create_graph_v2(_Options(model, temperature))
		result = app.invoke(initial)
	except Exception as exc:
		llm_module._record_trace_error(exc)
		if is_rate_limit_error(exc):
			logger.warning("[WARNING] Gemini rate limit (429) in llm_chat_v2")
			return llm_module.MESSAGE_BUSY, history, [], "sorry"
		logger.exception("Error in llm_chat_v2")
		return llm_module.MESSAGE_EXCEPTION, history, [], "sorry"

	_record_turn_summary(result)
	response_text = result.get("response_text") or llm_module.MESSAGE_EMPTY_RESPONSE
	picks = list(result.get("picks") or [])
	expression = select_expression_v2(response_text, {**result, "picks": picks})

	if response_text in llm_module.FALLBACK_MESSAGES:
		# 失敗時の定型文は履歴にもプロフィールにも反映しない（v1 と同じ）
		return response_text, history, [], expression

	state_store["profile"] = result.get("profile") or {}
	if picks:
		state_store["last_picks"] = picks
	updated_history = history + [HumanMessage(content=message), AIMessage(content=response_text)]
	others = list(result.get("others") or []) if picks else []
	return response_text, updated_history, picks + others, expression
