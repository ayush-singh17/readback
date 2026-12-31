import re
import subprocess

import pytest

from test_v01 import ROOT


@pytest.mark.parametrize(
    "takeaway",
    [
        "GPT-3.5 is a language model. It predicts the next word.",
        'The book calls this "pretraining". It happens first.',
        "These systems handle tasks, e.g. translation. They learn from text.",
    ],
)
def test_takeaway_schema_allows_real_text(takeaway):
    from synthesis.schemas import HighlightOut

    pattern = HighlightOut.model_json_schema()["properties"]["takeaway"].get("pattern")
    assert pattern is None or re.search(pattern, takeaway), pattern


def test_exported_notes_are_not_tracked():
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert not [f for f in tracked.splitlines() if f.rsplit("/", 1)[-1].startswith("notes.")
                and f.endswith((".md", ".pdf"))]
