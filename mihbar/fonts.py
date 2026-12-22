"""Font loading, coverage-aware fallback, and subsetting support."""
import io
import os

from fontTools.ttLib import TTFont
from fontTools import subset as ftsubset


import sys

if getattr(sys, "frozen", False):
    FONT_DIR = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "fonts")
else:
    FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fonts")


class FontFace:
    """One TrueType file: metrics, cmap coverage, and (lazily) subset bytes."""

    def __init__(self, path, index=0):
        self.path = os.path.abspath(path)
        self.index = index
        with open(self.path, "rb") as fh:
            self.raw = fh.read()
        self.tt = TTFont(io.BytesIO(self.raw), lazy=True, fontNumber=0)
        self.upem = self.tt["head"].unitsPerEm
        self.hmtx = self.tt["hmtx"]
        self.order = self.tt.getGlyphOrder()
        self.name_to_gid = {n: i for i, n in enumerate(self.order)}
        cmap = self.tt.getBestCmap() or {}
        self.cmap = cmap
        self._coverage = set(cmap)
        head = self.tt["head"]
        self.bbox = [int(head.xMin * 1000 / self.upem), int(head.yMin * 1000 / self.upem),
                     int(head.xMax * 1000 / self.upem), int(head.yMax * 1000 / self.upem)]
        hhea = self.tt["hhea"]
        self.ascent = int(hhea.ascent * 1000 / self.upem)
        self.descent = int(hhea.descent * 1000 / self.upem)
        self.cap_height = self.ascent
        try:
            os2 = self.tt["OS/2"]
            if getattr(os2, "sCapHeight", 0):
                self.cap_height = int(os2.sCapHeight * 1000 / self.upem)
        except KeyError:
            pass
        self.ps_name = self._ps_name()
        self._hb = None
        # keep plain arrays, then release the file handle
        self.adv = [self.hmtx[self.order[g]][0] for g in range(len(self.order))]
        try:
            self.tt.close()
        except Exception:
            pass

    def _ps_name(self):
        try:
            for rec in self.tt["name"].names:
                if rec.nameID == 6:
                    return rec.toUnicode().replace(" ", "")
        except Exception:
            pass
        return os.path.splitext(os.path.basename(self.path))[0].replace(" ", "")

    # -- queries -----------------------------------------------------------
    def has(self, ch):
        return ord(ch) in self._coverage

    def gid(self, ch):
        name = self.cmap.get(ord(ch))
        return self.name_to_gid.get(name, 0) if name else 0

    def width_units(self, gid):
        try:
            return self.adv[gid]
        except IndexError:
            return 0

    def width1000(self, gid):
        return max(0, int(round(self.width_units(gid) * 1000.0 / self.upem)))

    def space_width(self):
        return self.width_units(self.gid(" "))

    def subset_bytes(self, gids):
        opts = ftsubset.Options()
        opts.retain_gids = True
        opts.notdef_outline = True
        opts.recalc_bounds = False
        opts.drop_tables += ["DSIG", "FFTM"]
        opts.layout_features = ["*"]
        opts.name_IDs = ["*"]
        opts.name_legacy = True
        opts.glyph_names = False
        opts.symbol_cmap = False
        font = ftsubset.load_font(self.path, opts)
        sub = ftsubset.Subsetter(opts)
        sub.populate(gids=set(gids))
        sub.subset(font)
        buf = io.BytesIO()
        font.save(buf)
        return buf.getvalue()


# Word families that a DOCX may name, mapped onto what we ship.
_ALIASES = {
    "arial": "latin", "helvetica": "latin", "calibri": "latin",
    "times new roman": "latin", "times": "latin", "courier new": "mono",
    "traditional arabic": "arabic", "simplified arabic": "arabic",
    "arabic typesetting": "arabic", "amiri": "arabic", "sakkal majalla": "arabic",
    "andalus": "arabic", "dubai": "arabic", "tahoma": "arabic",
    "noto naskh arabic": "arabic", "noto sans arabic": "arabic",
}


class FontBook:
    """Maps a requested (family, bold, italic) to a face plus a fallback chain."""

    def __init__(self, font_dir=None, extra_dirs=()):
        self.font_dir = font_dir or FONT_DIR
        self.faces = {}
        self.substitutions = []          # (requested, used) recorded for the report
        self._load(os.path.join(self.font_dir, "NotoNaskhArabic-Regular.ttf"), "arabic")
        self._load(os.path.join(self.font_dir, "NotoNaskhArabic-Bold.ttf"), "arabic_bold")
        self._load(os.path.join(self.font_dir, "DejaVuSans.ttf"), "latin")
        self._load(os.path.join(self.font_dir, "DejaVuSans-Bold.ttf"), "latin_bold")
        self._load(os.path.join(self.font_dir, "DejaVuSansMono.ttf"), "mono")
        for d in extra_dirs:
            for name in sorted(os.listdir(d)):
                if name.lower().endswith(".ttf"):
                    key = "extra:" + name
                    if key not in self.faces:
                        try:
                            face = FontFace(os.path.join(d, name))
                            face.index = len(self.faces)
                            self.faces[key] = face
                        except Exception:
                            pass
        self._hb_cache = {}

    def _load(self, path, key):
        if os.path.exists(path):
            face = FontFace(path)
            face.index = len(self.faces)
            self.faces[key] = face

    def family_key(self, family, bold):
        f = (family or "").strip().lower()
        kind = _ALIASES.get(f)
        if kind is None:
            if "mono" in f or "courier" in f:
                kind = "mono"
            elif any(k in f for k in ("sans", "kufi", "tahoma", "segoe")):
                kind = "latin"
            else:
                kind = "arabic"
        if kind == "arabic":
            return "arabic_bold" if bold else "arabic"
        if kind == "latin":
            return "latin_bold" if bold else "latin"
        if kind == "mono":
            return "mono"
        return "arabic_bold" if bold else "arabic"

    def face(self, family, bold=False, italic=False):
        key = self.family_key(family, bold)
        face = self.faces.get(key) or self.faces.get("arabic")
        if family and key not in ("arabic", "arabic_bold"):
            pass
        return face

    def chain(self, primary):
        out = [primary]
        for k in ("latin", "latin_bold", "mono", "arabic"):
            f = self.faces.get(k)
            if f is not None and f not in out:
                out.append(f)
        for k, f in self.faces.items():
            if f not in out:
                out.append(f)
        return out

    def pick(self, ch, primary):
        if primary.has(ch):
            return primary
        for f in self.chain(primary):
            if f.has(ch):
                return f
        return primary

    def hb_font(self, face):
        import uharfbuzz as hb
        key = id(face)
        if key not in self._hb_cache:
            blob = hb.Blob(face.raw)
            hbf = hb.Face(blob)
            font = hb.Font(hbf)
            self._hb_cache[key] = font
        return self._hb_cache[key]


def track_substitutions(book):
    """Record which shipped face stands in for a requested family."""
    original = book.face

    def face(family, bold=False, italic=False):
        f = original(family, bold, italic)
        if family:
            key = family.strip().lower()
            if key not in ("noto naskh arabic", "dejavu sans", "dejavu sans mono"):
                book.substitutions.setdefault(family, f.ps_name)
        return f

    book.face = face
    return book
