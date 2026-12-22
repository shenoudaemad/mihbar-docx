"""Compare mihbar against LibreOffice on the Arabic corpus.

For every document: convert with both engines, pull the text back out of the
PDF with pdftotext, and score it against the exact source text.

Metrics, all computed on the same normalised token stream:

  f1      word-level F1 over the multiset of words (content + letters)
  order   longest common subsequence of words / reference word count
          (so it falls both when words are missing and when they are moved)
  chars   difflib similarity ratio over the character stream
  marks   word-level F1 keeping Arabic diacritics as significant characters
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import unicodedata
from difflib import SequenceMatcher

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CORPUS = os.path.join(HERE, "corpus")
sys.path.insert(0, ROOT)

from mihbar.cli import convert  # noqa: E402

# Directional controls carry no text but mark where a direction run starts or
# ends, so they are read as word separators rather than deleted outright.
BIDI_CONTROLS = dict.fromkeys(map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e"
                                        "\u2066\u2067\u2068\u2069\u061c"), " ")
MARKER_RE = re.compile(r"^[ \t]*[•▪◦‣·\-*][ \t]*|^[ \t]*\d+[.)][ \t]*", re.M)
PLAIN_TOKEN = re.compile(r"\w+")
MARK_TOKEN = re.compile(r"[\w\u064b-\u065f\u0670]+")
MARKS = dict.fromkeys(map(ord, "".join(chr(c) for c in range(0x064B, 0x0660))
                             + "\u0670\u06D6\u06D7\u06D8\u06D9\u06DA\u06DB\u06DC"
                               "\u06DF\u06E0\u06E1\u06E2\u06E3\u06E4\u06E7\u06E8"
                               "\u06EA\u06EB\u06EC\u06ED"), None)


def normalise(text, strip_markers=True):
    text = unicodedata.normalize("NFC", text)
    text = text.translate(BIDI_CONTROLS).replace("\u00a0", " ").replace("\u200b", "")
    if strip_markers:
        text = MARKER_RE.sub("", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def tokens(text):
    return PLAIN_TOKEN.findall(text)


def mark_tokens(text):
    return MARK_TOKEN.findall(text)


def lcs(a, b):
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    for x in a:
        cur = [0]
        for j, y in enumerate(b):
            cur.append(prev[j] + 1 if x == y else max(prev[j + 1], cur[j]))
        prev = cur
    return prev[-1]


def multiset_f1(ref, ext):
    from collections import Counter
    cr, ce = Counter(ref), Counter(ext)
    hit = sum((cr & ce).values())
    if not cr or not ce:
        return 0.0, 0.0, 0.0
    p = hit / len(ext)
    r = hit / len(ref)
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def score(ref_text, ext_text):
    ref_n, ext_n = normalise(ref_text), normalise(ext_text)
    # plain comparison ignores diacritics on both sides; marks are scored apart
    rt = tokens(ref_n.translate(MARKS))
    et = tokens(ext_n.translate(MARKS))
    p, r, f = multiset_f1(rt, et)
    order = lcs(rt, et) / len(rt) if rt else 0.0
    chars = SequenceMatcher(None, "".join(rt), "".join(et), autojunk=False).ratio()
    mr = mark_tokens(ref_n.translate(MARKS))
    me = mark_tokens(ext_n.translate(MARKS))
    _, _, mf = multiset_f1(mr, me)
    return {
        "ref_words": len(rt), "out_words": len(et),
        "precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4),
        "order": round(order, 4), "chars": round(chars, 4), "marks": round(mf, 4),
        "missing": [w for w in dict.fromkeys(rt) if w not in set(et)][:12],
    }


def run_mihbar(docx, out_pdf):
    t0 = time.time()
    res = convert(docx, out_pdf)
    return res, (time.time() - t0) * 1000.0


def run_libreoffice(docx, outdir):
    t0 = time.time()
    subprocess.run(["soffice", "--headless", "--norestore", "--convert-to", "pdf",
                    "--outdir", outdir, docx],
                   check=True, capture_output=True, timeout=300)
    ms = (time.time() - t0) * 1000.0
    return os.path.join(outdir, os.path.splitext(os.path.basename(docx))[0] + ".pdf"), ms


def pdftotext(pdf):
    res = subprocess.run(["pdftotext", "-enc", "UTF-8", pdf, "-"],
                         check=True, capture_output=True)
    return res.stdout.decode("utf-8")


def pdf_pages(pdf):
    try:
        res = subprocess.run(["pdfinfo", pdf], capture_output=True, check=True)
        for line in res.stdout.decode("utf-8", "replace").splitlines():
            if line.startswith("Pages:"):
                return int(line.split()[1])
    except Exception:
        pass
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--skip-lo", action="store_true")
    args = ap.parse_args()
    outdir = args.out
    lo_dir = os.path.join(outdir, "libreoffice")
    mi_dir = os.path.join(outdir, "mihbar")
    os.makedirs(lo_dir, exist_ok=True)
    os.makedirs(mi_dir, exist_ok=True)
    docs = sorted(f[:-5] for f in os.listdir(CORPUS) if f.endswith(".docx"))
    if args.only:
        docs = [d for d in docs if d in args.only]
    results = []
    for name in docs:
        docx = os.path.join(CORPUS, name + ".docx")
        with open(os.path.join(CORPUS, name + ".txt"), encoding="utf-8") as fh:
            ref = fh.read()
        mi_pdf = os.path.join(mi_dir, name + ".pdf")
        mi_res, mi_ms = run_mihbar(docx, mi_pdf)
        row = {
            "doc": name,
            "ref_words": None,
            "mihbar": dict(score(ref, pdftotext(mi_pdf)),
                           ms=round(mi_ms, 1), pages=pdf_pages(mi_pdf),
                           bytes=os.path.getsize(mi_pdf)),
        }
        row["ref_words"] = row["mihbar"]["ref_words"]
        if not args.skip_lo:
            lo_pdf, lo_ms = run_libreoffice(docx, lo_dir)
            row["libreoffice"] = dict(score(ref, pdftotext(lo_pdf)),
                                      ms=round(lo_ms, 1), pages=pdf_pages(lo_pdf),
                                      bytes=os.path.getsize(lo_pdf))
        results.append(row)
        print("%-14s mihbar f1=%.3f order=%.3f | LO f1=%.3f order=%.3f" % (
            name, row["mihbar"]["f1"], row["mihbar"]["order"],
            row.get("libreoffice", {}).get("f1", 0), row.get("libreoffice", {}).get("order", 0)))
    payload = {"results": results, "generated": time.strftime("%Y-%m-%dT%H:%M:%S")}
    with open(os.path.join(outdir, "results.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    print("\nwrote", os.path.join(outdir, "results.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
