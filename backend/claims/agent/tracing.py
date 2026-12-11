"""Sends each claim agent run to Langfuse. The claim ID is the Langfuse session.

A run must never fail because of tracing, so every problem here is logged and ignored.
"""

import logging
import os
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from typing import Any

from dotenv import find_dotenv, load_dotenv
from langfuse import get_client, propagate_attributes
from langfuse.langchain import CallbackHandler
from opentelemetry import trace

log = logging.getLogger(__name__)
RUN_NAME = "claim agent"


def tracing_is_on() -> bool:
    load_dotenv(find_dotenv())
    return bool(os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"))


@contextmanager
def trace_run(claim_id: str, run_id: str, reason: str) -> Iterator[dict[str, Any]]:
    """Gives the LangChain config that records one run."""
    config: dict[str, Any] = {"run_name": RUN_NAME}
    with ExitStack() as stack:
        try:
            if tracing_is_on():
                stack.enter_context(propagate_attributes(
                    trace_name=RUN_NAME, session_id=claim_id, tags=[reason], metadata={"run_id": run_id},
                ))
                config["callbacks"] = [CallbackHandler()]
        except Exception:
            log.warning("Tracing is off for this run", exc_info=True)
        yield config


def current_trace_id() -> str | None:
    """The Langfuse trace of the run that is going on. None outside a run, or when tracing is off.

    Events keep it because a run's key comes back after a demo reset, but its trace ID doesn't.
    """
    try:
        # Not Langfuse's own lookup, because that logs an error outside a run, which is normal here.
        found = trace.get_current_span().get_span_context()
        return trace.format_trace_id(found.trace_id) if found.is_valid and tracing_is_on() else None
    except Exception:
        log.warning("The trace ID could not be read", exc_info=True)
        return None


def send_traces() -> None:
    """Send what is still waiting. Call this before a program ends."""
    try:
        if tracing_is_on():
            get_client().flush()
    except Exception:
        log.warning("Some traces were not sent", exc_info=True)
