"""mihbar.pdf - a small PDF writer with CID (Type0/Identity-H) font embedding.

Only what a text engine needs: pages, uncompressed-object structure, zlib
content streams, TrueType fonts embedded as CIDFontType2 with a ToUnicode CMap
so that the produced PDF is text-searchable and copy/paste-able.
"""
import zlib
import hashlib


def _fmt(v):
    if isinstance(v, int):
        return b"%d" % v
    s = ("%.4f" % v).rstrip("0").rstrip(".")
    return (s if s not in ("", "-0") else "0").encode("ascii")


class PDFDoc:
    def __init__(self):
        self.objs = {}
        self.n = 0
        self.root = None
        self.info = None

    # -- object plumbing ---------------------------------------------------
    def reserve(self):
        self.n += 1
        return self.n

    def set(self, num, body):
        self.objs[num] = body

    def add(self, body):
        num = self.reserve()
        self.set(num, body)
        return num

    def add_stream(self, data, extra=b""):
        comp = zlib.compress(data, 9)
        body = (b"<< /Length %d /Filter /FlateDecode " % len(comp)) + extra + \
               b" >>\nstream\n" + comp + b"\nendstream"
        return self.add(body)

    def write(self, path):
        out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        offsets = {}
        for num in sorted(self.objs):
            offsets[num] = len(out)
            out += b"%d 0 obj\n" % num
            out += self.objs[num]
            out += b"\nendobj\n"
        xref = len(out)
        maxn = max(self.objs) if self.objs else 0
        out += b"xref\n0 %d\n" % (maxn + 1)
        out += b"0000000000 65535 f \n"
        for i in range(1, maxn + 1):
            if i in offsets:
                out += b"%010d 00000 n \n" % offsets[i]
            else:
                out += b"0000000000 65535 f \n"
        out += (b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\n"
                % (maxn + 1, self.root, self.info))
        out += b"startxref\n%d\n%%%%EOF\n" % xref
        with open(path, "wb") as fh:
            fh.write(bytes(out))
        return len(out)


class Page:
    """A page canvas. Coordinates are PDF points, origin bottom-left."""

    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.ops = []

    def rect(self, x, y, w, h, fill=None, stroke=None, line_width=0.5):
        if fill is not None:
            self.ops.append(b"q " + b" ".join(_fmt(c) for c in fill) + b" rg")
        if stroke is not None:
            self.ops.append(b"q " + b" ".join(_fmt(c) for c in stroke) + b" RG "
                            + _fmt(line_width) + b" w")
        self.ops.append(b"%s %s %s %s re f" % tuple(_fmt(v) for v in (x, y, w, h))
                        if fill is not None else b"")
        if stroke is not None:
            self.ops.append(b"%s %s %s %s re S" % tuple(_fmt(v) for v in (x, y, w, h)))
        self.ops.append(b"Q")
        self.ops = [o for o in self.ops if o]

    def line(self, x1, y1, x2, y2, color=(0, 0, 0), width=0.5):
        self.ops.append(b"q " + b" ".join(_fmt(c) for c in color) + b" RG "
                        + _fmt(width) + b" w "
                        + b"%s %s m %s %s l S Q" % tuple(_fmt(v) for v in (x1, y1, x2, y2)))

    def text_run(self, font, size, x, y, items, color=None, shear=0.0):
        """items: list of (gid, x_offset_units, y_offset_units, x_advance_units).

        Coordinates are placed in absolute page space so that marks with
        negative/positive offsets land exactly where the shaper put them.
        """
        if not items:
            return
        upem = float(font.upem)
        scale = size / upem
        out = [b"BT"]
        if color is not None:
            out.append(b" ".join(_fmt(c) for c in color) + b" rg")
        out.append(b"/%s %s Tf" % (font.resname, _fmt(size)))
        pen_x, pen_y = x, y
        pending = []
        # TJ adjustments are in 1/1000 text space, relative to the declared width
        def flush():
            if not pending:
                return
            parts = []
            for gid, adj in pending:
                if adj:
                    parts.append(b"%d" % adj)
                parts.append(b"<%04X>" % gid)
            out.append(b"[" + b" ".join(parts) + b"] TJ")
            del pending[:]

        def place(px, py):
            if shear:
                out.append(b"1 0 %s 1 %s %s Tm" % (_fmt(shear), _fmt(px), _fmt(py)))
            else:
                out.append(b"1 0 0 1 %s %s Tm" % (_fmt(px), _fmt(py)))

        place(pen_x, pen_y)
        for gid, xo, yo, xa in items:
            declared = font.width1000(gid)
            adj = declared - int(round(xa * 1000.0 / upem))
            if xo or yo:
                flush()
                place(pen_x + xo * scale, pen_y + yo * scale)
                pending.append((gid, adj))
                flush()
                pen_x += xa * scale
                place(pen_x, pen_y)
            else:
                pending.append((gid, adj))
                pen_x += xa * scale
        flush()
        out.append(b"ET")
        self.ops.append(b" ".join(out))


