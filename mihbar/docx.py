"""DOCX (OPC/WordprocessingML) reader: paragraphs, runs, styles, tables, lists."""
import re
import zipfile
import xml.etree.ElementTree as ET

from .model import (Cell, Document, Numbering, ParaStyle, Paragraph, Run,
                    RunStyle, Section, Table)

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"
CP = "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}"
DC = "{http://purl.org/dc/elements/1.1/}"


def q(tag):
    return W + tag


def _twips(el, attr, default=0.0):
    if el is None:
        return default
    v = el.get(q(attr))
    if v is None:
        return default
    try:
        return float(v) / 20.0
    except ValueError:
        return default


def _on(el, tag):
    if el is None:
        return None
    child = el.find(q(tag))
    if child is None:
        return None
    v = child.get(q("val"))
    if v is None:
        return True
    return v not in ("0", "false", "off")


def _color(val):
    if not val or len(val) != 6:
        return (0, 0, 0)
    try:
        return tuple(int(val[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        return (0, 0, 0)


class Styles:
    """styles.xml + docDefaults, resolved through basedOn chains."""

    def __init__(self, root, defaults):
        self.raw = {}
        self.defaults = defaults
        self._cache = {}
        if root is None:
            return
        dd = root.find(q("docDefaults"))
        if dd is not None:
            rpr = dd.find(q("rPrDefault") + "/" + q("rPr"))
            if rpr is not None:
                self.defaults = dict(self.defaults, **self._run_props(rpr))
            ppr = dd.find(q("pPrDefault") + "/" + q("pPr"))
            if ppr is not None:
                self.defaults["para"] = self._para_props(ppr)
        for st in root.findall(q("style")):
            sid = st.get(q("styleId"))
            based = st.find(q("basedOn"))
            self.raw[sid] = {
                "name": (st.find(q("name")).get(q("val")) if st.find(q("name")) is not None else sid),
                "based": based.get(q("val")) if based is not None else None,
                "rPr": self._run_props(st.find(q("rPr"))),
                "pPr": self._para_props(st.find(q("pPr"))),
            }

    def _run_props(self, rpr):
        out = {}
        if rpr is None:
            return out
        fonts = rpr.find(q("rFonts"))
        if fonts is not None:
            fam = fonts.get(q("cs")) or fonts.get(q("ascii")) or fonts.get(q("hAnsi"))
            if fam:
                out["family"] = fam
        sz = rpr.find(q("szCs")) or rpr.find(q("sz"))
        if sz is not None and sz.get(q("val")):
            out["size"] = float(sz.get(q("val"))) / 2.0
        b = _on(rpr, "b")
        if b is not None:
            out["bold"] = bool(b)
        i = _on(rpr, "i")
        if i is not None:
            out["italic"] = bool(i)
        u = rpr.find(q("u"))
        if u is not None:
            out["underline"] = u.get(q("val")) not in (None, "none")
        col = rpr.find(q("color"))
        if col is not None:
            out["color"] = _color(col.get(q("val")))
        rtl = _on(rpr, "rtl")
        if rtl is not None:
            out["rtl"] = bool(rtl)
        return out

    def _para_props(self, ppr):
        out = {}
        if ppr is None:
            return out
        jc = ppr.find(q("jc"))
        if jc is not None:
            out["align"] = jc.get(q("val"))
        bidi = _on(ppr, "bidi")
        if bidi is not None:
            out["bidi"] = bool(bidi)
        sp = ppr.find(q("spacing"))
        if sp is not None:
            if sp.get(q("before")) is not None:
                out["space_before"] = _twips(sp, "before")
            if sp.get(q("after")) is not None:
                out["space_after"] = _twips(sp, "after")
            if sp.get(q("line")) is not None:
                line = float(sp.get(q("line")))
                rule = sp.get(q("lineRule")) or "auto"
                if rule == "auto":
                    out["line_spacing"] = line / 240.0
                else:
                    out["line_spacing_exact"] = line / 20.0
        ind = ppr.find(q("ind"))
        if ind is not None:
            left = ind.get(q("start")) or ind.get(q("left"))
            right = ind.get(q("end")) or ind.get(q("right"))
            if left is not None:
                out["indent_start"] = float(left) / 20.0
            if right is not None:
                out["indent_end"] = float(right) / 20.0
            fl = ind.get(q("firstLine"))
            hang = ind.get(q("hanging"))
            if fl is not None:
                out["first_line"] = float(fl) / 20.0
            elif hang is not None:
                out["first_line"] = -float(hang) / 20.0
        if _on(ppr, "keepNext"):
            out["keep_next"] = True
        return out

    def resolve(self, sid):
        if sid in self._cache:
            return self._cache[sid]
        run_props = {}
        para_props = {}
        chain = []
        cur = sid
        seen = set()
        while cur and cur not in seen and cur in self.raw:
            seen.add(cur)
            chain.append(self.raw[cur])
            cur = self.raw[cur]["based"]
        for entry in reversed(chain):
            run_props.update(entry["rPr"])
            para_props.update(entry["pPr"])
        self._cache[sid] = (run_props, para_props)
        return run_props, para_props


class NumberingDefs:
    def __init__(self, root):
        self.nums = {}
        self.abstracts = {}
        self.counters = {}
        if root is None:
            return
        for an in root.findall(q("abstractNum")):
            aid = an.get(q("abstractNumId"))
            levels = {}
            for lvl in an.findall(q("lvl")):
                ilvl = int(lvl.get(q("ilvl")))
                fmt = lvl.find(q("numFmt"))
                txt = lvl.find(q("lvlText"))
                start = lvl.find(q("start"))
                ind = lvl.find(q("pPr") + "/" + q("ind"))
                levels[ilvl] = {
                    "fmt": fmt.get(q("val")) if fmt is not None else "bullet",
                    "text": txt.get(q("val")) if txt is not None else "",
                    "start": int(start.get(q("val"))) if start is not None else 1,
                    "indent": float(ind.get(q("left"))) / 20.0 if (ind is not None and ind.get(q("left"))) else 18.0,
                }
            self.abstracts[aid] = levels
        for num in root.findall(q("num")):
            nid = num.get(q("numId"))
            a = num.find(q("abstractNumId"))
            if a is not None:
                self.nums[nid] = a.get(q("val"))

    def label(self, num_id, ilvl):
        aid = self.nums.get(str(num_id))
        if aid is None:
            return None
        levels = self.abstracts.get(aid, {})
        lvl = levels.get(ilvl) or levels.get(0)
        if lvl is None:
            return None
        key = (str(num_id), ilvl)
        if lvl["fmt"] == "bullet":
            text = lvl["text"] or "\u2022"
            char = text.replace("\uf0b7", "\u2022").replace("\uf0a7", "\u25aa")
            return Numbering(num_id, ilvl, char, "bullet")
        if key not in self.counters:
            self.counters[key] = lvl["start"]
        else:
            self.counters[key] += 1
        n = self.counters[key]
        return Numbering(num_id, ilvl, self._format(n, lvl["fmt"], lvl["text"]), lvl["fmt"])

    @staticmethod
    def _format(n, fmt, template):
        if fmt == "decimal":
            s = str(n)
        elif fmt == "decimalZero":
            s = "%02d" % n
        elif fmt in ("lowerLetter", "upperLetter"):
            s = chr(ord("a") + (n - 1) % 26)
            if fmt == "upperLetter":
                s = s.upper()
        elif fmt in ("lowerRoman", "upperRoman"):
            vals = [(1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"),
                    (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"),
                    (5, "v"), (4, "iv"), (1, "i")]
            s = ""
            r = n
            for v, sym in vals:
                while r >= v:
                    s += sym
                    r -= v
            if fmt == "upperRoman":
                s = s.upper()
        elif fmt in ("arabicAlpha", "arabicAbjad"):
            s = str(n)
        else:
            s = str(n)
        return (template or "%1.").replace("%1", s).replace("%2", s).replace("%3", s)


def _run_style(rpr_el, base_run, styles, style_run):
    rs = RunStyle(**{k: v for k, v in style_run.items()
                     if k in RunStyle.__dataclass_fields__})
    for k, v in base_run.items():
        if k in RunStyle.__dataclass_fields__:
            setattr(rs, k, v)
    if rpr_el is not None:
        for k, v in styles._run_props(rpr_el).items():
            if k in RunStyle.__dataclass_fields__:
                setattr(rs, k, v)
    return rs


def _para_style(ppr_el, styles, style_para, doc):
    ps = ParaStyle(**{k: v for k, v in style_para.items()
                      if k in ParaStyle.__dataclass_fields__})
    if ppr_el is not None:
        for k, v in styles._para_props(ppr_el).items():
            if k in ParaStyle.__dataclass_fields__:
                setattr(ps, k, v)
    if ps.bidi:
        doc.section.bidi = True
    return ps


def _parse_paragraph(p, styles, numbering, doc, style_run, style_para):
    ppr = p.find(q("pPr"))
    pstyle = ppr.find(q("pStyle")) if ppr is not None else None
    sid = pstyle.get(q("val")) if pstyle is not None else None
    s_run, s_para = styles.resolve(sid) if sid else ({}, {})
    merged_run = dict(style_run)
    merged_run.update(s_run)
    para_style = _para_style(ppr, styles, {**style_para, **s_para}, doc)
    para = Paragraph(style=para_style)
    para.style.style_id = sid or ""
    # numbering
    numpr = ppr.find(q("numPr")) if ppr is not None else None
    if numpr is not None:
        ilvl = numpr.find(q("ilvl"))
        nid = numpr.find(q("numId"))
        level = int(ilvl.get(q("val"))) if ilvl is not None else 0
        num_id = int(nid.get(q("val"))) if nid is not None else 0
        if num_id:
            num = numbering.label(num_id, level)
            if num is not None:
                para.numbering = num
                ind = numbering.abstracts.get(numbering.nums.get(str(num_id), ""), {})
                lv = ind.get(level) or ind.get(0)
                if lv and not para_style.indent_start:
                    para_style.indent_start = lv["indent"]
    for child in p:
        tag = child.tag
        if tag == q("r"):
            rpr = child.find(q("rPr"))
            rs = _run_style(rpr, merged_run, styles, merged_run)
            for node in child:
                nt = node.tag
                if nt == q("t"):
                    txt = node.text or ""
                    if txt:
                        para.runs.append(Run(txt, rs))
                elif nt == q("br") or nt == q("cr"):
                    para.runs.append(Run("\n", rs))
                elif nt == q("tab"):
                    para.runs.append(Run(" ", rs))
                elif nt == q("sym"):
                    ch = node.get(q("char"))
                    if ch:
                        try:
                            para.runs.append(Run(chr(int(ch, 16)), rs))
                        except ValueError:
                            pass
        elif tag == q("hyperlink") or tag == q("ins") or tag == q("smartTag"):
            for r in child.findall(q("r")):
                rpr = r.find(q("rPr"))
                rs = _run_style(rpr, merged_run, styles, merged_run)
                for node in r.findall(q("t")):
                    if node.text:
                        para.runs.append(Run(node.text, rs))
    return para


def _parse_borders(el):
    out = {}
    if el is None:
        return out
    for side in ("top", "left", "bottom", "right", "start", "end", "insideH", "insideV"):
        node = el.find(q(side))
        if node is None:
            continue
        val = node.get(q("val"))
        if val in (None, "nil", "none"):
            out[side] = None
            continue
        sz = node.get(q("sz"))
        color = node.get(q("color"))
        out[side] = {
            "width": max(0.5, (float(sz) / 8.0) if sz else 0.5),
            "color": _color(color if color and color != "auto" else "000000"),
        }
    return out


def _parse_table(tbl, styles, numbering, doc, style_run, style_para):
    tblpr = tbl.find(q("tblPr"))
    table = Table()
    if tblpr is not None:
        bv = tblpr.find(q("bidiVisual"))
        table.bidi_visual = bv is not None and bv.get(q("val")) not in ("0", "false")
        table.borders = _parse_borders(tblpr.find(q("tblBorders")))
        jc = tblpr.find(q("jc"))
        if jc is not None:
            table.align = jc.get(q("val")) or "start"
    grid = tbl.find(q("tblGrid"))
    widths = []
    if grid is not None:
        for col in grid.findall(q("gridCol")):
            widths.append(_twips(col, "w", 0.0))
    for tr in tbl.findall(q("tr")):
        trpr = tr.find(q("trPr"))
        if trpr is not None and _on(trpr, "tblHeader"):
            table.header_rows += 1
        row = []
        for tc in tr.findall(q("tc")):
            tcpr = tc.find(q("tcPr"))
            cell = Cell()
            if tcpr is not None:
                gs = tcpr.find(q("gridSpan"))
                if gs is not None:
                    cell.span = int(gs.get(q("val")) or 1)
                shd = tcpr.find(q("shd"))
                if shd is not None and shd.get(q("fill")) not in (None, "auto"):
                    cell.background = _color(shd.get(q("fill")))
                va = tcpr.find(q("vAlign"))
                if va is not None:
                    cell.valign = va.get(q("val")) or "top"
                cell.borders = _parse_borders(tcpr.find(q("tcBorders")))
                tw = tcpr.find(q("tcW"))
                if tw is not None and tw.get(q("w")):
                    cell.width = float(tw.get(q("w"))) / 20.0
            for child in tc:
                if child.tag == q("p"):
                    cell.blocks.append(_parse_paragraph(child, styles, numbering, doc,
                                                        style_run, style_para))
                elif child.tag == q("tbl"):
                    # nested tables: flatten to a paragraph marker (documented limit)
                    for sub in child.findall(q("tr")):
                        for sc in sub.findall(q("tc")):
                            for sp in sc.findall(q("p")):
                                cell.blocks.append(_parse_paragraph(sp, styles, numbering, doc,
                                                                    style_run, style_para))
            row.append(cell)
        table.rows.append(row)
    if widths:
        table.widths = widths
    return table


def read_docx(path, doc=None):
    doc = doc or Document()
    doc.source = path
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        document = ET.fromstring(zf.read("word/document.xml"))
        styles_root = ET.fromstring(zf.read("word/styles.xml")) if "word/styles.xml" in names else None
        numbering_root = ET.fromstring(zf.read("word/numbering.xml")) if "word/numbering.xml" in names else None
        core = None
        if "docProps/core.xml" in names:
            try:
                core = ET.fromstring(zf.read("docProps/core.xml"))
            except ET.ParseError:
                core = None
    defaults = {"family": "Noto Naskh Arabic", "size": 12.0, "bold": False,
                "italic": False, "underline": False, "color": (0, 0, 0), "rtl": False}
    styles = Styles(styles_root, defaults)
    base_run = {k: v for k, v in styles.defaults.items() if k != "para"}
    base_para = styles.defaults.get("para", {})
    doc.default_style = RunStyle(**{k: v for k, v in base_run.items()
                                    if k in RunStyle.__dataclass_fields__})
    numbering = NumberingDefs(numbering_root)
    body = document.find(q("body"))
    for child in body:
        if child.tag == q("p"):
            doc.blocks.append(_parse_paragraph(child, styles, numbering, doc, base_run, base_para))
        elif child.tag == q("tbl"):
            doc.blocks.append(_parse_table(child, styles, numbering, doc, base_run, base_para))
        elif child.tag == q("sectPr"):
            _apply_section(child, doc.section)
    if core is not None:
        t = core.find(DC + "title")
        if t is not None and t.text:
            doc.title = t.text.strip()
        c = core.find(DC + "creator")
        if c is not None and c.text:
            doc.author = c.text.strip()
    return doc


def _apply_section(sectpr, section):
    pgsz = sectpr.find(q("pgSz"))
    if pgsz is not None:
        section.page_width = _twips(pgsz, "w", section.page_width)
        section.page_height = _twips(pgsz, "h", section.page_height)
        if pgsz.get(q("orient")) == "landscape" and section.page_width < section.page_height:
            section.page_width, section.page_height = section.page_height, section.page_width
    pgmar = sectpr.find(q("pgMar"))
    if pgmar is not None:
        section.margin_top = _twips(pgmar, "top", section.margin_top)
        section.margin_bottom = _twips(pgmar, "bottom", section.margin_bottom)
        section.margin_left = _twips(pgmar, "left", section.margin_left)
        section.margin_right = _twips(pgmar, "right", section.margin_right)
    bidi = _on(sectpr, "bidi")
    if bidi:
        section.bidi = True
