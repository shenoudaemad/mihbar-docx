"""Render the README screenshots from real runs (no mock-ups).

  1. docs/run.png      - a real CLI invocation and its report
  2. docs/page.png     - page 1 of the PDF that run produced, rasterised
  3. docs/benchmark.png- produced by bench/report.py
"""
import os
import subprocess

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DOCS = os.path.join(ROOT, "docs")
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_B = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SAMPLE = os.path.join(HERE, "corpus", "10_report.docx")


def capture():
    out_pdf = "/tmp/mihbar-shot.pdf"
    rep = "/tmp/mihbar-shot.json"
    cmd1 = ["python3", "-m", "mihbar", SAMPLE, "-o", out_pdf, "--report", rep]
    r1 = subprocess.run(cmd1, capture_output=True, text=True, cwd=ROOT)
    cmd2 = ["pdffonts", out_pdf]
    r2 = subprocess.run(cmd2, capture_output=True, text=True)
    info = r2.stdout.rstrip()
    return (r1.stdout.rstrip().splitlines(), info.splitlines(), out_pdf)


def terminal(lines, info_lines):
    pad = 26
    fs = 15
    f = ImageFont.truetype(MONO, fs)
    fb = ImageFont.truetype(MONO_B, fs)
    prompt = "shenouda@dev:~/mihbar$ "
    cmd = "mihbar bench/corpus/10_report.docx -o report.pdf --report report.json"
    cmd2 = "pdffonts report.pdf"
    rows = []
    rows.append(("prompt", prompt, cmd))
    for line in lines:
        rows.append(("out", "", line))
    rows.append(("gap", "", ""))
    rows.append(("prompt", prompt, cmd2))
    for line in info_lines:
        rows.append(("out", "", line))
    lh = 22
    width = 1180
    height = pad * 2 + 34 + lh * len(rows) + 10
    img = Image.new("RGB", (width, height), (13, 17, 23))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 34], fill=(27, 34, 44))
    for i, col in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
        d.ellipse([14 + i * 20, 12, 24 + i * 20, 22], fill=col)
    d.text((92, 9), "mihbar - bash", font=f, fill=(160, 170, 180))
    y = pad + 34
    for kind, pre, text in rows:
        if kind == "gap":
            y += lh
            continue
        if kind == "prompt":
            d.text((pad, y), pre, font=fb, fill=(126, 231, 135))
            w = d.textlength(pre, font=fb)
            d.text((pad + w, y), text, font=fb, fill=(230, 237, 243))
        else:
            color = (200, 210, 220)
            if "WARN" in text:
                color = (255, 189, 46)
            d.text((pad, y), text, font=f, fill=color)
        y += lh
    out = os.path.join(DOCS, "run.png")
    img.save(out)
    return out


def page_image(pdf):
    subprocess.run(["pdftoppm", "-r", "150", "-png", "-f", "1", "-l", "1", pdf,
                    "/tmp/mihbar-shot-page"], check=True)
    src = "/tmp/mihbar-shot-page-1.png"
    im = Image.open(src).convert("RGB")
    margin = 26
    canvas = Image.new("RGB", (im.width + margin * 2, im.height + margin * 2), (232, 234, 237))
    canvas.paste(im, (margin, margin))
    d = ImageDraw.Draw(canvas)
    d.rectangle([margin - 1, margin - 1, margin + im.width, margin + im.height],
                outline=(190, 193, 198), width=1)
    out = os.path.join(DOCS, "page.png")
    canvas.save(out)
    return out


def main():
    os.makedirs(DOCS, exist_ok=True)
    lines, info, pdf = capture()
    print(terminal(lines, info))
    print(page_image(pdf))


if __name__ == "__main__":
    main()
