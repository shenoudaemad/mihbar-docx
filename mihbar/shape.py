"""HarfBuzz shaping with per-character font fallback."""
import uharfbuzz as hb

from .bidi import bidi_class


class Glyph:
    __slots__ = ("gid", "face", "cluster", "xa", "xo", "yo", "text", "rtl")

    def __init__(self, gid, face, cluster, xa, xo, yo, text, rtl):
        self.gid = gid
        self.face = face
        self.cluster = cluster
        self.xa = xa
        self.xo = xo
        self.yo = yo
        self.text = text
        self.rtl = rtl

    def __repr__(self):
        return "G(%d,%r)" % (self.gid, self.text)


class Shaper:
    def __init__(self, book):
        self.book = book
        self._cache = {}
        self._faces = {}
        self.stats = {"shaped_calls": 0, "fallback_glyphs": 0, "glyphs": 0}

    # -- font helpers ------------------------------------------------------
    def hb_font(self, face):
        f = self._faces.get(id(face))
        if f is None:
            f = self.book.hb_font(face)
            f.scale = (face.upem, face.upem)
            self._faces[id(face)] = f
        return f

    def segments(self, text, primary):
        """Split text into (substring, face) segments by font coverage."""
        out = []
        cur_face = None
        cur = []
        for ch in text:
            face = self.book.pick(ch, primary)
            if face is not cur_face and cur:
                out.append(("".join(cur), cur_face))
                cur = []
            cur_face = face
            cur.append(ch)
        if cur:
            out.append(("".join(cur), cur_face))
        return out

    # -- shaping -----------------------------------------------------------
    def shape(self, text, primary, direction, script=None, features=None):
        """Shape text into a list of Glyph in visual order."""
        key = (id(primary), text, direction, script)
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        glyphs = []
        segs = self.segments(text, primary)
        if direction == "rtl":
            segs = list(reversed(segs))   # first logical segment is rightmost
        for seg_text, face in segs:
            if face is not primary:
                self.stats["fallback_glyphs"] += len(seg_text)
            buf = hb.Buffer()
            buf.add_str(seg_text)
            buf.direction = direction
            buf.cluster_level = hb.BufferClusterLevel.MONOTONE_CHARACTERS
            if script:
                buf.script = script
            buf.language = "ar" if direction == "rtl" else "en"
            hb.shape(self.hb_font(face), buf, features)
            infos = buf.glyph_infos
            positions = buf.glyph_positions
            starts = sorted({i.cluster for i in infos})
            nxt = {}
            for idx, s in enumerate(starts):
                nxt[s] = starts[idx + 1] if idx + 1 < len(starts) else len(seg_text)
            for info, pos in zip(infos, positions):
                c = info.cluster
                glyphs.append(Glyph(info.codepoint, face, c, pos.x_advance,
                                    pos.x_offset, pos.y_offset,
                                    seg_text[c:nxt[c]], direction == "rtl"))
        self.stats["shaped_calls"] += 1
        self.stats["glyphs"] += len(glyphs)
        self._cache[key] = glyphs
        return glyphs

    def measure_units(self, text, primary, direction="ltr"):
        if not text:
            return 0
        return sum(g.xa for g in self.shape(text, primary, direction))

    def measure_pt(self, text, primary, size, direction="rtl"):
        total = 0
        for seg_text, face in self.segments(text, primary):
            glyphs = self.shape(seg_text, face, direction, script_for(seg_text))
            total += sum(g.xa for g in glyphs) * size / face.upem
        return total


def direction_for(text, default_rtl=True):
    for ch in text:
        c = bidi_class(ch)
        if c in ("R", "AL"):
            return "rtl"
        if c == "L":
            return "ltr"
    return "rtl" if default_rtl else "ltr"


def script_for(text):
    for ch in text:
        o = ord(ch)
        if 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F or 0xFB50 <= o <= 0xFEFF:
            return "Arab"
        if ch.isalpha():
            return "Latn"
    return None
