"""
Branded PDF version of the monthly client report.

Design brief (Danny, 7 Oct 2026): match the minimal site branding - the site is
simple, the mark is "dm." (lowercase, period included), primary colour #101513,
Inter throughout. Brand standards in KNOWLEDGE.md also say: avoid heavy branding,
a subtle accent is enough - so no logo lockup, just the mark small in the corner,
a hairline colour strip, and clean type on white.

Layout, top to bottom:
    - 6pt #101513 strip across the top edge (same accent as the email template)
    - small grey caps "WEBSITE HEALTH UPDATE" + the dm. mark, top right
    - client name (bold, #101513) and period (grey)
    - a row of light stat cells: uptime / avg speed / SSL left [/ domain left]
    - the drafted report text, headings and paragraphs
    - hairline rule and a quiet footer line

Never raises into the caller's flow: generate_report.py wraps this in try/except
and sends the email without the attachment if anything here fails. A report's job
is to go out; the PDF is a bonus, not a dependency.

Fonts: Inter (Regular 700) shipped in assets/fonts/ under the SIL OFL (see
assets/fonts/OFL.txt). Falls back to Helvetica if the font files are missing, so
the generator still works in a bare checkout.
"""

import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, Table, TableStyle

# Brand palette - drawn from dmwebservices.co.uk itself.
INK = colors.HexColor("#101513")      # primary, used across the live site
BODY = colors.HexColor("#1a1a1a")
GREY = colors.HexColor("#888888")
FAINT = colors.HexColor("#c9d2cc")    # secondary green-grey from the site
CELL_BG = colors.HexColor("#f8f8f2")  # off-white from the site palette
RULE = colors.HexColor("#eeeeee")

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "fonts")
FONT_REGULAR = os.path.join(FONT_DIR, "Inter-Regular.ttf")
FONT_BOLD = os.path.join(FONT_DIR, "Inter-Bold.ttf")
# Client logos by convention: assets/client-logos/<client_id>.png. A missing file
# simply means the header renders without a logo - never a failure.
LOGO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "client-logos")


def _logo_flowable(client_id, target_height=13 * mm, max_width=30 * mm):
    """The client's logo scaled to a fixed height, width following the aspect
    ratio (trimmed at source so it sits tight against the name).

    Convention over configuration: drop a PNG named after the client id into
    assets/client-logos/ and it appears. No file, no logo - and never an error,
    because the report matters more than the decoration.
    """
    if not client_id:
        return None
    path = os.path.join(LOGO_DIR, f"{client_id}.png")
    if not os.path.exists(path):
        return None
    try:
        from PIL import Image as PILImage
        with PILImage.open(path) as im:
            w, h = im.size
    except Exception:
        return None
    if not w or not h:
        return None
    height = target_height
    width = height * (w / h)
    if width > max_width:
        width = max_width
        height = width * (h / w)
    return RLImage(path, width=width, height=height)


def _register_fonts():
    """Inter when the files ship, Helvetica otherwise. Returns (regular, bold)."""
    if os.path.exists(FONT_REGULAR) and os.path.exists(FONT_BOLD):
        try:
            pdfmetrics.registerFont(TTFont("Inter", FONT_REGULAR))
            pdfmetrics.registerFont(TTFont("Inter-Bold", FONT_BOLD))
            return "Inter", "Inter-Bold"
        except Exception:
            pass
    return "Helvetica", "Helvetica-Bold"


FONT, FONT_B = _register_fonts()


# ---------- text handling ----------

def _strip_markdown(text):
    """Turn the drafted markdown-ish report into (kind, text) blocks.

    The drafts use: **bold headings**, plain paragraphs, "- " bullets, and
    *italic* footer/raw-data lines. That is the whole vocabulary, so a tiny
    line-based parser is more predictable here than a full markdown library -
    and it cannot silently mangle anything the draft writer produces.
    """
    blocks = []
    for raw_line in (text or "").split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#"):
            blocks.append(("title", line.lstrip("# ").strip()))
        elif re.fullmatch(r"\*\*(.+)\*\*", line):
            blocks.append(("heading", line.strip("*").strip()))
        elif line.startswith("- "):
            blocks.append(("bullet", line[2:].strip()))
        elif re.fullmatch(r"\*(.+)\*", line):
            blocks.append(("faint", line.strip("*").strip()))
        elif line == "---":
            continue
        else:
            # Inline bold inside a paragraph - keep the text, drop the markers.
            blocks.append(("para", line.replace("**", "")))
    return blocks


