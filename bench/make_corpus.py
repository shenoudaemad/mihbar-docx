"""Build the Arabic DOCX test corpus plus the exact source text of each file.

Every document is authored with python-docx and then post-processed: RTL
paragraph marks, complex-script run properties, an explicit numbering part and
an A4 page.  The reference text written next to each .docx is the logical
(typing-order) text, which is what the comparison measures against.
"""
import os
import shutil
import zipfile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "corpus")
FONT = "Noto Naskh Arabic"

NUMBERING = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:abstractNum w:abstractNumId="90">
    <w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/>
      <w:lvlText w:val="\u2022"/><w:lvlJc w:val="right"/>
      <w:pPr><w:ind w:right="360" w:hanging="360"/></w:pPr>
      <w:rPr><w:rFonts w:cs="Noto Naskh Arabic"/></w:rPr></w:lvl>
  </w:abstractNum>
  <w:abstractNum w:abstractNumId="91">
    <w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/>
      <w:lvlText w:val="%1."/><w:lvlJc w:val="right"/>
      <w:pPr><w:ind w:right="360" w:hanging="360"/></w:pPr>
      <w:rPr><w:rFonts w:cs="Noto Naskh Arabic"/></w:rPr></w:lvl>
  </w:abstractNum>
  <w:num w:numId="10"><w:abstractNumId w:val="90"/></w:num>
  <w:num w:numId="20"><w:abstractNumId w:val="91"/></w:num>
