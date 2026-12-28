"""Thread-safe SQLite disk cache for LangChain chat/structured/tool-bound LLMs."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import Runnable
from pydantic import BaseModel


def _serialize_input(value: Any) -> Any:
    """Convert LangChain PromptValues, BaseMessages, or dicts into deterministic JSON primitives."""
    if hasattr(value, "to_messages"):
        value = value.to_messages()
    if isinstance(value, BaseMessage):
        return {
            "type": value.type,
            "content": value.content,
            "name": getattr(value, "name", None),
            "tool_calls": getattr(value, "tool_calls", None),
            "tool_call_id": getattr(value, "tool_call_id", None),
        }
    if isinstance(value, (list, tuple)):
        return [_serialize_input(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _serialize_input(v) for k, v in sorted(value.items(), key=lambda x: str(x[0]))}
    if isinstance(value, BaseModel):
        return json.loads(value.model_dump_json())
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return repr(value)


def _tool_signature(tools: Any, kwargs: dict[str, Any]) -> str:
    names: list[str] = []
    for t in tools or ():
        name = getattr(t, "name", None) or getattr(t, "__name__", None) or repr(t)
        desc = getattr(t, "description", "")
        names.append(f"{name}:{desc}")
    return json.dumps(
        {"tools": sorted(names), "kwargs": _serialize_input(kwargs)},
        sort_keys=True,
        separators=(",", ":"),
    )


class DiskLLMCache:
    """SQLite-backed exact-match cache for deterministic LLM replay across ablation runs."""

    def __init__(self, db_path: str | Path = "data/cache/llm_eval_cache.sqlite") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS llm_cache (
                    cache_key TEXT PRIMARY KEY,
                    model_id TEXT NOT NULL,
                    repeat_index INTEGER NOT NULL,
                    payload_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_utc TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path, timeout=30.0)

    def get(self, cache_key: str) -> tuple[str, str] | None:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT payload_type, payload_json FROM llm_cache WHERE cache_key = ?",
                    (cache_key,),
                ).fetchone()
            if row is None:
                self.misses += 1
                return None
            self.hits += 1
            return str(row[0]), str(row[1])

    def put(
        self,
        cache_key: str,
        *,
        model_id: str,
        repeat_index: int,
        payload_type: str,
        payload_json: str,
    ) -> None:
        now = datetime.now(UTC).isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                    INSERT OR REPLACE INTO llm_cache (
                        cache_key, model_id, repeat_index, payload_type, payload_json, created_utc
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                (cache_key, model_id, repeat_index, payload_type, payload_json, now),
            )
            conn.commit()


def _encode_output(result: Any) -> tuple[str, str]:
    if isinstance(result, AIMessage):
        payload = {
            "content": result.content,
            "tool_calls": getattr(result, "tool_calls", []) or [],
            "additional_kwargs": getattr(result, "additional_kwargs", {}) or {},
            "id": getattr(result, "id", None),
        }
        return "ai_message", json.dumps(payload, separators=(",", ":"))
    if isinstance(result, BaseModel):
        return "pydantic", result.model_dump_json()
    return "raw_json", json.dumps(_serialize_input(result), separators=(",", ":"))


def _decode_output(
    payload_type: str,
    payload_json: str,
    schema: type[BaseModel] | None,
) -> Any:
    if payload_type == "pydantic" and schema is not None:
        return schema.model_validate_json(payload_json)
    if payload_type == "ai_message":
        data = json.loads(payload_json)
        return AIMessage(
            content=data.get("content", ""),
            tool_calls=data.get("tool_calls", []),
            additional_kwargs=data.get("additional_kwargs", {}),
            id=data.get("id"),
        )
    return json.loads(payload_json)


class CachedChatModel(Runnable[Any, Any]):
    """Runnable wrapper that caches LLM responses (including tool calls and structured output) on disk."""

    def __init__(
        self,
        inner: Any,
        cache: DiskLLMCache,
        *,
        model_id: str,
        repeat_index: int = 0,
        namespace: str = "",
        schema: type[BaseModel] | None = None,
    ) -> None:
        self.inner = inner
        self.cache = cache
        self.model_id = model_id
        self.repeat_index = repeat_index
        self.namespace = namespace
        self.schema = schema

    def _compute_key(self, input_val: Any) -> str:
        envelope = {
            "model_id": self.model_id,
            "repeat_index": self.repeat_index,
            "namespace": self.namespace,
            "input": _serialize_input(input_val),
        }
        raw = json.dumps(envelope, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def invoke(self, input: Any, config: Any = None, **kwargs: Any) -> Any:
        key = self._compute_key(input)
        cached = self.cache.get(key)
        if cached is not None:
            payload_type, payload_json = cached
            return _decode_output(payload_type, payload_json, self.schema)

        last_exc: Exception | None = None
        for attempt in range(4):
            try:
                result = self.inner.invoke(input, config=config, **kwargs)
                break
            except Exception as exc:
                exc_name = type(exc).__name__
                msg_low = str(exc).lower()
                is_quota = "quota" in msg_low or "daily" in msg_low
                is_transient = (
                    isinstance(exc, (TimeoutError, ConnectionError))
                    or any(
                        tok in exc_name
                        for tok in ("RemoteProtocolError", "ReadError", "ConnectError", "ProtocolError")
                    )
                    or (
                        not is_quota
                        and (
                            "503" in msg_low
                            or "unavailable" in msg_low
                            or "temporarily" in msg_low
                            or "high demand" in msg_low
                            or "429" in msg_low
                        )
                    )
                )
                if not is_transient or attempt == 3:
                    raise
                last_exc = exc
                time.sleep(5.0 * (2**attempt))
        else:  # pragma: no cover
            raise last_exc  # type: ignore[misc]
        payload_type, payload_json = _encode_output(result)
        self.cache.put(
            key,
            model_id=self.model_id,
            repeat_index=self.repeat_index,
            payload_type=payload_type,
            payload_json=payload_json,
        )
        return result

    def bind_tools(self, tools: Any, **kwargs: Any) -> CachedChatModel:
        bound = self.inner.bind_tools(tools, **kwargs)
        ns = f"{self.namespace}|tools:{_tool_signature(tools, kwargs)}"
        return CachedChatModel(
            bound,
            self.cache,
            model_id=self.model_id,
            repeat_index=self.repeat_index,
            namespace=ns,
            schema=None,
        )

    def with_structured_output(self, schema: type[BaseModel], **kwargs: Any) -> CachedChatModel:
        structured = self.inner.with_structured_output(schema, **kwargs)
        schema_name = f"{schema.__module__}.{schema.__qualname__}"
        ns = f"{self.namespace}|schema:{schema_name}|kw:{json.dumps(_serialize_input(kwargs), sort_keys=True)}"
        return CachedChatModel(
            structured,
            self.cache,
            model_id=self.model_id,
            repeat_index=self.repeat_index,
            namespace=ns,
            schema=schema,
        )

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


class _CachedTierClientProxy:
    """Client proxy whose ``get_llm()`` returns a ``CachedChatModel``."""

    def __init__(
        self,
        inner_client: Any,
        cache: DiskLLMCache,
        *,
        model_id: str,
        repeat_index: int = 0,
    ) -> None:
        self._inner_client = inner_client
        self._cache = cache
        self._model_id = model_id
        self._repeat_index = repeat_index

    def get_llm(self) -> CachedChatModel:
        return CachedChatModel(
            self._inner_client.get_llm(),
            self._cache,
            model_id=self._model_id,
            repeat_index=self._repeat_index,
        )

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner_client, name)


class cached_tier_clients:
    """Context manager wrapping ``TradingAgentsGraph`` tier LLMs with ``CachedChatModel``."""

    def __init__(self, cache: DiskLLMCache, *, repeat_index: int = 0) -> None:
        self.cache = cache
        self.repeat_index = repeat_index
        self._orig = None

    def __enter__(self) -> cached_tier_clients:
        import tradingagents.graph.trading_graph as tg

        orig = tg.create_tier_client
        self._orig = orig
        cache = self.cache
        repeat_index = self.repeat_index

        def wrapped_create_tier_client(config: dict[str, Any], tier: str, **extra: Any) -> Any:
            client = orig(config, tier, **extra)
            model_name = config.get(f"{tier}_think_llm") or getattr(client, "model", "unknown")
            provider = config.get(f"{tier}_think_provider") or config.get("llm_provider", "unknown")
            return _CachedTierClientProxy(
                client,
                cache,
                model_id=f"{provider}:{model_name}:{tier}",
                repeat_index=repeat_index,
            )

        tg.create_tier_client = wrapped_create_tier_client
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if self._orig is not None:
            import tradingagents.graph.trading_graph as tg

            tg.create_tier_client = self._orig
            self._orig = None

