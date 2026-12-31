import re
from html import escape

from export.model import content
from storage.models import ExportModel


def render_markdown(model: ExportModel) -> str:
    prefixes = {"title": "# ", "section": "## ", "heading": "### ", "term": "- ", "quote": "> "}
    lines = []
    for kind, value in content(model):
        if kind == "diagram":
            lines.append("```mermaid\n" + value + "\n```")
        else:
            text = escape(" ".join(value.splitlines()), quote=False)
            text = re.sub(r"([\\`*_\[\]])", r"\\\1", text)
            lines.append(prefixes.get(kind, "") + text)
    return "\n\n".join(lines) + "\n"