</w:numbering>
"""


def _el(tag, **attrs):
    e = OxmlElement(tag)
    for k, v in attrs.items():
        e.set(qn("w:" + k), str(v))
    return e


def new_doc(title, author="Shenouda Emad"):
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Mm(210)
    sec.page_height = Mm(297)
    sec.top_margin = Mm(25)
    sec.bottom_margin = Mm(25)
    sec.left_margin = Mm(25)
    sec.right_margin = Mm(25)
    style = doc.styles["Normal"]
    style.font.name = FONT
    style.font.size = Pt(13)
    rpr = style.element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.append(fonts)
    fonts.set(qn("w:cs"), FONT)
    fonts.set(qn("w:ascii"), FONT)
    fonts.set(qn("w:hAnsi"), FONT)
    cp = doc.core_properties
    cp.title = title
    cp.author = author
    return doc


def para(doc, segments, align="both", bidi=True, size=None, bold=False,
         space_after=6, indent=0, first_line=0, numbering=None, italic=False):
    p = doc.add_paragraph()
    ppr = p._p.get_or_add_pPr()
    if bidi:
        ppr.append(_el("w:bidi"))
    ppr.append(_el("w:jc", val=align))
    ppr.append(_el("w:spacing", before=0, after=int(space_after * 20)))
    if indent or first_line:
        ppr.append(_el("w:ind", left=int(indent * 20), firstLine=int(first_line * 20)))
    if numbering:
        numpr = OxmlElement("w:numPr")
        numpr.append(_el("w:ilvl", val=0))
        numpr.append(_el("w:numId", val=numbering))
        ppr.append(numpr)
    if isinstance(segments, str):
        segments = [(segments, {})]
    for text, opts in segments:
        run = p.add_run(text)
        rpr = run._r.get_or_add_rPr()
        rpr.append(_el("w:rtl"))
        rpr.append(_el("w:rFonts", cs=FONT, ascii=FONT, hAnsi=FONT))
        sz = opts.get("size", size)
        if sz:
            rpr.append(_el("w:szCs", val=int(sz * 2)))
            rpr.append(_el("w:sz", val=int(sz * 2)))
        if opts.get("bold", bold):
            rpr.append(_el("w:b"))
            rpr.append(_el("w:bCs"))
        if opts.get("italic", italic):
            rpr.append(_el("w:i"))
            rpr.append(_el("w:iCs"))
    return p


def table(doc, rows, widths, header=True, bidi_visual=True):
    t = doc.add_table(rows=len(rows), cols=len(widths))
    tbl = t._tbl
    tblpr = tbl.tblPr
    if bidi_visual:
        tblpr.append(_el("w:bidiVisual"))
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        borders.append(_el("w:" + side, val="single", sz=6, space=0, color="808080"))
    tblpr.append(borders)
    tblpr.append(_el("w:jc", val="right"))
    grid = tbl.find(qn("w:tblGrid"))
    for col, w in zip(grid.findall(qn("w:gridCol")), widths):
        col.set(qn("w:w"), str(int(w * 1440 / 25.4)))
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            cell = t.cell(r, c)
            cell.width = Mm(widths[c])
            tcpr = cell._tc.get_or_add_tcPr()
            tcpr.append(_el("w:tcW", w=int(widths[c] * 1440 / 25.4), type="dxa"))
            if header and r == 0:
                tcpr.append(_el("w:shd", val="clear", fill="E8EEF4"))
            p = cell.paragraphs[0]
            ppr = p._p.get_or_add_pPr()
            ppr.append(_el("w:bidi"))
            ppr.append(_el("w:jc", val="right" if c == 0 else "center"))
            run = p.add_run(text)
            rpr = run._r.get_or_add_rPr()
            rpr.append(_el("w:rtl"))
            rpr.append(_el("w:rFonts", cs=FONT, ascii=FONT, hAnsi=FONT))
            rpr.append(_el("w:szCs", val=24))
            if header and r == 0:
                rpr.append(_el("w:b"))
                rpr.append(_el("w:bCs"))
    return t


def fix_package(path):
    """Replace the numbering part so both list kinds are real Word lists."""
    tmp = path + ".tmp"
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "word/numbering.xml":
                data = NUMBERING.encode("utf-8")
            dst.writestr(item, data)
    shutil.move(tmp, path)


# --------------------------------------------------------------------------
def doc_paragraph(ref):
    d = new_doc("فقرة بسيطة")
    t1 = ("تعد معالجة النصوص العربية من أصعب مشكلات هندسة البرمجيات في المنطقة، "
          "لأن الحرف العربي يتصل بجيرانه ويتغير شكله بحسب موضعه في الكلمة. "
          "يعتمد محرك محبرة على مكتبة HarfBuzz لتوليد الاشكال الصحيحة للحروف، "
          "ثم يرتبها من اليمين إلى اليسار وفق خوارزمية يونيكود ثنائية الاتجاه.")
    t2 = ("هذا المستند اقصر من سابقه، لكنه يختبر الفقرة الواحدة الطويلة التي "
          "تلتف على عدة اسطر مع الحفاظ على ترتيب الكلمات.")
    para(d, t1)
    para(d, t2)
    ref += [t1, t2]
    return d


def doc_mixed(ref):
    d = new_doc("سطر مختلط")
    t1 = ("يعمل محرك mihbar على ملفات DOCX القياسية ويخرج ملف PDF نصي قابل للبحث. "
          "اسم الملف هو report-2026.docx وحجمه 1.4 MB، وقد استغرق تحويله 320 ms.")
    t2 = ("اختبر الفريق الإصدار v0.1.0 على Linux ثم على Windows 11، "
          "وكانت النتيجة مقبولة في الحالتين.")
    t3 = ("The engine also handles English sentences inside Arabic paragraphs, "
          "including numbers such as 4096 and 3.14.")
    para(d, t1)
    para(d, t2)
    para(d, t3)
    ref += [t1, t2, t3]
    return d


def doc_numbers(ref):
    d = new_doc("أرقام وتواريخ")
    t1 = "عقد الاجتماع يوم 2026-12-22 الساعة 6:40 مساء في القاهرة."
    t2 = ("بلغت نسبة النمو 12.5% مقارنة بالعام الماضي، وارتفع الإجمالي من 1500 جنيه "
          "إلى 2400 جنيه، أي بزيادة 900 جنيه.")
    t3 = "للتواصل هاتفيا: +20 122 564 3427، والبريد info@example.com."
    t4 = "الاصدار 3.2.1 صدر في 2026/11/30 ويحتوي على 47 إصلاحا و12 تحسينا."
    for t in (t1, t2, t3, t4):
        para(d, t)
    ref += [t1, t2, t3, t4]
    return d


def doc_tashkeel(ref):
    d = new_doc("تشكيل")
    t1 = ("وَقالَ الشّاعِرُ: «أَلا لَيتَ الشَّبابَ يَعودُ يَوماً، فَأُخبِرَهُ بِما فَعَلَ المَشيبُ». "
          "وَقَد صَدَقَ في كُلِّ حَرفٍ كَتَبَهُ.")
    t2 = ("التَّشكيلُ يُغيِّرُ مَعنى الكَلِمَةِ تَغييراً كامِلاً، فَكَلِمَةُ «عَلِمَ» لَيسَتْ «عَلَمَ» "
          "وَلَيسَتْ «عِلْمَ».")
    para(d, t1)
    para(d, t2)
    ref += [t1, t2]
    return d


def doc_table(ref):
    d = new_doc("جدول")
    rows = [
        ["المادة", "الكمية", "سعر الوحدة", "الإجمالي"],
        ["ورق طباعة A4", "12", "85.00", "1020.00"],
        ["حبر أسود", "4", "310.50", "1242.00"],
        ["ملفات بلاستيك", "25", "12.75", "318.75"],
        ["دباسة معدنية", "6", "47.00", "282.00"],
    ]
    table(d, rows, [55, 30, 35, 40])
    t = "المجموع الكلي للفاتورة 2862.75 جنيه مصري شامل الضريبة."
    para(d, t, space_after=0)
    ref += [c for row in rows for c in row]
    ref += [t]
    return d


def doc_list(ref):
    d = new_doc("قائمة")
    items = [
        "تثبيت المحرك على الجهاز عبر الامر pip install mihbar.",
        "تشغيل الامر mihbar input.docx -o out.pdf من الطرفية.",
        "مراجعة التقرير للتاكد من الخطوط البديلة.",
        "مقارنة الناتج مع LibreOffice على نفس الملف.",
        "تسجيل اي فرق في ترتيب الكلمات.",
    ]
    steps = [
        "افتح الملف المصدر وتاكد من انه بصيغة DOCX.",
        "شغل التحويل وانتظر انتهاء المعالجة.",
        "افتح ملف PDF الناتج وابحث عن نص عربي.",
    ]
    for it in items:
        para(d, it, align="right", numbering=10, space_after=2)
    for st in steps:
        para(d, st, align="right", numbering=20, space_after=2)
    ref += items + steps
    return d


def doc_multi(ref):
    d = new_doc("عناوين وفقرات")
    h = "دليل الاستخدام السريع"
    para(d, h, align="right", size=18, bold=True, space_after=10)
    t1 = ("يقدم هذا الدليل نظرة سريعة على طريقة تحويل مستند Word إلى ملف PDF "
          "مع الحفاظ على الشكل الصحيح للحروف العربية.")
    t2 = [("الخطوة الاولى: ", {"bold": True}),
          ("تحميل الملف المضغوط وفك الضغط في مجلد واحد، ثم تشغيل سكربت التثبيت.", {})]
    t3 = [("الخطوة الثانية: ", {"bold": True}),
          ("تشغيل المحرك على الملف المطلوب. ", {}),
          ("ملاحظة مهمة: ", {"bold": True, "italic": True}),
          ("لا يحتاج المحرك إلى اتصال بالانترنت بعد التثبيت.", {})]
    t4 = ("في حال ظهور رسالة خطا، راجع ملف التقرير المرفق مع الناتج، فهو يوضح "
          "الخطوط المستخدمة وعدد الاسطر التي تجاوزت عرض العمود.")
    for seg in (t1, t2, t3, t4):
        para(d, seg)
    ref += [h, t1, "".join(s for s, _ in t2), "".join(s for s, _ in t3), t4]
    return d


def doc_punctuation(ref):
    d = new_doc("علامات الترقيم")
    t1 = "(المقدمة) [الجزء الاول] «اقتباس مباشر»: نقطتان؛ فاصلة منقوطة، علامة استفهام؟ وعلامة تعجب!"
    t2 = "هل يعمل المحرك على ملفات DOCX فقط؟ لا، بل يقرا الجداول والقوائم ايضا."
    t3 = "اكتب mihbar file.docx -o file.pdf ثم اضغط Enter."
    for t in (t1, t2, t3):
        para(d, t)
    ref += [t1, t2, t3]
    return d


def doc_wrap(ref):
    d = new_doc("فقرة طويلة")
    t1 = ("يعتمد التفاف السطور في النص العربي على المسافات بين الكلمات، إذ لا يجوز "
          "قطع الكلمة العربية في منتصفها دون سبب، ولا يجوز ايضا ترك مسافة زائدة في "
          "بداية السطر. وعندما يكون النص مضبوطا من الطرفين، يوزع المحرك المساحة "
          "الاضافية على المسافات بين الكلمات بالتساوي، بدلا من تمديد الحروف نفسها. "
          "هذه الطريقة تحافظ على شكل الحروف كما صممها الخطاط، وتتفق مع ما تفعله "
          "معالجات النصوص الشائعة عند ضبط النص العربي من الطرفين.")
    t2 = ("اما في الاسطر التي تنتهي بعلامة ترقيم، فان العلامة تبقى ملتصقة بالكلمة "
          "الاخيرة ولا تنتقل وحدها إلى السطر التالي، وهو ما يسمى في قواعد التنضيد "
          "بمنع بقاء العلامة في بداية السطر.")
    para(d, t1)
    para(d, t2)
    ref += [t1, t2]
    return d


def doc_report(ref):
    d = new_doc("تقرير مختصر")
    h = "تقرير أداء الربع الرابع"
    para(d, h, align="right", size=17, bold=True, space_after=8)
    t1 = ("ارتفع عدد المستخدمين النشطين إلى 18400 مستخدم بنهاية شهر ديسمبر، "
          "بزيادة 12.5% عن الربع الثالث.")
    para(d, t1)
    rows = [
        ["البند", "الربع الثالث", "الربع الرابع"],
        ["المستخدمون النشطون", "16350", "18400"],
        ["متوسط زمن التحويل", "410 ms", "320 ms"],
        ["نسبة الاخطاء", "2.1%", "0.8%"],
    ]
    table(d, rows, [55, 40, 40])
    t2 = "اهم ثلاث ملاحظات:"
    para(d, t2, space_after=2)
    items = [
        "انخفاض زمن التحويل بنسبة 22% بعد تحديث مكتبة التشكيل.",
        "تحسن دقة ترتيب الكلمات في الاسطر المختلطة.",
        "بقاء مشكلة التشكيل في الاسطر القصيرة دون حل كامل.",
    ]
    for it in items:
        para(d, it, align="right", numbering=10, space_after=2)
    t3 = "التوصية: متابعة القياس على مستندات اطول قبل الاعلان عن الاستقرار."
    para(d, t3)
    ref += [h, t1]
    ref += [c for row in rows for c in row]
    ref += [t2] + items + [t3]
    return d


DOCS = [
    ("01_paragraph", doc_paragraph),
    ("02_mixed", doc_mixed),
    ("03_numbers", doc_numbers),
    ("04_tashkeel", doc_tashkeel),
    ("05_table", doc_table),
    ("06_list", doc_list),
    ("07_multi", doc_multi),
    ("08_punctuation", doc_punctuation),
    ("09_wrap", doc_wrap),
    ("10_report", doc_report),
]


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, fn in DOCS:
        ref = []
        doc = fn(ref)
        path = os.path.join(OUT, name + ".docx")
        doc.save(path)
        fix_package(path)
        with open(os.path.join(OUT, name + ".txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(ref) + "\n")
        print("wrote", path, len(ref), "reference lines")


if __name__ == "__main__":
    main()
