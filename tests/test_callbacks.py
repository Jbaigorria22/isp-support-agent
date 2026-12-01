"""The metrics callback is the only thing standing between us and silent
token accounting: if LangChain changes its callback contract, these tests fail
loudly instead of the dashboard quietly showing zero (ADR-0003)."""

import uuid

import pytest
from prometheus_client import REGISTRY

from fiberlab.agent.callbacks import MetricsCallback

langchain_core = pytest.importorskip("langchain_core")
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult


def _calls(operation: str, status: str) -> float:
    value = REGISTRY.get_sample_value(
        "fiberlab_llm_calls_total", {"operation": operation, "status": status}
    )
    return value or 0.0


def _tokens(operation: str, kind: str) -> float:
    value = REGISTRY.get_sample_value(
        "fiberlab_llm_tokens_total", {"operation": operation, "kind": kind}
    )
    return value or 0.0


def _result(**usage) -> LLMResult:
    message = AIMessage(content="ok", usage_metadata=usage or None)
    return LLMResult(generations=[[ChatGeneration(message=message)]])


def test_successful_call_is_counted_under_its_operation():
    before = _calls("classify", "ok")

    handler = MetricsCallback()
    run_id = uuid.uuid4()
    handler.on_chat_model_start({}, [[]], run_id=run_id, metadata={"operation": "classify"})
    handler.on_llm_end(_result(), run_id=run_id)

    assert _calls("classify", "ok") == before + 1


def test_tokens_are_split_into_input_and_output():
    before_in = _tokens("ticket", "input")
    before_out = _tokens("ticket", "output")

    handler = MetricsCallback()
    run_id = uuid.uuid4()
    handler.on_chat_model_start({}, [[]], run_id=run_id, metadata={"operation": "ticket"})
    handler.on_llm_end(
        _result(input_tokens=120, output_tokens=45, total_tokens=165), run_id=run_id
    )

    assert _tokens("ticket", "input") == before_in + 120
    assert _tokens("ticket", "output") == before_out + 45


def test_a_failed_call_is_counted_as_error_not_ok():
    before_ok = _calls("guidance", "ok")
    before_error = _calls("guidance", "error")

    handler = MetricsCallback()
    run_id = uuid.uuid4()
    handler.on_chat_model_start({}, [[]], run_id=run_id, metadata={"operation": "guidance"})
    handler.on_llm_error(RuntimeError("throttled"), run_id=run_id)

    assert _calls("guidance", "error") == before_error + 1
    assert _calls("guidance", "ok") == before_ok


def test_a_call_without_metadata_still_counts_as_unknown():
    before = _calls("unknown", "ok")

    handler = MetricsCallback()
    run_id = uuid.uuid4()
    handler.on_chat_model_start({}, [[]], run_id=run_id)
    handler.on_llm_end(_result(), run_id=run_id)

    assert _calls("unknown", "ok") == before + 1
