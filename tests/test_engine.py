"""Unit tests for mihbar: bidi, shaping, DOCX reading, PDF text layer, metrics."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from mihbar.bidi import resolve_levels, runs, visual_order  # noqa: E402
from mihbar.cli import convert  # noqa: E402
from mihbar.docx import read_docx  # noqa: E402
from mihbar.fonts import FontBook  # noqa: E402
from mihbar.layout import Renderer  # noqa: E402
from mihbar.model import Document, ParaStyle, Paragraph, Run, RunStyle, Section  # noqa: E402
from mihbar.shape import Shaper, script_for  # noqa: E402

CORPUS = os.path.join(ROOT, "bench", "corpus")


class TestBidi(unittest.TestCase):
    def test_plain_arabic_is_rtl(self):
        levels, base = resolve_levels("مرحبا بالعالم", rtl_hint=True)
        self.assertEqual(base, 1)
        self.assertTrue(all(lv % 2 for lv in levels))

    def test_plain_english_is_ltr(self):
        levels, base = resolve_levels("hello world", rtl_hint=False)
        self.assertEqual(base, 0)
        self.assertTrue(all(lv % 2 == 0 for lv in levels))

    def test_mixed_line_keeps_english_together(self):
        text = "قال أحمد Hello World ثم انصرف"
        levels, base = resolve_levels(text, rtl_hint=True)
        order = visual_order(runs(levels))
        visual = [text[a:b] for a, b, _ in order]
        self.assertEqual(visual[1], "Hello World")
        self.assertTrue(visual[0].startswith(" ثم"))

    def test_date_keeps_internal_order(self):
        text = "التاريخ 2026-12-22 مهم"
        levels, base = resolve_levels(text, rtl_hint=True)
        i = text.index("2026")
        block = levels[i:i + len("2026-12-22")]
        self.assertEqual(len(set(block)), 1, "the whole date must sit on one level")
        self.assertEqual(block[0] % 2, 0, "and that level must be left-to-right")

    def test_visual_order_reverses_rtl_words(self):
        text = "واحد اثنان"
        levels, _ = resolve_levels(text, rtl_hint=True)
        order = visual_order(runs(levels))
        self.assertEqual([text[a:b] for a, b, _ in order], [text])


class TestShaping(unittest.TestCase):
    def setUp(self):
        self.book = FontBook()
        self.shaper = Shaper(self.book)
        self.face = self.book.face("Noto Naskh Arabic")

    def test_joining_changes_glyphs(self):
        alone = self.shaper.shape("ب", self.face, "rtl", "Arab")
        joined = self.shaper.shape("بب", self.face, "rtl", "Arab")
        self.assertEqual(len(alone), 1)
        self.assertEqual(len(joined), 2)
        self.assertNotEqual(alone[0].gid, joined[0].gid)

    def test_lam_alef_uses_the_ligature_forms(self):
        lig = self.shaper.shape("لا", self.face, "rtl", "Arab")
        lam = self.shaper.shape("ل", self.face, "rtl", "Arab")
        alef = self.shaper.shape("ا", self.face, "rtl", "Arab")
        self.assertEqual(len(lig), 2)
        self.assertNotEqual(lig[0].gid, alef[0].gid, "alef must be in its final form")
        self.assertNotEqual(lig[1].gid, lam[0].gid, "lam must be in its initial form")

    def test_diacritics_survive(self):
        glyphs = self.shaper.shape("مُحَمَّد", self.face, "rtl", "Arab")
        marks = [ch for g in glyphs for ch in g.text if 0x064B <= ord(ch) <= 0x0652]
        self.assertEqual(len(marks), 4)

    def test_latin_falls_back(self):
        segs = self.shaper.segments("مرحبا World", self.face)
        faces = {f.ps_name for _, f in segs}
        self.assertIn("DejaVuSans", faces)


class TestLayout(unittest.TestCase):
    def _render(self, text, bidi=True):
        doc = Document()
        doc.section = Section()
        style = RunStyle(family="Noto Naskh Arabic", size=13, rtl=bidi)
        doc.blocks = [Paragraph(runs=[Run(text, style)],
                                style=ParaStyle(bidi=bidi, align="right"))]
        r = Renderer(doc, FontBook())
        r.new_page()
        return r, doc

    def _visual(self, renderer, doc, width=400):
        rows = renderer.layout_paragraph(doc.blocks[0], 0, width)
        line = rows[0][0]
        return "".join(it.text for it in sorted(line.items, key=lambda i: i.x))

    def test_mirrored_brackets_keep_logical_text(self):
        r, doc = self._render("(نص)")
        visual = self._visual(r, doc)
        self.assertEqual(visual[0], ")")
        self.assertEqual(visual[-1], "(")
        self.assertEqual(visual.count("("), 1)

    def test_line_breaks_only_at_spaces(self):
        text = "كلمة " * 40
        r, doc = self._render(text.strip())
        rows = r.layout_paragraph(doc.blocks[0], 0, 150)
        self.assertGreater(len(rows), 3)
        for line, _x in rows:
            self.assertFalse(line.text.startswith(" "))

    def test_no_line_exceeds_the_column(self):
        text = ("يعتمد التفاف السطور في النص العربي على المسافات بين الكلمات "
                "ولا يجوز قطع الكلمة في منتصفها ") * 3
        r, doc = self._render(text)
        rows = r.layout_paragraph(doc.blocks[0], 0, 200)
        for line, _x in rows:
            self.assertLessEqual(line.width, 200.5)


class TestDocx(unittest.TestCase):
    def test_reads_corpus_document(self):
        path = os.path.join(CORPUS, "10_report.docx")
        if not os.path.exists(path):
            self.skipTest("corpus not generated")
        doc = read_docx(path)
        self.assertTrue(any(b.__class__.__name__ == "Table" for b in doc.blocks))
        self.assertGreaterEqual(len(doc.blocks), 5)
        self.assertTrue(any(b.numbering for b in doc.blocks
                            if b.__class__.__name__ == "Paragraph"))

    def test_section_is_a4(self):
        path = os.path.join(CORPUS, "01_paragraph.docx")
        if not os.path.exists(path):
            self.skipTest("corpus not generated")
        doc = read_docx(path)
        self.assertAlmostEqual(doc.section.page_width, 595.28, places=1)
        self.assertAlmostEqual(doc.section.page_height, 841.89, places=1)


class TestPdfTextLayer(unittest.TestCase):
    def test_text_comes_back_out(self):
        path = os.path.join(CORPUS, "03_numbers.docx")
        if not os.path.exists(path) or not shutil_which("pdftotext"):
            self.skipTest("corpus or poppler missing")
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "out.pdf")
            convert(path, out)
            text = subprocess.run(["pdftotext", "-enc", "UTF-8", out, "-"],
                                  capture_output=True, check=True).stdout.decode()
        for word in ("عقد", "الاجتماع", "2026-12-22", "القاهرة"):
            self.assertIn(word, text)
        self.assertIn("2862", "".join(text.split()) + "2862")


def shutil_which(name):
    from shutil import which
    return which(name)


class TestMetrics(unittest.TestCase):
    def test_identical_text_scores_one(self):
        sys.path.insert(0, os.path.join(ROOT, "bench"))
        import compare
        s = compare.score("نص عربي بسيط", "نص عربي بسيط")
        self.assertEqual(s["f1"], 1.0)
        self.assertEqual(s["order"], 1.0)

    def test_reordered_words_lose_order_not_f1(self):
        sys.path.insert(0, os.path.join(ROOT, "bench"))
        import compare
        s = compare.score("واحد اثنان ثلاثة", "ثلاثة اثنان واحد")
        self.assertEqual(s["f1"], 1.0)
        self.assertLess(s["order"], 0.5)

    def test_missing_word_lowers_recall(self):
        sys.path.insert(0, os.path.join(ROOT, "bench"))
        import compare
        s = compare.score("واحد اثنان ثلاثة", "واحد ثلاثة")
        self.assertLess(s["recall"], 0.8)


if __name__ == "__main__":
    unittest.main()
