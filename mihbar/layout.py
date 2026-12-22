"""Line breaking, bidi placement, justification, tables and pagination."""
import re
import time

from .bidi import MIRROR, resolve_levels, runs, visual_order
from .pdf import EmbeddedFont, Page
from .shape import Shaper, direction_for, script_for

SPACE_RE = re.compile(r"[ \t\u00a0]+|\S+|\n")
NUMBER_CLUSTER_RE = re.compile(
    r"(?<![\w])(?:[0-9\u0660-\u0669]+(?:[.,:/\-\u2013\u2014][0-9\u0660-\u0669]+)+)(?![\w])")


class Piece:
    __slots__ = ("text", "style")

    def __init__(self, text, style):
        self.text = text
        self.style = style


class Atom:
    __slots__ = ("kind", "pieces", "width")

    def __init__(self, kind, pieces=None):
        self.kind = kind          # word | space | br
        self.pieces = pieces or []
        self.width = 0.0


class Item:
    """One positioned glyph: metrics stay in font units until placement."""
    __slots__ = ("gid", "face", "xa", "xo", "yo", "size", "color", "underline",
                 "text", "italic", "x", "y")

    def __init__(self, gid, face, xa, xo, yo, size, color, underline, text, italic):
        self.gid = gid
        self.face = face
        self.xa = xa
        self.xo = xo
        self.yo = yo
        self.size = size
        self.color = color
        self.underline = underline
        self.text = text
        self.italic = italic
        self.x = 0.0
        self.y = 0.0

    @property
    def scale(self):
        return self.size / self.face.upem

    def advance(self):
        return self.xa * self.scale


class Line:
    def __init__(self):
        self.text = ""
        self.items = []
        self.width = 0.0
        self.ascent = 0.0
        self.descent = 0.0
        self.base_level = 0
        self.justified = False

    @property
    def height(self):
        return self.ascent + self.descent

    def finalize(self):
        x = 0.0
        for it in self.items:
            it.x = x + it.xo * it.scale
            it.y = it.yo * it.scale
            x += it.advance()
        self.width = x


class LayoutStats:
    def __init__(self):
        self.pages = 0
        self.paragraphs = 0
        self.lines = 0
        self.glyphs = 0
        self.tables = 0
        self.table_rows = 0
        self.bidi_lines = 0
        self.mixed_lines = 0
        self.fallback_chars = 0
        self.overflow_lines = 0
        self.fonts = {}
        self.warnings = []
        self.ms = 0.0


