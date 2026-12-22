"""Print the visual (left-to-right) glyph string of a line, as drawn."""
import sys
sys.path.insert(0, ".")
from mihbar.fonts import FontBook
from mihbar.layout import Renderer
from mihbar.model import Document, ParaStyle, Paragraph, Run, RunStyle, Section


def visual(text, bidi=True, size=12):
    doc = Document()
    doc.section = Section()
    st = RunStyle(family="Noto Naskh Arabic", size=size, rtl=bidi)
    doc.blocks = [Paragraph(runs=[Run(text, st)], style=ParaStyle(bidi=bidi, align="start"))]
    r = Renderer(doc, FontBook())
    r.new_page()
    rows = r.layout_paragraph(doc.blocks[0], 0, 400)
    for line, x in rows:
        glyphs = sorted(line.items, key=lambda it: it.x)
        s = "".join(g.text for g in glyphs)
        print("L%d x=%.1f w=%.1f | %s" % (line.base_level, x, line.width, s))


if __name__ == "__main__":
    for t in sys.argv[1:]:
        visual(t)
