from contextlib import contextmanager
from html import escape
from pathlib import Path
from shutil import which

from playwright.sync_api import Error, sync_playwright

from app.errors import ReadbackError
from export.model import content
from storage.models import ExportModel
from synthesis.diagram_gate import valid_source

MERMAID = Path(__file__).parent / "vendor" / "mermaid.min.js"
STYLE = """
@page { size: A4; margin: 22mm 20mm; }
body { font: 11pt/1.55 Georgia, serif; color: #1d2d37; overflow-wrap: anywhere; }
h1,h2,h3 { font-family: sans-serif; break-after: avoid; line-height: 1.25; }
h1 { font-size: 24pt; }
h2 { font-size: 15pt; padding-top: 10pt; border-top: 1px solid #b7cdc9; color: #165f59; }
h3 { font-size: 11pt; color: #165f59; }
blockquote { margin: 8pt 0; padding: 4pt 12pt; border-left: 3px solid #428b80; }
figure { break-inside: avoid; margin: 12pt auto; text-align: center; }
svg { max-height: 180mm; max-width: 100%; }
.mindmap-node circle + .label text { text-anchor: middle; }
.pending { color: #665442; font-style: italic; }
"""

RENDER = """async ([source, id]) => {
    const {svg} = await mermaid.render('chart' + id, source)
    document.getElementById('figure' + id).innerHTML = svg
}"""


@contextmanager
def renderer():
    with sync_playwright() as playwright:
        chromium = playwright.chromium
        executable = None
        if not Path(chromium.executable_path).exists():
            executable = which("chromium") or which("chromium-browser") or which("google-chrome")
        browser = chromium.launch(executable_path=executable)
        try:
            page = browser.new_page(offline=True, service_workers="block")
            page.route("**/*", lambda route: route.abort())
            yield page
        finally:
            browser.close()


def load_mermaid(page):
    page.add_script_tag(path=str(MERMAID))
    page.evaluate("""mermaid.initialize({
        startOnLoad: false, securityLevel: 'strict', suppressErrorRendering: true, theme: 'neutral',
        htmlLabels: false, flowchart: {htmlLabels: false}
    })""")


def validate_diagram(mermaid: str, diagram_type: str) -> bool:
    if not valid_source(mermaid, diagram_type):
        return False
    try:
        with renderer() as page:
            load_mermaid(page)
            return page.evaluate("async source => Boolean(await mermaid.parse(source))", mermaid)
    except (Error, OSError):
        return False


def compile_pdf(model: ExportModel, out: Path) -> Path:
    tags = {"title": "h1", "section": "h2", "heading": "h3", "quote": "blockquote"}
    html = ['<!doctype html><meta charset="utf-8">', f"<style>{STYLE}</style>"]
    diagrams = []
    for kind, value in content(model):
        if kind == "diagram":
            html.append(f'<figure id="figure{len(diagrams)}"></figure>')
            diagrams.append(value)
        else:
            tag = tags.get(kind, "p")
            html.append(f'<{tag} class="{kind}">{escape(value)}</{tag}>')
    try:
        with renderer() as page:
            page.set_content("".join(html))
            if diagrams:
                load_mermaid(page)
                for index, source in enumerate(diagrams):
                    try:
                        page.evaluate(RENDER, [source, index])
                    except Error:
                        page.locator(f"#figure{index}").evaluate("node => node.remove()")
            page.pdf(path=out, prefer_css_page_size=True, print_background=True)
    except (Error, OSError) as exc:
        raise ReadbackError("RENDERER_MISSING", 500) from exc
    return out