class EmbeddedFont:
    """A TrueType font embedded as CIDFontType2 with Identity-H encoding."""

    def __init__(self, face, doc, subset=True):
        from fontTools import subset as ftsubset
        self.face = face
        self.doc = doc
        self.upem = face.upem
        self.used = {}          # gid -> unicode text
        self.data = None
        self.resname = b"F%d" % face.index
        self.subset = subset

    def use(self, gid, text):
        if gid not in self.used:
            self.used[gid] = text

    def width1000(self, gid):
        return self.face.width1000(gid)

    def finalize(self):
        face = self.face
        data = face.subset_bytes(set(self.used) | {0}) if self.subset else face.raw
        psname = face.ps_name
        tag = hashlib.md5(psname.encode() + b"%d" % len(data)).hexdigest()[:6].upper()
        base = "%s+%s" % (tag, psname)
        file_obj = self.doc.add_stream(data, b"/Length1 %d" % len(data))
        desc = self.doc.add(
            b"<< /Type /FontDescriptor /FontName /" + base.encode() + b" "
            + b"/Flags 4 /FontBBox [%s] /ItalicAngle 0 /Ascent %s /Descent %s "
            % (b" ".join(_fmt(v) for v in face.bbox), _fmt(face.ascent), _fmt(face.descent))
            + b"/CapHeight %s /StemV 80 /FontFile2 %d 0 R >>"
            % (_fmt(face.cap_height), file_obj))
        widths = sorted(self.used)
        w_parts = []
        for gid in widths:
            w_parts.append(b"%d [%d]" % (gid, face.width1000(gid)))
        cid = self.doc.add(
            b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /" + base.encode() + b" "
            + b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
            + b"/FontDescriptor %d 0 R /DW 1000 /W [" % desc
            + b" ".join(w_parts) + b"] /CIDToGIDMap /Identity >>")
        tounicode = self.doc.add_stream(self._tounicode())
        self.obj = self.doc.add(
            b"<< /Type /Font /Subtype /Type0 /BaseFont /" + base.encode()
            + b" /Encoding /Identity-H /DescendantFonts [%d 0 R] /ToUnicode %d 0 R >>"
            % (cid, tounicode))
        return self.obj

    def _tounicode(self):
        lines = [b"/CIDInit /ProcSet findresource begin", b"12 dict begin",
                 b"begincmap", b"/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
                 b"/CMapName /Adobe-Identity-UCS def", b"/CMapType 2 def",
                 b"1 begincodespacerange", b"<0000> <FFFF>", b"endcodespacerange"]
        items = sorted(self.used.items())
        for i in range(0, len(items), 100):
            chunk = items[i:i + 100]
            lines.append(b"%d beginbfchar" % len(chunk))
            for gid, text in chunk:
                u = text.encode("utf-16-be").hex().upper().encode()
                lines.append(b"<%04X> <%s>" % (gid, u))
            lines.append(b"endbfchar")
        lines += [b"endcmap", b"CMapName currentdict /CMap defineresource pop",
                  b"end", b"end"]
        return b"\n".join(lines)


def build_pdf(path, pages, fonts, title="", producer="mihbar", meta=None):
    """pages: list of Page; fonts: list of EmbeddedFont."""
    return write_pdf(path, PDFDoc(), pages, fonts, title, producer, meta)


def write_pdf(path, doc, pages, fonts, title="", producer="mihbar", meta=None):
    font_objs = {}
    for f in fonts:
        font_objs[f.resname] = f.finalize()
    font_res = b" ".join(b"/%s %d 0 R" % (k, v) for k, v in sorted(font_objs.items()))
    pages_obj = doc.reserve()
    kids = []
    for page in pages:
        content = doc.add_stream(b"\n".join(page.ops))
        pnum = doc.add(
            b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %s %s] "
            b"/Resources << /Font << %s >> /ProcSet [/PDF /Text] >> /Contents %d 0 R >>"
            % (pages_obj, _fmt(page.width), _fmt(page.height), font_res, content))
        kids.append(pnum)
    doc.set(pages_obj, b"<< /Type /Pages /Count %d /Kids [%s] >>"
            % (len(kids), b" ".join(b"%d 0 R" % k for k in kids)))
    doc.root = doc.add(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_obj)
    info = [b"/Producer (" + producer.encode() + b")"]
    if title:
        info.append(b"/Title <FEFF" + title.encode("utf-16-be").hex().upper().encode() + b">")
    for k, v in (meta or {}).items():
        info.append(b"/" + k.encode() + b" (" + str(v).encode("ascii", "replace") + b")")
    doc.info = doc.add(b"<< " + b" ".join(info) + b" >>")
    return doc.write(path)
