"""Calls the LLM. Every answer must match a schema, and the LLM has no tools."""

import json
import os
from typing import Any, Protocol

from dotenv import find_dotenv, load_dotenv
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

DEFAULT_MODEL = "claude-opus-5-5"
OPENROUTER_URL = "https://openrouter.ai/api/v1"
TIMEOUT_SECONDS = 90


class Llm(Protocol):
    def ask[T: BaseModel](self, schema: type[T], instructions: str, facts: dict[str, Any]) -> T: ...


class ChatLlm:
    def __init__(self, model: BaseChatModel):
        self._model = model

    def ask[T: BaseModel](self, schema: type[T], instructions: str, facts: dict[str, Any]) -> T:
        # Facts are sent as JSON, so text inside an email can't pose as part of the instructions.
        messages = [("system", instructions), ("human", json.dumps(facts, ensure_ascii=False, default=str))]
        answer = self._model.with_structured_output(schema, method="json_schema").invoke(messages)
        if answer is None:
            raise RuntimeError(f"The LLM gave no {schema.__name__}")
        return answer


def default_llm() -> ChatLlm:
    """Uses `Model` from .env: a Claude name such as claude-opus-5-5, or an OpenRouter name such as openai/gpt-5-mini."""
    load_dotenv(find_dotenv())
    name = os.environ.get("Model") or os.environ.get("MODEL") or DEFAULT_MODEL
    if "/" in name:
        return ChatLlm(ChatOpenAI(
            model=name, base_url=OPENROUTER_URL, api_key=os.environ["OPENROUTER_API_KEY"], timeout=TIMEOUT_SECONDS,
        ))
    if name.startswith("claude-"):
        return ChatLlm(ChatAnthropic(model=name, max_tokens=16_000, timeout=TIMEOUT_SECONDS))
    raise ValueError(f"Unknown model in .env: {name}")
