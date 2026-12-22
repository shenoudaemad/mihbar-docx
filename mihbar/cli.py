"""Command line front end: mihbar input.docx -o out.pdf [--report]."""
import argparse
import json
import os
import sys

from . import __version__
from .docx import read_docx
from .fonts import FontBook, track_substitutions
from .layout import Renderer
from .pdf import PDFDoc, write_pdf

DEFAULT_FAMILIES = ("", "noto naskh arabic", "arial", "times new roman", "calibri",
                    "traditional arabic", "simplified arabic")


def _each_paragraph(block):
    if block.__class__.__name__ == "Paragraph":
        yield block
    for row in getattr(block, "rows", []):
        for cell in row:
            for b in cell.blocks:
                for p in _each_paragraph(b):
                    yield p


def convert(input_path, output_path, family=None, size=None, report=None):
    doc = read_docx(input_path)
    book = track_substitutions(FontBook())
    if family or size:
        for para in _each_paragraph_all(doc.blocks):
            for run in para.runs:
                if family and run.style.family.strip().lower() in DEFAULT_FAMILIES:
                    run.style.family = family
                if size:
                    run.style.size = size
    pdfdoc = PDFDoc()
    renderer = Renderer(doc, book, pdfdoc=pdfdoc)
    pages = renderer.render()
    fonts = list(renderer.fonts.values())
    title = doc.title or os.path.splitext(os.path.basename(input_path))[0]
    meta = {"Creator": "mihbar %s" % __version__}
    if doc.author:
        meta["Author"] = doc.author
    write_pdf(output_path, pdfdoc, pages, fonts, title=title,
              producer="mihbar " + __version__, meta=meta)
    stats = renderer.stats
    result = {
        "version": __version__,
        "input": os.path.abspath(input_path),
        "output": os.path.abspath(output_path),
        "bytes": os.path.getsize(output_path),
        "pages": stats.pages,
        "paragraphs": stats.paragraphs,
        "lines": stats.lines,
        "glyphs": stats.glyphs,
        "tables": stats.tables,
        "table_rows": stats.table_rows,
        "bidi_lines": stats.bidi_lines,
        "mixed_lines": stats.mixed_lines,
        "overflow_lines": stats.overflow_lines,
        "fallback_chars": stats.fallback_chars,
        "fonts": dict(sorted(stats.fonts.items(), key=lambda kv: -kv[1])),
        "font_substitutions": dict(book.substitutions),
        "shape_cache": len(renderer.shaper._cache),
        "ms": round(stats.ms, 1),
        "page_size": [round(doc.section.page_width, 2), round(doc.section.page_height, 2)],
        "margins": [round(doc.section.margin_top, 2), round(doc.section.margin_bottom, 2),
                    round(doc.section.margin_left, 2), round(doc.section.margin_right, 2)],
    }
    if report:
        with open(report, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
    return result


def _each_paragraph_all(blocks):
    for block in blocks:
        if block.__class__.__name__ == "Paragraph":
            yield block
        for row in getattr(block, "rows", []):
            for cell in row:
                for b in cell.blocks:
                    for p in _each_paragraph_all([b]):
                        yield p


def report_text(r):
    lines = []
    lines.append("mihbar %s" % r["version"])
    lines.append("  in       %s" % r["input"])
    lines.append("  out      %s  (%.1f KiB)" % (r["output"], r["bytes"] / 1024.0))
    lines.append("  pages    %d  (%g x %g pt)" % (r["pages"], r["page_size"][0], r["page_size"][1]))
    lines.append("  content  %d paragraphs, %d lines, %d glyphs, %d tables (%d rows)"
                 % (r["paragraphs"], r["lines"], r["glyphs"], r["tables"], r["table_rows"]))
    lines.append("  bidi     %d RTL lines, %d mixed-direction lines"
                 % (r["bidi_lines"], r["mixed_lines"]))
    lines.append("  fonts    " + ", ".join("%s=%d" % (k, v) for k, v in r["fonts"].items()))
    if r["font_substitutions"]:
        lines.append("  subst    " + ", ".join("%s -> %s" % kv for kv in r["font_substitutions"].items()))
    lines.append("  fallback %d chars rendered from a fallback face" % r["fallback_chars"])
    if r["overflow_lines"]:
        lines.append("  WARN     %d line(s) wider than the text column" % r["overflow_lines"])
    lines.append("  time     %.1f ms" % r["ms"])
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="mihbar",
        description="Arabic-first DOCX to PDF engine (HarfBuzz shaping, UBA bidi, RTL tables).")
    ap.add_argument("input", help="input .docx")
    ap.add_argument("-o", "--output", help="output .pdf (default: input with .pdf)")
    ap.add_argument("--font", help="override the document font family")
    ap.add_argument("--size", type=float, help="override the base font size in pt")
    ap.add_argument("--report", help="write a JSON report to this path")
    ap.add_argument("-q", "--quiet", action="store_true", help="no report on stdout")
    ap.add_argument("--version", action="version", version="mihbar " + __version__)
    args = ap.parse_args(argv)
    out = args.output or os.path.splitext(args.input)[0] + ".pdf"
    result = convert(args.input, out, family=args.font, size=args.size, report=args.report)
    if not args.quiet:
        print(report_text(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
