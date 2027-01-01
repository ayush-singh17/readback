import pytest

from test_v01 import ROOT

QUOTE = "A rain gauge is a simple tool designed to collect, measure, and record the water that falls."
NEARBY = "These gauges are placed on open ground away from tall trees."


def highlight(context_text, example):
    from storage.models import Sentence
    from synthesis.highlight_pass import highlight_pass

    def ask(system, user, schema):
        return schema(key_seq=0, takeaway="Takeaway", missing_context=context_text, example_quote=example)

    sentences = [
        Sentence("d", i, 1, 0, "body", text, text) for i, text in enumerate([QUOTE, NEARBY])
    ]
    return highlight_pass(ask, sentences, 0, 0, "hotkey")


@pytest.mark.parametrize("repeat", [QUOTE, "  " + QUOTE.rstrip(".") + "  ", "a simple tool designed to collect"])
def test_example_and_context_that_repeat_the_quote_are_dropped(repeat):
    result = highlight(repeat, repeat)
    assert result.example is None, result.example
    assert result.missing_context is None, result.missing_context


def test_new_information_is_kept():
    result = highlight(NEARBY, NEARBY)
    assert result.example == NEARBY and result.missing_context == NEARBY
