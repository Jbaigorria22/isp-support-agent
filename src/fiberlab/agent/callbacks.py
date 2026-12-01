"""LLM metrics, collected through LangChain's callback system (ADR-0003).

BedrockBrain calls the model from five different methods, and
with_structured_output hides the raw response - and therefore the token
usage - behind a Pydantic object. Instrumenting each method would mean five
copies of the same timing code.

A callback handler avoids that: LangChain calls it on every model start, end
and error, whatever path got there. One class, five methods covered, and any
new LLM call is instrumented for free. This is the same mechanism LangSmith
uses to build its traces.

The `operation` label travels in the per-call metadata (see brain.py).
"""

import time
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from fiberlab import metrics

UNKNOWN = "unknown"


def _usage(response: LLMResult) -> dict:
    """Pull token counts out of an LLMResult, whichever shape the provider used."""
    try:
        message = response.generations[0][0].message       # type: ignore[union-attr]
        usage = getattr(message, "usage_metadata", None)
        if usage:
            return dict(usage)
    except (IndexError, AttributeError):
        pass
    return dict((response.llm_output or {}).get("token_usage", {}) or {})


class MetricsCallback(BaseCallbackHandler):
    """Records duration, call count and token usage for every model call."""

    def __init__(self) -> None:
        # run_id -> (start time, operation). LangChain gives every call a UUID,
        # so concurrent calls never mix up their stopwatches.
        self._running: dict[UUID, tuple[float, str]] = {}

    # ----- start: chat models and plain LLMs enter through different hooks --- #

    def _start(self, run_id: UUID, metadata: dict | None) -> None:
        operation = (metadata or {}).get("operation", UNKNOWN)
        self._running[run_id] = (time.perf_counter(), operation)

    def on_chat_model_start(self, serialized: dict, messages: Any, *, run_id: UUID,
                            metadata: dict | None = None, **kwargs: Any) -> None:
        self._start(run_id, metadata)

    def on_llm_start(self, serialized: dict, prompts: list[str], *, run_id: UUID,
                     metadata: dict | None = None, **kwargs: Any) -> None:
        self._start(run_id, metadata)

    # ----- end ------------------------------------------------------------- #

    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: Any) -> None:
        started, operation = self._running.pop(run_id, (None, UNKNOWN))
        if started is not None:
            metrics.llm_duration.labels(operation=operation).observe(time.perf_counter() - started)
        metrics.llm_calls.labels(operation=operation, status="ok").inc()

        usage = _usage(response)
        # Providers disagree on the key names; accept both spellings.
        for kind, keys in (("input", ("input_tokens", "prompt_tokens")),
                           ("output", ("output_tokens", "completion_tokens"))):
            count = next((usage[k] for k in keys if usage.get(k)), 0)
            if count:
                metrics.llm_tokens.labels(operation=operation, kind=kind).inc(count)

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        started, operation = self._running.pop(run_id, (None, UNKNOWN))
        if started is not None:
            metrics.llm_duration.labels(operation=operation).observe(time.perf_counter() - started)
        metrics.llm_calls.labels(operation=operation, status="error").inc()