def _styles():
    return {
        "title": ParagraphStyle("title", fontName=FONT_B, fontSize=17, leading=22, textColor=INK, spaceAfter=8),
        "heading": ParagraphStyle("heading", fontName=FONT_B, fontSize=10.8, leading=15,
                                  textColor=INK, spaceBefore=12, spaceAfter=3),
        "para": ParagraphStyle("para", fontName=FONT, fontSize=10.3, leading=15.4,
                               textColor=BODY, spaceAfter=5),
        "bullet": ParagraphStyle("bullet", fontName=FONT, fontSize=10.3, leading=15.4,
                                 textColor=BODY, leftIndent=12, bulletIndent=2, spaceAfter=3),
        "faint": ParagraphStyle("faint", fontName=FONT, fontSize=8.6, leading=12.5,
                                textColor=GREY, spaceBefore=10),
    }


# ---------- page furniture ----------

def _draw_page(canvas, doc, client_name, period_label):
    """Top strip, header block, footer - drawn on every page."""
    c = canvas
    width, height = A4
    # Accent strip (the "subtle accent" the brand standards allow).
    c.setFillColor(INK)
    c.rect(0, height - 6, width, 6, stroke=0, fill=1)
    # dm. mark, top right - lowercase, period included.
    c.setFont(FONT_B, 13)
    c.setFillColor(INK)
    c.drawRightString(width - 20 * mm, height - 17 * mm, "dm.")
    # Report label, top left of the header block.
    c.setFont(FONT, 7.6)
    c.setFillColor(GREY)
    c.drawString(20 * mm, height - 15.4 * mm, "W E B S I T E   H E A L T H   U P D A T E")
    # Footer rule + line.
    c.setStrokeColor(RULE)
    c.setLineWidth(0.6)
    c.line(20 * mm, 16 * mm, width - 20 * mm, 16 * mm)
    c.setFont(FONT, 8.4)
    c.setFillColor(GREY)
    c.drawString(20 * mm, 11.5 * mm, "DM Web Services  -  dmwebservices.co.uk")
    c.drawRightString(width - 20 * mm, 11.5 * mm, f"{client_name}  -  {period_label}")
    if doc.page > 1:
        c.drawCentredString(width / 2, 11.5 * mm, f"Page {doc.page}")


def _stat_cells(summary):
    """The stat strip values, in the same order and wording as the email.

    Visitor figures join the strip only when real numbers exist - a client with
    no analytics must not get a "0 VISITS" cell (see load_analytics in
    generate_report.py for the same rule).
    """
    cells = []
    if summary.get("uptime_pct") is not None:
        cells.append((f"{summary['uptime_pct']}%", "UPTIME"))
    if summary.get("avg_response_ms") is not None:
        cells.append((f"{summary['avg_response_ms']}ms", "AVG SPEED"))
    if summary.get("ssl_days_left_latest") is not None:
        cells.append((f"{summary['ssl_days_left_latest']}d", "SSL LEFT"))
    if summary.get("domain_days_left_latest") is not None:
        cells.append((f"{summary['domain_days_left_latest']}d", "DOMAIN LEFT"))
    a = summary.get("analytics")
    if a:
        if a.get("visits") is not None:
            cells.append((f"{a['visits']}", "VISITS"))
        cells.append((f"{a['pageviews']}", "PAGE VIEWS"))
        if a.get("enquiries") is not None:
            cells.append((f"{a['enquiries']}", "ENQUIRIES"))
    return cells


def _stat_table(cells):
    if not cells:
        return None
    value_style = ParagraphStyle("value", fontName=FONT_B, fontSize=15, leading=18, textColor=INK, alignment=1)
    label_style = ParagraphStyle("label", fontName=FONT, fontSize=7.2, leading=9.5, textColor=GREY, alignment=1)
    row_values = [Paragraph(escape(v), value_style) for v, _ in cells]
    row_labels = [Paragraph(escape(l), label_style) for _, l in cells]
    table = Table([row_values, row_labels], colWidths=[(A4[0] - 40 * mm) / len(cells)] * len(cells))
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), CELL_BG),
        ("TOPPADDING", (0, 0), (-1, 0), 9),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 0),
        ("TOPPADDING", (0, 1), (-1, 1), 1),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 9),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("LINEAFTER", (0, 0), (-2, -1), 0.8, colors.white),
    ]))
    return table


# ---------- public API ----------

