"""The yes/no fast path (brain.py).

Rules answer the obvious cases so the model is not billed 750 input tokens for
one word (ADR-0003). The risk is a wrong shortcut, so these tests pin down
exactly which messages take it - and, more importantly, which do not.
"""

import pytest
from prometheus_client import REGISTRY

from fiberlab.agent.brain import BedrockBrain, obvious_yes_no


@pytest.mark.parametrize("text", ["si", "sí", "Si", "  dale ", "ok", "listo", "ya anda", "sí!", "Claro."])
def test_an_unmistakable_yes_is_settled_by_rules(text):
    assert obvious_yes_no(text) is True


@pytest.mark.parametrize("text", ["no", "No", "nop", "sigue igual", "no anda", "todavía no", "no."])
def test_an_unmistakable_no_is_settled_by_rules(text):
    assert obvious_yes_no(text) is False


@pytest.mark.parametrize("text", [
    "no sé si quedó andando",      # starts with "no", is not a no
    "no me quedó claro el paso 2",
    "mejor dejalo así",
    "sigue igual pero ahora anda el wifi",
    "si, pero sigue lento",        # a yes with a problem attached
    "anda más o menos",
    "",
])
def test_anything_arguable_goes_to_the_model(text):
    """None is the point: a boolean here would force a guess on exactly the
    cases that need judgement."""
    assert obvious_yes_no(text) is None


def test_the_fast_path_never_reaches_the_model():
    """Called on an object with no .llm attribute: if the fast path fell
    through to the model, this would raise AttributeError."""
    assert BedrockBrain.is_affirmative(object(), "si") is True
    assert BedrockBrain.is_affirmative(object(), "no") is False


def test_taking_the_fast_path_is_counted():
    def hits() -> float:
        return REGISTRY.get_sample_value(
            "fiberlab_fast_path_total", {"operation": "affirmative"}
        ) or 0.0

    before = hits()
    BedrockBrain.is_affirmative(object(), "dale")
    assert hits() == before + 1
