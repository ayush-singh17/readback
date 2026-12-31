from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.responses import Response

from app.errors import ReadbackError
from export.md_exporter import render_markdown
from export.model import build_export_model
from export.pdf_compiler import compile_pdf


def export_document(db, doc_id, file_format):
    model = build_export_model(db, doc_id)
    if not model.sections and not model.other_highlights:
        raise ReadbackError("EMPTY", 409)
    if file_format == "md":
        body = render_markdown(model)
        media = "text/markdown"
    else:
        with TemporaryDirectory() as directory:
            body = compile_pdf(model, Path(directory) / "notes.pdf").read_bytes()
        media = "application/pdf"
    return Response(
        body,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="readback.{file_format}"'},
    )