class Renderer:
    def __init__(self, doc, book, pdfdoc=None, options=None):
        self.doc = doc
        self.book = book
        self.pdfdoc = pdfdoc
        self.shaper = Shaper(book)
        self.options = options or {}
        self.stats = LayoutStats()
        self.pages = []
        self.page = None
        self.y = 0.0
        self.fonts = {}
        self._measure_cache = {}
        self.section = doc.section
        self.cell_margin = 5.4

    # -- infrastructure ----------------------------------------------------
    def face_for(self, style):
        return self.book.face(style.family, style.bold, style.italic)

    def measure(self, text, style):
        if not text:
            return 0.0
        key = (style.key(), text)
        hit = self._measure_cache.get(key)
        if hit is not None:
            return hit
        face = self.face_for(style)
        direction = direction_for(text, default_rtl=bool(style.rtl))
        w = self.shaper.measure_pt(text, face, style.size, direction)
        self._measure_cache[key] = w
        return w

    def new_page(self):
        self.page = Page(self.section.page_width, self.section.page_height)
        self.pages.append(self.page)
        self.y = self.section.page_height - self.section.margin_top

    def ensure(self, height):
        if self.page is None:
            self.new_page()
        if self.y - height < self.section.margin_bottom - 0.01:
            self.new_page()
            return True
        return False

    # -- atoms & wrapping --------------------------------------------------
    def build_atoms(self, para):
        atoms = []
        for run in para.runs:
            for m in SPACE_RE.finditer(run.text):
                s = m.group(0)
                if s == "\n":
                    atoms.append(Atom("br"))
                elif s[0].isspace():
                    atoms.append(Atom("space", [Piece(s, run.style)]))
                elif atoms and atoms[-1].kind == "word":
                    atoms[-1].pieces.append(Piece(s, run.style))
                else:
                    atoms.append(Atom("word", [Piece(s, run.style)]))
        if para.numbering is not None:
            style = para.runs[0].style if para.runs else self.doc.default_style
            label = para.numbering.label
            atoms.insert(0, Atom("space", [Piece("\u00a0", style)]))
            atoms.insert(0, Atom("word", [Piece(label, style)]))
        for a in atoms:
            a.width = sum(self.measure(p.text, p.style) for p in a.pieces)
        return atoms

    def wrap(self, atoms, avail_first, avail):
        lines = []
        cur = []
        width = 0.0
        limit = avail_first
        for a in atoms:
            if a.kind == "br":
                lines.append((cur, limit))
                cur = []
                width = 0.0
                limit = avail
                continue
            if cur and width + a.width > limit + 0.05:
                if a.kind == "space":
                    lines.append((cur, limit))
                    cur = []
                    width = 0.0
                    limit = avail
                    continue
                while cur and cur[-1].kind == "space":
                    cur.pop()
                lines.append((cur, limit))
                cur = []
                width = 0.0
                limit = avail
            cur.append(a)
            width += a.width
        if cur or not lines:
            while len(cur) > 1 and cur[-1].kind == "space":
                cur.pop()
            lines.append((cur, limit))
        return lines

    # -- line building -----------------------------------------------------
    def line_from_atoms(self, atoms, base_hint):
        text_parts = []
        styles = []
        for a in atoms:
            for p in a.pieces:
                text_parts.append(p.text)
                styles.extend([p.style] * len(p.text))
        text = "".join(text_parts)
        line = Line()
        line.text = text
        if not text.strip():
            style = styles[0] if styles else self.doc.default_style
            face = self.face_for(style)
            line.ascent = face.ascent / face.upem * style.size
            line.descent = -face.descent / face.upem * style.size
            return line
        levels, base = resolve_levels(text, rtl_hint=base_hint)
        line.base_level = base
        vr = visual_order(runs(levels))
        n_rtl = n_ltr = 0
        for (s, e, lvl) in vr:
            if lvl % 2:
                n_rtl += 1
            else:
                n_ltr += 1
            spans = []
            i = s
            while i < e:
                st = styles[i]
                j = i + 1
                while j < e and styles[j] is st:
                    j += 1
                spans.append((i, j, st))
                i = j
            shaped = []
            for (a, b, st) in spans:
                face = self.face_for(st)
                sub = text[a:b]
                direction = "rtl" if lvl % 2 else "ltr"
                gs = self.shaper.shape(sub, face, direction, script_for(sub))
                shaped.append((st, gs, direction))
            if lvl % 2:
                shaped.reverse()
            for (st, gs, direction) in shaped:
                for g in gs:
                    gid, gtext = g.gid, g.text
                    if direction == "rtl" and len(gtext) == 1 and gtext in MIRROR:
                        # draw the mirrored shape, but keep the logical character
                        # in ToUnicode so copy/paste returns the typed text
                        gid = g.face.gid(MIRROR[gtext])
                    line.items.append(Item(gid, g.face, g.xa, g.xo, g.yo, st.size,
                                           st.color, st.underline, gtext, st.italic))
        line.finalize()
        for it in line.items:
            line.ascent = max(line.ascent, it.face.ascent / it.face.upem * it.size)
            line.descent = max(line.descent, -it.face.descent / it.face.upem * it.size)
        if n_rtl and n_ltr:
            self.stats.mixed_lines += 1
        if n_rtl:
            self.stats.bidi_lines += 1
        self.stats.lines += 1
        self.stats.glyphs += len(line.items)
        return line

    def justify(self, line, target):
        gaps = [it for it in line.items if it.text == " "]
        if not gaps or line.width >= target:
            return
        extra = (target - line.width) / len(gaps)
        if extra <= 0:
            return
        for it in gaps:
            it.xa += extra / it.scale
        line.finalize()
        line.justified = True

    # -- drawing -----------------------------------------------------------
    def _embed(self, face):
        ef = self.fonts.get(id(face))
        if ef is None:
            ef = EmbeddedFont(face, self.pdfdoc, subset=True)
            self.fonts[id(face)] = ef
        return ef

    def draw_line(self, line, x0, baseline):
        page = self.page
        chunk = []
        key = None
        for it in line.items:
            k = (id(it.face), it.size, it.color, it.italic)
            if k != key and chunk:
                self._flush(chunk, x0, baseline)
                chunk = []
            key = k
            chunk.append(it)
        if chunk:
            self._flush(chunk, x0, baseline)
        # underlines
        start = None
        end = None
        for it in line.items + [None]:
            if it is not None and it.underline:
                if start is None:
                    start = it.x
                end = it.x + it.advance()
            else:
                if start is not None:
                    page.line(x0 + start, baseline - 1.4, x0 + end, baseline - 1.4,
                              color=(0, 0, 0), width=0.6)
                    start = None
        return line.width

    def _flush(self, chunk, x0, baseline):
        first = chunk[0]
        ef = self._embed(first.face)
        for it in chunk:
            ef.use(it.gid, it.text)
            self.stats.fonts[it.face.ps_name] = self.stats.fonts.get(it.face.ps_name, 0) + 1
        start_x = x0 + first.x - first.xo * first.scale
        items = [(it.gid, it.xo, it.yo, it.xa) for it in chunk]
        self.page.text_run(ef, first.size, start_x, baseline, items,
                           color=first.color, shear=0.18 if first.italic else 0.0)

    # -- paragraphs --------------------------------------------------------
    def layout_paragraph(self, para, left, right):
        """Return [(Line, x_offset)] positioned horizontally."""
        style = para.style
        rtl = bool(style.bidi) or (self.section.bidi and style.align in ("start", "both"))
        atoms = self.build_atoms(para)
        if rtl:
            l_edge = left + style.indent_end
            r_edge = right - style.indent_start
        else:
            l_edge = left + style.indent_start
            r_edge = right - style.indent_end
        avail = max(10.0, r_edge - l_edge)
        first = avail - abs(style.first_line)
        rows = self.wrap(atoms, first if style.first_line else avail, avail)
        out = []
        for idx, (atoms_line, limit) in enumerate(rows):
            line = self.line_from_atoms(atoms_line, rtl)
            align = style.align
            if align in ("both", "justify"):
                align = "justify"
            elif align == "start":
                align = "right" if line.base_level else "left"
            elif align == "end":
                align = "left" if line.base_level else "right"
            line_start = l_edge
            if style.first_line and idx == 0:
                if rtl:
                    line_start = l_edge + abs(style.first_line)
                else:
                    line_start = l_edge + style.first_line
            width_avail = avail - (abs(style.first_line) if (style.first_line and idx == 0) else 0)
            if align == "justify" and idx < len(rows) - 1 and len(line.items) > 1:
                self.justify(line, width_avail)
                x = line_start
            elif align == "right":
                x = line_start + width_avail - line.width
            elif align == "center":
                x = line_start + (width_avail - line.width) / 2.0
            else:
                x = line_start
            if line.width > width_avail + 0.5:
                self.stats.overflow_lines += 1
            out.append((line, x))
        return out

    def draw_paragraph(self, para, left, right):
        style = para.style
        if self.page is None:
            self.new_page()
        self.y -= style.space_before
        rows = self.layout_paragraph(para, left, right)
        for line, x in rows:
            spacing = style.line_spacing if style.line_spacing > 0 else 1.0
            height = style.line_spacing_exact or line.height * spacing
            if self.y - height < self.section.margin_bottom - 0.01:
                self.new_page()
            baseline = self.y - line.ascent
            self.draw_line(line, x, baseline)
            self.y -= height
        self.y -= style.space_after
        self.stats.paragraphs += 1

    # -- tables ------------------------------------------------------------
    def layout_table(self, table, left, right):
        avail = right - left
        widths = list(table.widths)
        if not widths or sum(widths) <= 0:
            ncols = max(len(r) for r in table.rows) if table.rows else 1
            widths = [avail / ncols] * ncols
        else:
            total = sum(widths)
            if total > avail + 0.5:
                widths = [w * avail / total for w in widths]
        cols = len(widths)
        for row in table.rows:
            laid = []
            heights = []
            col = 0
            for cell in row:
                span = max(1, cell.span)
                cw = sum(widths[col:col + span]) if col < cols else widths[-1]
                inner = max(10.0, cw - 2 * self.cell_margin)
                cell_rows = []
                h = 0.0
                for block in cell.blocks:
                    if block.__class__.__name__ == "Paragraph":
                        self.stats.paragraphs += 1
                        h += block.style.space_before
                        for line, lx in self.layout_paragraph(block, 0, inner):
                            spacing = block.style.line_spacing or 1.0
                            lh = block.style.line_spacing_exact or line.height * spacing
                            cell_rows.append((line, lx, lh))
                            h += lh
                        h += block.style.space_after
                laid.append((cell, col, cw, cell_rows, h))
                heights.append(h)
                col += span
            row_h = max(heights) if heights else 12.0
            row_h = max(row_h, 13.0) + 2 * self.cell_margin
            if self.y - row_h < self.section.margin_bottom - 0.01:
                self.new_page()
            top = self.y
            for (cell, c0, cw, cell_rows, h) in laid:
                x = self._col_x(table, widths, left, c0, cw)
                if cell.background:
                    self.page.rect(x, top - row_h, cw, row_h, fill=cell.background)
                self._cell_borders(table, cell, x, top - row_h, cw, row_h)
            for (cell, c0, cw, cell_rows, h) in laid:
                x = self._col_x(table, widths, left, c0, cw) + self.cell_margin
                cy = top - self.cell_margin
                if cell.valign == "center":
                    cy -= (row_h - 2 * self.cell_margin - h) / 2.0
                elif cell.valign == "bottom":
                    cy -= (row_h - 2 * self.cell_margin - h)
                for (line, lx, lh) in cell_rows:
                    cy -= lh
                    baseline = cy + line.descent
                    self.draw_line(line, x + lx, baseline)
            self.y = top - row_h
            self.stats.table_rows += 1
        self.stats.tables += 1

    def _col_x(self, table, widths, left, col, cw):
        if table.bidi_visual:
            total = sum(widths)
            return left + total - sum(widths[:col]) - cw
        return left + sum(widths[:col])

    def _cell_borders(self, table, cell, x, y, w, h):
        borders = dict(table.borders)
        for k, v in (cell.borders or {}).items():
            if v:
                borders[k] = v
        geom = {"top": (x, y + h, x + w, y + h),
                "bottom": (x, y, x + w, y),
                "left": (x, y, x, y + h),
                "right": (x + w, y, x + w, y + h)}
        for side, g in geom.items():
            b = borders.get(side)
            if side == "left" and borders.get("start"):
                b = borders["start"]
            if side == "right" and borders.get("end"):
                b = borders["end"]
            if b:
                self.page.line(g[0], g[1], g[2], g[3], color=b["color"], width=b["width"])

    # -- driver ------------------------------------------------------------
    def render(self):
        t0 = time.time()
        self.new_page()
        left = self.section.margin_left
        right = self.section.page_width - self.section.margin_right
        for block in self.doc.blocks:
            if block.__class__.__name__ == "Paragraph":
                self.draw_paragraph(block, left, right)
            else:
                if self.y - 24 < self.section.margin_bottom:
                    self.new_page()
                self.layout_table(block, left, right)
                self.y -= 6.0
        self.stats.pages = len(self.pages)
        self.stats.fallback_chars = self.shaper.stats["fallback_glyphs"]
        self.stats.ms = (time.time() - t0) * 1000.0
        return self.pages
