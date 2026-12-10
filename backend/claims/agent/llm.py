"""Calls the LLM. Every answer must match a schema, and the LLM has no tools."""

import json
import os
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Protocol

from dotenv import find_dotenv, load_dotenv
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

DEFAULT_MODEL = "openai/gpt-6-luna"
OPENROUTER_URL = "https://openrouter.ai/api/v1"
TIMEOUT_SECONDS = 90
# OpenRouter reserves the cost of the longest possible answer, so without a limit many agents at once run out of credit.
MAX_OUTPUT_TOKENS = 8_000
PAYMENT_REQUIRED = 402


class OutOfCredit(Exception):
    """The LLM provider refused a call because the account's credit is too low."""


@dataclass
class Usage:
    """What one agent's LLM calls used."""

    tokens: int = 0
    cost_usd: float = 0  # 0 when the provider doesn't report it. OpenRouter does.


_usage: ContextVar[Usage | None] = ContextVar("llm_usage", default=None)


def count_usage(usage: Usage) -> None:
    """Add every later LLM call in this context to `usage`."""
    _usage.set(usage)


class Llm(Protocol):
    def ask[T: BaseModel](self, schema: type[T], instructions: str, facts: dict[str, Any]) -> T: ...


class ChatLlm:
    def __init__(self, model: BaseChatModel):
        self._model = model

    def ask[T: BaseModel](self, schema: type[T], instructions: str, facts: dict[str, Any]) -> T:
        # Facts are sent as JSON, so text inside an email can't pose as part of the instructions.
        messages = [("system", instructions), ("human", json.dumps(facts, ensure_ascii=False, default=str))]
        try:
            answer = self._model.with_structured_output(schema, method="json_schema", include_raw=True).invoke(messages)
        except Exception as error:
            if getattr(error, "status_code", None) == PAYMENT_REQUIRED:
                raise OutOfCredit("Add credit to the LLM provider's account") from error
            raise
        _add_usage(answer["raw"])
        if answer["parsing_error"]:
            raise answer["parsing_error"]
        if answer["parsed"] is None:
            raise RuntimeError(f"The LLM gave no {schema.__name__}")
        return answer["parsed"]


def _add_usage(message: Any) -> None:
    if (usage := _usage.get()) is None:
        return
    usage.tokens += (message.usage_metadata or {}).get("total_tokens", 0)
    usage.cost_usd += (message.response_metadata.get("token_usage") or {}).get("cost") or 0


def model_name() -> str:
    load_dotenv(find_dotenv())
    return os.environ.get("Model") or os.environ.get("MODEL") or DEFAULT_MODEL


def default_llm() -> ChatLlm:
    """Uses `Model` from .env: an OpenRouter name such as openai/gpt-6-luna, or a Claude name such as claude-opus-5-5."""
    name = model_name()
    if "/" in name:
        return ChatLlm(ChatOpenAI(
            model=name, base_url=OPENROUTER_URL, api_key=os.environ["OPENROUTER_API_KEY"], timeout=TIMEOUT_SECONDS,
            max_tokens=MAX_OUTPUT_TOKENS,
        ))
    if name.startswith("claude-"):
        return ChatLlm(ChatAnthropic(model=name, max_tokens=MAX_OUTPUT_TOKENS, timeout=TIMEOUT_SECONDS))
    raise ValueError(f"Unknown model in .env: {name}")
