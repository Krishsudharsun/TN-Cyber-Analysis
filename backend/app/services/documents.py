"""Notice files (FR-29). Every page is marked DRAFT."""
import io
from xml.sax.saxutils import escape

from docx import Document
from docx.shared import Pt, RGBColor
from reportlab.lib.colors import Color, red
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

MARK = "DRAFT - NOT FOR ISSUE"


def _clean(text: str) -> str:
    """Drop control characters that Word and PDF files cannot hold."""
    return "".join(c for c in text if c in "\n\t" or ord(c) >= 32)


def docx(subject: str, body: str) -> bytes:
    document = Document()
    document.styles["Normal"].font.size = Pt(11)
    header = document.sections[0].header.paragraphs[0]
    run = header.add_run(MARK)
    run.bold = True
    run.font.color.rgb = RGBColor(0xA6, 0x1B, 0x1B)
    document.add_heading(_clean(subject), level=1)
    for line in _clean(body).split("\n"):
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _latin(text: str) -> str:
    # The built-in PDF fonts cover Western characters only; the DOCX keeps everything.
    text = _clean(text).replace("₹", "Rs.").replace("→", "->")
    return escape(text.encode("cp1252", errors="replace").decode("cp1252"))


def pdf(subject: str, body: str) -> bytes:
    def watermark(canvas, _document) -> None:  # type: ignore[no-untyped-def]
        canvas.saveState()
        canvas.setFillColor(red)
        canvas.setFont("Helvetica-Bold", 11)
        canvas.drawString(72, A4[1] - 40, MARK)
        canvas.setFillColor(Color(0.6, 0.1, 0.1, alpha=0.12))
        canvas.setFont("Helvetica-Bold", 110)
        canvas.translate(A4[0] / 2, A4[1] / 2)
        canvas.rotate(45)
        canvas.drawCentredString(0, 0, "DRAFT")
        canvas.restoreState()

    styles = getSampleStyleSheet()
    styles["BodyText"].wordWrap = "CJK"  # lets long URLs and hashes wrap
    story = [Paragraph(_latin(subject), styles["Heading2"]), Spacer(1, 8)]
    for line in body.split("\n"):
        story.append(Paragraph(_latin(line), styles["BodyText"]) if line.strip() else Spacer(1, 8))
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, title=MARK).build(
        story, onFirstPage=watermark, onLaterPages=watermark
    )
    return buffer.getvalue()
