"""Turn bench/out/results.json into a markdown table and a comparison chart."""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(HERE, "out")
DOCS = os.path.join(ROOT, "docs")

ARABIC_NAMES = {
    "01_paragraph": "فقرة بسيطة",
    "02_mixed": "سطر مختلط",
    "03_numbers": "أرقام وتواريخ",
    "04_tashkeel": "تشكيل",
    "05_table": "جدول",
    "06_list": "قائمة",
    "07_multi": "عناوين وفقرات",
    "08_punctuation": "علامات ترقيم",
    "09_wrap": "فقرة ملتفة",
    "10_report": "تقرير مختصر",
}

NOTES = {
    "01_paragraph": "LibreOffice splits most words in its text layer (`العربي ة`, `أص عب`).",
    "02_mixed": "poppler reads the Latin-heavy line left-to-right, so its words come back reversed.",
    "03_numbers": "the space-separated phone number has its groups reversed by UAX#9 in both engines.",
    "04_tashkeel": "poppler shreds vocalized text into mark fragments in both engines.",
    "05_table": "identical in both.",
    "06_list": "identical in both; list markers are stripped before scoring.",
    "07_multi": "LibreOffice splits words in the bold runs.",
    "08_punctuation": "identical in both.",
    "09_wrap": "LibreOffice splits words on almost every line.",
    "10_report": "identical in both.",
}


def load():
    with open(os.path.join(OUT, "results.json"), encoding="utf-8") as fh:
        return json.load(fh)["results"]


def pct(x):
    return "%.1f" % (x * 100)


def table(results):
    lines = []
    lines.append("| المستند | محبرة: كلمات مطابقة (F1) | محبرة: ترتيب | محبرة: حروف | "
                 "LibreOffice: F1 | LibreOffice: ترتيب | LibreOffice: حروف |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for r in results:
        m, l = r["mihbar"], r["libreoffice"]
        lines.append("| %s | **%s%%** | **%s%%** | %s%% | %s%% | %s%% | %s%% |" % (
            r["doc"], pct(m["f1"]), pct(m["order"]), pct(m["chars"]),
            pct(l["f1"]), pct(l["order"]), pct(l["chars"])))
    n = len(results)
    avg = lambda k, e: sum(r[e][k] for r in results) / n
    lines.append("| **المتوسط** | **%s%%** | **%s%%** | **%s%%** | **%s%%** | **%s%%** | **%s%%** |" % (
        pct(avg("f1", "mihbar")), pct(avg("order", "mihbar")), pct(avg("chars", "mihbar")),
        pct(avg("f1", "libreoffice")), pct(avg("order", "libreoffice")),
        pct(avg("chars", "libreoffice"))))
    return "\n".join(lines)


def detail_table(results):
    lines = []
    lines.append("| المستند | كلمات المرجع | محبرة: صفحات / زمن | LibreOffice: صفحات / زمن | ملاحظة |")
    lines.append("|---|---:|---:|---:|---|")
    for r in results:
        m, l = r["mihbar"], r["libreoffice"]
        lines.append("| %s | %d | %d / %.0f ms | %d / %.0f ms | %s |" % (
            r["doc"], r["ref_words"], m["pages"], m["ms"], l["pages"], l["ms"],
            NOTES.get(r["doc"], "")))
    return "\n".join(lines)


def chart(results):
    names = [r["doc"].split("_", 1)[1] for r in results]
    mi_f1 = [r["mihbar"]["f1"] * 100 for r in results]
    lo_f1 = [r["libreoffice"]["f1"] * 100 for r in results]
    mi_or = [r["mihbar"]["order"] * 100 for r in results]
    lo_or = [r["libreoffice"]["order"] * 100 for r in results]
    x = np.arange(len(names))
    w = 0.2
    fig, ax = plt.subplots(figsize=(11, 5.2), dpi=170)
    b1 = ax.bar(x - 1.5 * w, mi_f1, w, label="mihbar - words matched (F1)", color="#1f6feb")
    b2 = ax.bar(x - 0.5 * w, lo_f1, w, label="LibreOffice - words matched (F1)", color="#8ab4f8")
    b3 = ax.bar(x + 0.5 * w, mi_or, w, label="mihbar - word order (LCS)", color="#0b8a5f")
    b4 = ax.bar(x + 1.5 * w, lo_or, w, label="LibreOffice - word order (LCS)", color="#8fd6b4")
    for bars in (b1, b2, b3, b4):
        for rect in bars:
            h = rect.get_height()
            ax.annotate("%.0f" % h, (rect.get_x() + rect.get_width() / 2, h),
                        textcoords="offset points", xytext=(0, 2),
                        ha="center", fontsize=5.6, color="#333")
    ax.set_xticks(x)
    ax.set_xticklabels(names, fontsize=9)
    ax.set_ylabel("% of reference words")
    ax.set_ylim(0, 112)
    ax.set_title("Arabic DOCX -> PDF text fidelity, pdftotext read-back, 10 documents",
                 fontsize=11, loc="left")
    ax.legend(fontsize=8, ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.10),
              frameon=False)
    ax.grid(axis="y", color="#e6e6e6", linewidth=0.7)
    ax.set_axisbelow(True)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    fig.tight_layout()
    os.makedirs(DOCS, exist_ok=True)
    path = os.path.join(DOCS, "benchmark.png")
    fig.savefig(path)
    plt.close(fig)
    return path


def main():
    results = load()
    md = []
    md.append(table(results))
    md.append("")
    md.append(detail_table(results))
    with open(os.path.join(OUT, "results.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(md) + "\n")
    path = chart(results)
    print("\n".join(md[:14]))
    print("\nchart:", path)
    print("markdown:", os.path.join(OUT, "results.md"))


if __name__ == "__main__":
    main()