def build_report_pdf(client_name, period_label, report_text, summary, out_path, client_id=None):
    """Write the branded PDF. Raises only on genuinely unhandleable problems;
    callers should still wrap this (see module docstring)."""
    styles = _styles()
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)

    doc = BaseDocTemplate(
        out_path, pagesize=A4,
        leftMargin=20 * mm, rightMargin=20 * mm, topMargin=32 * mm, bottomMargin=22 * mm,
        title=f"{client_name} - Website Health Update - {period_label}",
        author="DM Web Services", creator="DM Web Services",
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="body")
    doc.addPageTemplates([PageTemplate(
        id="report", frames=[frame],
        onPage=lambda c, d: _draw_page(c, d, client_name, period_label),
    )])

    name_cell = [
        Paragraph(escape(client_name), styles["title"]),
        Paragraph(escape(period_label), ParagraphStyle("period", fontName=FONT, fontSize=10, leading=13, textColor=GREY)),
    ]
    logo = _logo_flowable(client_id)
    if logo:
        # Logo beside the name. Column widths fixed so a wide logo cannot push
        # the name around the page; the image is already scaled to fit.
        header = Table([[logo, name_cell]], colWidths=[32 * mm, doc.width - 32 * mm])
        header.setStyle(TableStyle([
            ("VALIGN", (0, 0), (0, 0), "TOP"),
            ("VALIGN", (1, 0), (1, 0), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (0, 0), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))
        story = [header, Spacer(1, 10)]
    else:
        story = name_cell + [Spacer(1, 10)]
    stats = _stat_table(_stat_cells(summary or {}))
    if stats:
        story += [stats, Spacer(1, 6)]

    for kind, text in _strip_markdown(report_text):
        if kind == "title":
            # The full_doc heading duplicates the header block - skip it.
            continue
        style = styles.get(kind, styles["para"])
        if kind == "bullet":
            story.append(Paragraph(escape(text), style, bulletText="\u2022"))
        else:
            story.append(Paragraph(escape(text), style))

    doc.build(story)
    return out_path


def _summarise_from_history(client_id, days_back=30):
    """Recompute the same rollup generate_report.py uses, so regenerated PDFs
    match the reports that were written at the time."""
    # generate_report/qc_review read ANTHROPIC_API_KEY at import time because
    # their job is to call the API - this script only wants their summarise
    # helpers, which never touch the network. A placeholder keeps the import
    # working when regenerating PDFs offline (e.g. on a laptop with no key set
    # in the shell); it is never used for anything.
    os.environ.setdefault("ANTHROPIC_API_KEY", "not-used-by-generate_pdf")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from generate_report import summarise, load_history_for_client
    return summarise(load_history_for_client(client_id, days_back))


def main():
    parser = argparse.ArgumentParser(description="Generate branded PDF report(s)")
    parser.add_argument("--client", help="client id (e.g. lwp) - reads reports/<id>/<month>.md")
    parser.add_argument("--month", help="YYYY-MM of the report to convert (default: latest)")
    parser.add_argument("--all", action="store_true", help="regenerate for every client's latest report")
    parser.add_argument("--out", help="output path (single client only; default: next to the .md)")
    args = parser.parse_args()

    import yaml
    with open("clients.yaml") as f:
        clients = yaml.safe_load(f)["clients"]

    targets = []
    if args.all:
        targets = [c["id"] for c in clients]
    elif args.client:
        targets = [args.client]
    else:
        parser.error("give --client <id> or --all")

    for cid in targets:
        client = next((c for c in clients if c["id"] == cid), None)
        if not client:
            print(f"unknown client id: {cid}")
            continue
        files = sorted(glob.glob(f"reports/{cid}/[0-9][0-9][0-9][0-9]-[0-9][0-9].md"))
        if args.month:
            files = [f for f in files if args.month in os.path.basename(f)]
        if not files:
            print(f"{cid}: no report found to convert")
            continue
        report_path = files[-1]
        month = os.path.basename(report_path).replace(".md", "")
        try:
            period_label = datetime.strptime(month, "%Y-%m").strftime("%B %Y")
        except ValueError:
            period_label = month
        text = open(report_path).read()
        # Drop the full-doc title line; the drafted body is what the PDF shows.
        text = re.sub(r"^# .*\n", "", text)
        try:
            summary = _summarise_from_history(cid)
        except Exception as e:
            print(f"{cid}: could not rebuild summary ({e}) - PDF will omit the stat strip")
            summary = {}
        out = args.out or f"reports/{cid}/{month}.pdf"
        build_report_pdf(client["name"], period_label, text, summary, out, client_id=cid)
        print(f"wrote {out}")


if __name__ == "__main__":
    main()
